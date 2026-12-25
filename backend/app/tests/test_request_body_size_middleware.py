"""Focused synthetic tests for the ASGI request-body limit middleware."""

import asyncio
import inspect
from unittest.mock import patch

import httpx
from fastapi import Request
from pydantic import ValidationError
from starlette.responses import Response

import app.main as main
from app.api.v1.files import MAX_SIGNATURE_BYTES, MAX_SIGNATURE_DATA_URL_CHARS, SignatureUploadRequest


def _scope(*, http_version: str = "1.1", method: str = "POST") -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": http_version,
        "method": method,
        "scheme": "http",
        "path": "/synthetic",
        "raw_path": b"/synthetic",
        "query_string": b"",
        "headers": [],
        "server": ("test", 80),
        "client": ("127.0.0.1", 12345),
    }


async def _run_request(middleware, messages, *, scope=None, app=None):
    pending = list(messages)
    sent = []
    reached_app = False

    async def receive():
        return pending.pop(0) if pending else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    async def downstream(inner_scope, inner_receive, inner_send):
        nonlocal reached_app
        reached_app = True
        if app is not None:
            await app(inner_scope, inner_receive, inner_send)
            return
        while True:
            message = await inner_receive()
            if message["type"] != "http.request" or not message.get("more_body", False):
                break
        await inner_send({"type": "http.response.start", "status": 200, "headers": []})
        await inner_send({"type": "http.response.body", "body": b"ok", "more_body": False})

    original_app = middleware.app
    middleware.app = downstream
    try:
        await middleware(scope or _scope(), receive, send)
    finally:
        middleware.app = original_app
    status = next(message["status"] for message in sent if message["type"] == "http.response.start")
    headers = next(message.get("headers", []) for message in sent if message["type"] == "http.response.start")
    return status, headers, reached_app, sent


def _request_messages(*chunks: bytes):
    return [
        {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}
        for index, chunk in enumerate(chunks)
    ]


def test_concurrent_buffer_capacity_waits_before_receive_and_releases_after_replay():
    async def run():
        async def dispatch(scope, receive, send):
            await scope["test_downstream"](scope, receive, send)

        middleware = main.RequestBodySizeLimitMiddleware(dispatch, max_bytes=8)
        receive_started = [asyncio.Event(), asyncio.Event()]
        allow_receive = [asyncio.Event(), asyncio.Event()]
        body_consumed = [asyncio.Event(), asyncio.Event()]
        finish_downstream = [asyncio.Event(), asyncio.Event()]
        third_receive_started = asyncio.Event()
        third_receive_calls = 0

        async def body_receive(index):
            receive_started[index].set()
            await allow_receive[index].wait()
            return {"type": "http.request", "body": b"body", "more_body": False}

        async def third_receive():
            nonlocal third_receive_calls
            third_receive_calls += 1
            third_receive_started.set()
            return {"type": "http.request", "body": b"third", "more_body": False}

        async def send(_message):
            pass

        def make_processing_app(index):
            async def process(_scope, receive, _send):
                await receive()
                body_consumed[index].set()
                await finish_downstream[index].wait()

            return process

        first_scope = _scope()
        first_scope["test_downstream"] = make_processing_app(0)
        second_scope = _scope()
        second_scope["test_downstream"] = make_processing_app(1)
        first_task = asyncio.create_task(
            middleware(first_scope, lambda: body_receive(0), send)
        )
        second_task = asyncio.create_task(
            middleware(second_scope, lambda: body_receive(1), send)
        )
        await asyncio.gather(receive_started[0].wait(), receive_started[1].wait())
        assert first_scope[main.REQUEST_BODY_BUFFER_STATE_KEY]["complete"] is False
        allow_receive[0].set()
        allow_receive[1].set()
        await asyncio.gather(body_consumed[0].wait(), body_consumed[1].wait())
        assert first_scope[main.REQUEST_BODY_BUFFER_STATE_KEY]["complete"] is True

        third_scope = _scope()
        third_scope["test_downstream"] = make_processing_app(0)
        third_task = asyncio.create_task(middleware(third_scope, third_receive, send))
        await asyncio.sleep(0)
        assert third_receive_calls == 0

        # Empty HTTP/1.x health/read requests bypass the body-processing slots.
        get_scope = _scope(method="GET")
        get_finished = asyncio.Event()

        async def health_app(_scope, _receive, _send):
            get_finished.set()

        async def unused_receive():
            raise AssertionError("bodyless GET unexpectedly read a body")

        get_scope["test_downstream"] = health_app
        await middleware(get_scope, unused_receive, send)
        assert get_finished.is_set()

        finish_downstream[0].set()
        await asyncio.wait_for(third_receive_started.wait(), timeout=1)
        await third_task
        finish_downstream[1].set()
        await asyncio.gather(first_task, second_task)

    asyncio.run(run())


def test_buffer_slot_released_after_success_rejection_cancellation_disconnect_and_exception():
    async def run():
        async def success(middleware):
            status, _, reached, _ = await _run_request(middleware, _request_messages(b"ok"))
            assert status == 200 and reached

        middleware = main.RequestBodySizeLimitMiddleware(None, max_bytes=4, max_concurrent_buffers=1)
        await success(middleware)

        status, _, reached, _ = await _run_request(middleware, _request_messages(b"12345"))
        assert status == 413 and not reached
        await success(middleware)

        never = asyncio.Event()
        started = asyncio.Event()

        async def blocked_receive():
            started.set()
            await never.wait()

        async def send(_message):
            pass

        task = asyncio.create_task(middleware(_scope(), blocked_receive, send))
        await started.wait()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        await success(middleware)

        async def disconnect_app(_scope, receive, send):
            first = await receive()
            assert first["type"] == "http.request" and first["body"] == b"part"
            assert first["more_body"] is True
            assert (await receive())["type"] == "http.disconnect"
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"", "more_body": False})

        status, _, reached, _ = await _run_request(
            middleware,
            [
                {"type": "http.request", "body": b"part", "more_body": True},
                {"type": "http.disconnect"},
            ],
            app=disconnect_app,
            scope=_scope(),
        )
        assert status == 200 and reached
        await success(middleware)

        async def raising_app(_scope, _receive, _send):
            raise RuntimeError("synthetic downstream failure")

        raised = False
        try:
            await _run_request(middleware, _request_messages(b"ok"), app=raising_app)
        except RuntimeError:
            raised = True
        assert raised
        await success(middleware)

    asyncio.run(run())


def test_body_replay_delivers_each_chunk_once_and_preserves_completion_flags():
    async def run():
        middleware = main.RequestBodySizeLimitMiddleware(None, max_bytes=16)
        received = bytearray()
        more_flags = []

        async def consume(_scope, receive, send):
            while True:
                message = await receive()
                assert message["type"] == "http.request"
                received.extend(message.get("body", b""))
                more_flags.append(message["more_body"])
                if not message["more_body"]:
                    break
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok", "more_body": False})

        status, _, reached, _ = await _run_request(
            middleware, _request_messages(b"first", b"-second"), app=consume
        )
        assert status == 200 and reached
        assert received == b"first-second"
        assert more_flags == [False]

    asyncio.run(run())


def test_exact_limit_and_over_limit_responses():
    async def run():
        middleware = main.RequestBodySizeLimitMiddleware(None, max_bytes=5)
        exact_scope = _scope()
        status, _, reached, _ = await _run_request(
            middleware, _request_messages(b"12345"), scope=exact_scope
        )
        assert status == 200 and reached
        assert exact_scope[main.REQUEST_BODY_BUFFER_STATE_KEY]["complete"] is True
        status, _, reached, _ = await _run_request(middleware, _request_messages(b"123456"))
        assert status == 413 and not reached
        incomplete = [{"type": "http.request", "body": b"123456", "more_body": True}]
        status, headers, reached, _ = await _run_request(middleware, incomplete)
        assert status == 413 and not reached
        assert (b"connection", b"close") in headers

    asyncio.run(run())


def test_organization_logo_uses_bounded_route_specific_request_limit():
    async def run():
        middleware = main.RequestBodySizeLimitMiddleware(None, max_bytes=8, max_logo_bytes=16)
        standard_status, _, standard_reached, _ = await _run_request(middleware, _request_messages(b"123456789"))
        assert standard_status == 413 and not standard_reached

        logo_scope = _scope()
        logo_scope["path"] = "/api/v1/files/upload"
        logo_scope["query_string"] = b"purpose=organization_logo"
        status, _, reached, _ = await _run_request(middleware, _request_messages(b"123456789"), scope=logo_scope)
        assert status == 200 and reached

        too_large_scope = _scope()
        too_large_scope["path"] = "/api/v1/files/upload"
        too_large_scope["query_string"] = b"purpose=organization_logo"
        status, _, reached, _ = await _run_request(
            middleware, _request_messages(b"x" * (16 + 128 * 1024 + 1)), scope=too_large_scope
        )
        assert status == 413 and not reached

    asyncio.run(run())


def test_signature_data_url_limit_accounts_for_base64_expansion_and_prefix():
    encoded_image_chars = 4 * ((MAX_SIGNATURE_BYTES + 2) // 3)
    longest_prefix = "data:image/jpeg;base64,"
    assert MAX_SIGNATURE_DATA_URL_CHARS == len(longest_prefix) + encoded_image_chars
    assert len("data:image/png;base64,") <= len(longest_prefix)
    SignatureUploadRequest(dataUrl=longest_prefix + "A" * encoded_image_chars)
    try:
        SignatureUploadRequest(dataUrl=longest_prefix + "A" * (encoded_image_chars + 1))
    except ValidationError as exc:
        assert any(error["type"] == "string_too_long" for error in exc.errors())
    else:
        raise AssertionError("dataUrl above the schema cap was accepted")


def test_http1_timeout_closes_only_incomplete_request_and_http2_uses_no_connection_header(monkeypatch):
    async def run():
        original_wait_for = main.asyncio.wait_for
        async def timeout(awaitable, **_kwargs):
            if inspect.iscoroutine(awaitable):
                awaitable.close()
            raise asyncio.TimeoutError

        monkeypatch.setattr(main.asyncio, "wait_for", timeout)

        async def call_next(_request):
            return Response(status_code=200)

        def quiet(*_args, **_kwargs):
            pass

        with patch.object(main.logger, "warning", quiet), patch.object(main.logger, "info", quiet):
            scope = _scope(http_version="1.1")
            scope[main.REQUEST_BODY_BUFFER_STATE_KEY] = {"complete": False}
            response = await main.security_timeout_and_logging_middleware(Request(scope), call_next)
            assert response.status_code == 504
            assert response.headers.get("connection") == "close"

            scope = _scope(http_version="1.1")
            scope[main.REQUEST_BODY_BUFFER_STATE_KEY] = {"complete": True}
            # Restore real wait_for for a normally completed request.
            monkeypatch.setattr(main.asyncio, "wait_for", original_wait_for)
            response = await main.security_timeout_and_logging_middleware(Request(scope), call_next)
            assert response.status_code == 200
            assert "connection" not in response.headers
            monkeypatch.setattr(main.asyncio, "wait_for", timeout)

            scope = _scope(http_version="2")
            scope[main.REQUEST_BODY_BUFFER_STATE_KEY] = {"complete": False}
            response = await main.security_timeout_and_logging_middleware(Request(scope), call_next)
            assert response.status_code == 504
            assert "connection" not in response.headers

    asyncio.run(run())


def test_oversized_response_retains_cors_headers():
    async def run():
        from app.core.config import settings

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/files/signature",
                content=b"x" * (settings.MAX_UPLOAD_REQUEST_BYTES + 1),
                headers={"Origin": settings.cors_origins_list[0]},
            )
        assert response.status_code == 413
        assert response.headers.get("access-control-allow-origin") == settings.cors_origins_list[0]

    asyncio.run(run())
