import asyncio
import runpy
from pathlib import Path

import pytest
from starlette.requests import Request
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.core.rate_limit import get_client_ip


def _request(client_host: str | None, forwarded_for: str | None = None) -> Request:
    headers = []
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode("ascii")))
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": headers,
        "server": ("testserver", 80),
        "client": (client_host, 12345) if client_host else None,
    }
    return Request(scope)


def test_rate_limit_identity_uses_server_resolved_client_address():
    request = _request("203.0.113.9", "198.51.100.99, 203.0.113.9")

    assert get_client_ip(request) == "203.0.113.9"


def test_rate_limit_identity_ignores_client_supplied_forwarded_header():
    request = _request("198.51.100.22", "203.0.113.1")

    assert get_client_ip(request) == "198.51.100.22"


def test_rate_limit_identity_falls_back_when_server_client_is_unavailable():
    request = _request(None, "203.0.113.1")

    assert get_client_ip(request) == "127.0.0.1"


def _run_actual_proxy_headers_middleware(
    socket_peer: str,
    forwarded_for: str,
) -> tuple[str, tuple[str, int]]:
    async def run():
        observed: dict[str, object] = {}

        async def application(scope, receive, send):
            observed["rate_limit_ip"] = get_client_ip(Request(scope))
            observed["resolved_client"] = scope["client"]
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(_message):
            return None

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [(b"x-forwarded-for", forwarded_for.encode("ascii"))],
            "server": ("testserver", 80),
            "client": (socket_peer, 12345),
        }
        middleware = ProxyHeadersMiddleware(
            application,
            trusted_hosts="127.0.0.1,::1",
        )
        await middleware(scope, receive, send)
        return observed["rate_limit_ip"], observed["resolved_client"]

    return asyncio.run(run())


def test_actual_proxy_middleware_ignores_forged_forwarded_ip_from_untrusted_peer():
    rate_limit_ip, resolved_client = _run_actual_proxy_headers_middleware(
        "198.51.100.22",
        "203.0.113.1",
    )

    assert rate_limit_ip == "198.51.100.22"
    assert resolved_client == ("198.51.100.22", 12345)


def test_actual_proxy_middleware_resolves_rate_limit_ip_from_trusted_peer():
    rate_limit_ip, resolved_client = _run_actual_proxy_headers_middleware(
        "127.0.0.1",
        "203.0.113.8",
    )

    assert rate_limit_ip == "203.0.113.8"
    assert resolved_client == ("203.0.113.8", 0)


def _load_gunicorn_config(monkeypatch, forwarded_allow_ips: str | None = None):
    if forwarded_allow_ips is None:
        monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    else:
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", forwarded_allow_ips)
    config_path = Path(__file__).parents[3] / "deployment" / "gunicorn.conf.py"
    return runpy.run_path(str(config_path))


def test_gunicorn_disables_raw_request_target_access_logging(monkeypatch):
    config = _load_gunicorn_config(monkeypatch)

    assert config["accesslog"] is None


def test_gunicorn_trusts_only_explicit_proxy_addresses(monkeypatch):
    default_config = _load_gunicorn_config(monkeypatch)
    assert default_config["forwarded_allow_ips"] == "127.0.0.1,::1"

    configured = _load_gunicorn_config(monkeypatch, "10.20.0.5,192.0.2.0/24")
    assert configured["forwarded_allow_ips"] == "10.20.0.5,192.0.2.0/24"


@pytest.mark.parametrize("value", ["*", "0.0.0.0/0", "::/0"])
def test_gunicorn_rejects_wildcard_proxy_trust(monkeypatch, value):
    with pytest.raises(ValueError, match="FORWARDED_ALLOW_IPS"):
        _load_gunicorn_config(monkeypatch, value)
