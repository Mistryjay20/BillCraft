"""Shared SlowAPI rate limiter configured for FastAPI routes."""

from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings


def get_client_ip(request: Request) -> str:
    """Use the server-resolved peer, honoring forwarded headers only from trusted proxies.

    Uvicorn applies X-Forwarded-For only when the connection peer is listed in
    Gunicorn's ``forwarded_allow_ips`` configuration. Reading the raw header
    here would let any client choose its own rate-limit identity.
    """
    if request.client and request.client.host:
        return request.client.host
    return get_remote_address(request)


limiter = Limiter(
    key_func=get_client_ip,
    default_limits=[settings.RATE_LIMIT_DEFAULT],
    enabled=settings.RATE_LIMIT_ENABLED,
    headers_enabled=False,
)
