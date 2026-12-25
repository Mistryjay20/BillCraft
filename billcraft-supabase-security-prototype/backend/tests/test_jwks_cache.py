from __future__ import annotations

import asyncio

import httpx
import pytest

from app.security import AsyncJwksCache, JwksUnavailable, UnknownKeyId


def test_unknown_kids_do_not_trigger_refresh_and_rotation_loads_after_ttl():
    now = [0.0]
    current_document = {"keys": [{"kty": "RSA", "kid": "key-one", "alg": "RS256", "use": "sig", "n": "AQ", "e": "AQAB"}]}
    calls = []

    def handler(_request):
        calls.append(True)
        return httpx.Response(200, json=current_document)

    cache = AsyncJwksCache("https://example.invalid/jwks", ttl_seconds=10,
                           transport=httpx.MockTransport(handler), clock=lambda: now[0])

    async def scenario():
        assert (await cache.signing_jwk("key-one", "RS256"))["kid"] == "key-one"
        assert len(calls) == 1
        for _ in range(3):
            with pytest.raises(UnknownKeyId):
                await cache.signing_jwk("attacker-controlled-kid", "RS256")
        assert len(calls) == 1

        current_document["keys"] = [
            {"kty": "RSA", "kid": "key-two", "alg": "RS256", "use": "sig", "n": "Ag", "e": "AQAB"}
        ]
        with pytest.raises(UnknownKeyId):
            await cache.signing_jwk("key-two", "RS256")
        assert len(calls) == 1

        now[0] = 11.0
        assert (await cache.signing_jwk("key-two", "RS256"))["kid"] == "key-two"
        assert len(calls) == 2

    asyncio.run(scenario())


def test_jwks_service_failure_is_sanitized_as_unavailable():
    def handler(_request):
        return httpx.Response(503, text="private upstream information")

    cache = AsyncJwksCache("https://example.invalid/jwks", transport=httpx.MockTransport(handler))
    with pytest.raises(JwksUnavailable) as exc:
        asyncio.run(cache.signing_jwk("key-one", "RS256"))
    assert "private upstream" not in str(exc.value)


def test_duplicate_kid_fails_closed_as_jwks_unavailable():
    document = {"keys": [
        {"kty": "RSA", "kid": "same", "alg": "RS256", "n": "AQ", "e": "AQAB"},
        {"kty": "RSA", "kid": "same", "alg": "RS256", "n": "Ag", "e": "AQAB"},
    ]}
    cache = AsyncJwksCache(
        "https://example.invalid/jwks",
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=document)),
    )
    with pytest.raises(JwksUnavailable):
        asyncio.run(cache.signing_jwk("same", "RS256"))
