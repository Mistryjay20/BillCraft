"""BillCraft FastAPI Application — Production-hardened ASGI entry point."""

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager
import logging
import time
import uuid
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler as default_request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import engine, verify_runtime_database_role
from app.core.logging_config import configure_logging, request_id_ctx
from app.core.rate_limit import limiter

configure_logging(level=settings.LOG_LEVEL, log_format=settings.LOG_FORMAT)
logger = logging.getLogger("billcraft.api")
REQUEST_BODY_BUFFER_STATE_KEY = "billcraft.request_body_state"
REQUEST_BODY_BUFFER_SLOTS_PER_WORKER = 2


class RequestBodySizeLimitMiddleware:
    """Bound bodies before parsing and retain up to two permits per worker.

    Capacity is process-local. The two-per-worker request limit and configured
    body-size limit do not represent an exact total process-memory ceiling.
    """

    def __init__(
        self,
        app: ASGIApp,
        max_bytes: int,
        max_concurrent_buffers: int = REQUEST_BODY_BUFFER_SLOTS_PER_WORKER,
        max_logo_bytes: int = 20 * 1024 * 1024,
    ):
        self.app = app
        self.max_bytes = max(0, int(max_bytes))
        self.max_logo_bytes = max(0, int(max_logo_bytes))
        self._buffer_slots = asyncio.Semaphore(max(1, int(max_concurrent_buffers)))

    @staticmethod
    def _is_unframed_http1_read_request(scope: Scope) -> bool:
        if scope.get("http_version") not in {"1.0", "1.1"}:
            return False
        if scope.get("method") not in {"GET", "HEAD", "OPTIONS"}:
            return False

        content_lengths = []
        has_transfer_encoding = False
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                content_lengths.append(value.strip())
            elif name.lower() == b"transfer-encoding":
                has_transfer_encoding = True

        return not has_transfer_encoding and (
            not content_lengths or all(value == b"0" for value in content_lengths)
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Shared through this request's ASGI scope so the outer timeout logger
        # can close HTTP/1.x when it times out waiting for an incomplete body.
        body_state = {"complete": False}
        scope[REQUEST_BODY_BUFFER_STATE_KEY] = body_state

        # HTTP/1.x framing guarantees these ordinary read requests have no body.
        # Passing them through avoids consuming a body-processing permit.
        if self._is_unframed_http1_read_request(scope):
            body_state["complete"] = True
            await self.app(scope, receive, send)
            return

        acquired = False
        slot_released = False

        def release_slot() -> None:
            nonlocal slot_released
            if acquired and not slot_released:
                self._buffer_slots.release()
                slot_released = True

        try:
            # Acquire before the first receive: queued requests allocate no
            # middleware body buffer until a slot becomes available.
            await self._buffer_slots.acquire()
            acquired = True
            body_limit = self.max_bytes
            if scope.get("path", "").endswith("/files/upload"):
                query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
                if query.get("purpose") == ["organization_logo"]:
                    # Allow bounded multipart framing beyond the 20 MiB file itself.
                    body_limit = self.max_logo_bytes + 128 * 1024
            await self._receive_and_dispatch(scope, receive, send, body_state, release_slot, body_limit)
        finally:
            # Covers rejection, cancellation, disconnect, and downstream errors.
            release_slot()

    async def _receive_and_dispatch(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        body_state: dict[str, bool],
        release_slot: Callable[[], None],
        max_bytes: int,
    ) -> None:
        # Pre-read only up to the configured cap, then replay the bounded ASGI
        # messages once to the application. This checks actual received bytes,
        # including chunked bodies without Content-Length, before route parsing.
        body = bytearray()
        request_complete = False
        terminal_message: Message | None = None
        try:
            while True:
                message = await receive()
                if message["type"] == "http.request":
                    chunk = message.get("body", b"")
                    request_complete = not message.get("more_body", False)
                    if request_complete:
                        body_state["complete"] = True
                    if len(body) + len(chunk) > max_bytes:
                        headers = None
                        if message.get("more_body", False) and scope.get("http_version") in {"1.0", "1.1"}:
                            headers = {"Connection": "close"}
                        response = JSONResponse(
                            status_code=413,
                            content={"detail": "Request body exceeds maximum allowed size."},
                            headers=headers,
                        )
                        await response(scope, receive, send)
                        return
                    body.extend(chunk)
                    if not message.get("more_body", False):
                        request_complete = True
                        break
                else:
                    # Preserve disconnect/extension messages for the downstream app.
                    terminal_message = message
                    break

            body_length = len(body)
            body_offset = 0
            empty_body_sent = False

            async def replay_receive():
                nonlocal body_offset, empty_body_sent, terminal_message
                if body_offset < body_length:
                    end = min(body_offset + 65536, body_length)
                    chunk = bytes(body[body_offset:end])
                    body_offset = end
                    return {
                        "type": "http.request",
                        "body": chunk,
                        "more_body": body_offset < body_length or not request_complete,
                    }
                if request_complete:
                    if body_length == 0 and not empty_body_sent:
                        empty_body_sent = True
                        return {"type": "http.request", "body": b"", "more_body": False}
                    return await receive()
                if terminal_message is not None:
                    message = terminal_message
                    terminal_message = None
                    return message
                return await receive()

            # Empty bodies use no buffer and should not serialize downstream work.
            if body_length == 0:
                release_slot()

            # Hold capacity through parsing and downstream request processing.
            await self.app(scope, replay_receive, send)
        finally:
            # Clear before the outer finally releases this request's permit.
            body.clear()


def _route_label_for_logging(request: Request) -> str:
    """Return a route template, never a request-supplied path, for logs."""
    route = request.scope.get("route")
    route_path = getattr(route, "path", None)
    if isinstance(route_path, str) and route_path.startswith("/"):
        return route_path
    return "<unmatched-route>"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    verify_runtime_database_role()
    logger.info(
        "Starting BillCraft API (env=%s, storage=%s, docs=%s, rateLimit=%s)",
        settings.ENVIRONMENT,
        settings.STORAGE_DRIVER,
        settings.docs_enabled,
        settings.RATE_LIMIT_ENABLED,
    )
    yield
    logger.info("Shutting down BillCraft API — disposing PostgreSQL connection pool")
    engine.dispose()


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="BillCraft Modular Monolith API — Visual Form Builder, Document Designer, GST Engine & PDF Generation",
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json" if settings.docs_enabled else None,
    docs_url=f"{settings.API_V1_PREFIX}/docs" if settings.docs_enabled else None,
    redoc_url=f"{settings.API_V1_PREFIX}/redoc" if settings.docs_enabled else None,
    lifespan=lifespan,
)

# Registered before the other user middleware so CORS, host checks, and request
# logging wrap it, while body-size enforcement still runs before routing/parsing.
app.add_middleware(
    RequestBodySizeLimitMiddleware,
    max_bytes=settings.MAX_UPLOAD_REQUEST_BYTES,
    max_logo_bytes=settings.MAX_ORGANIZATION_LOGO_BYTES,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.exception_handler(RequestValidationError)
async def handle_request_validation_error(request: Request, exc: RequestValidationError):
    oversized_signature = any(
        error.get("loc") == ("body", "dataUrl") and error.get("type") == "string_too_long"
        for error in exc.errors()
    )
    if oversized_signature:
        return JSONResponse(
            status_code=413,
            content={"detail": "Signature data URL exceeds maximum allowed size."},
        )
    return await default_request_validation_exception_handler(request, exc)

if settings.trusted_hosts_list != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts_list)

app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Organization-Id",
        "X-Idempotency-Key",
        "X-Request-Id",
    ],
    expose_headers=["Content-Disposition", "X-Export-Truncated", "X-Request-Id"],
)


@app.middleware("http")
async def security_timeout_and_logging_middleware(request: Request, call_next):
    req_id = (request.headers.get("x-request-id") or "").strip()[:64] or str(uuid.uuid4())
    token = request_id_ctx.set(req_id)
    start = time.perf_counter()
    try:
        try:
            response = await asyncio.wait_for(
                call_next(request),
                timeout=max(5.0, float(settings.REQUEST_TIMEOUT_SECONDS)),
            )
        except asyncio.TimeoutError:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
            route_label = _route_label_for_logging(request)
            logger.warning(
                "Request timeout method=%s route=%s status=%s duration_ms=%s",
                request.method,
                route_label,
                504,
                elapsed_ms,
            )
            body_state = request.scope.get(REQUEST_BODY_BUFFER_STATE_KEY)
            timeout_headers = None
            if (
                request.scope.get("http_version") in {"1.0", "1.1"}
                and body_state is not None
                and not body_state.get("complete", False)
            ):
                timeout_headers = {"Connection": "close"}
            response = JSONResponse(
                status_code=504,
                content={"detail": "Request timed out", "requestId": req_id},
                headers=timeout_headers,
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
            route_label = _route_label_for_logging(request)
            # Avoid logging exception text/tracebacks, which may contain request secrets.
            logger.error(
                "Unhandled exception method=%s route=%s status=%s duration_ms=%s error_type=%s",
                request.method,
                route_label,
                500,
                elapsed_ms,
                type(exc).__name__,
            )
            response = JSONResponse(
                status_code=500,
                content={"detail": "Internal server error", "requestId": req_id},
            )

        response.headers.setdefault("X-Request-Id", req_id)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

        forwarded_proto = (request.headers.get("x-forwarded-proto") or "").lower()
        if settings.FORCE_HTTPS_HEADERS or request.url.scheme == "https" or forwarded_proto == "https":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        route_label = _route_label_for_logging(request)
        if not route_label.endswith(("/health", "/health/db", "/health/ready")):
            logger.info(
                "Request method=%s route=%s status=%s duration_ms=%s",
                request.method,
                route_label,
                response.status_code,
                elapsed_ms,
            )
        return response
    finally:
        request_id_ctx.reset(token)


@app.exception_handler(Exception)
async def global_unhandled_exception_handler(request: Request, _exc: Exception):
    req_id = request_id_ctx.get("-")
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "requestId": req_id},
    )


app.include_router(api_router, prefix=settings.API_V1_PREFIX)
