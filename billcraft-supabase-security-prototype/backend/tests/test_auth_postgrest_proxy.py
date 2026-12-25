from __future__ import annotations

import asyncio
import base64
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
import jwt
import pytest
try:
    from cryptography.hazmat.primitives.asymmetric import rsa
except ImportError:
    rsa = None
from fastapi.testclient import TestClient

from app.main import create_app
from app.security import InvalidAccessToken, JwksUnavailable, verify_supabase_access_token
from app.settings import Settings


ISSUER = "https://prototype-project.supabase.co/auth/v1"
USER_A = "10000000-0000-4000-8000-000000000001"
ORG_A = UUID("20000000-0000-4000-8000-000000000001")


class FakeJwks:
    def __init__(self, key):
        self.key = key

    async def signing_jwk(self, _kid, _algorithm):
        if isinstance(self.key, Exception):
            raise self.key
        return self.key


def _b64url_int(value):
    raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _public_jwk(public_key, kid="prototype-test-key"):
    numbers = public_key.public_numbers()
    return {
        "kty": "RSA", "kid": kid, "alg": "RS256", "use": "sig",
        "n": _b64url_int(numbers.n), "e": _b64url_int(numbers.e),
    }


@pytest.fixture
def signing_keys():
    if rsa is None:
        pytest.skip("Real signature verification requires the declared PyJWT[crypto] extra (cryptography).")
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, _public_jwk(private_key.public_key())


@pytest.fixture
def settings():
    return Settings(
        supabase_url="https://prototype-project.supabase.co",
        project_host="prototype-project.supabase.co",
        publishable_key="sb_publishable_test_key_123",
        postgrest_timeout_seconds=1,
        cors_origins=("http://localhost:5173",),
    )


def make_token(private_key, *, sub=USER_A, issuer=ISSUER, audience="authenticated",
               expires=None, role="authenticated", nbf=None, omitted=()):
    now = datetime.now(timezone.utc)
    claims = {
        "sub": sub, "iss": issuer, "aud": audience,
        "exp": expires or now + timedelta(minutes=5), "iat": now,
        "role": role,
    }
    if nbf is not None:
        claims["nbf"] = nbf
    for name in omitted:
        claims.pop(name, None)
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "prototype-test-key"})


def test_valid_token_is_verified(settings, signing_keys):
    private_key, public_key_jwk = signing_keys
    claims = asyncio.run(verify_supabase_access_token(make_token(private_key), settings, FakeJwks(public_key_jwk)))
    assert claims["sub"] == USER_A
    assert claims["role"] == "authenticated"


@pytest.mark.parametrize(
    "claims",
    [
        {"issuer": "https://attacker.invalid/auth/v1"},
        {"audience": "anon"},
        {"role": "service_role"},
        {"sub": "not-a-uuid"},
        {"expires": datetime.now(timezone.utc) - timedelta(minutes=1)},
        {"nbf": datetime.now(timezone.utc) + timedelta(minutes=5)},
    ],
)
def test_invalid_claims_fail_closed(settings, signing_keys, claims):
    private_key, public_key_jwk = signing_keys
    with pytest.raises(InvalidAccessToken):
        asyncio.run(verify_supabase_access_token(make_token(private_key, **claims), settings, FakeJwks(public_key_jwk)))


@pytest.mark.parametrize("claim", ["exp", "iss", "sub", "aud", "role"])
def test_missing_required_claim_fails_closed(settings, signing_keys, claim):
    private_key, public_key_jwk = signing_keys
    token = make_token(private_key, omitted=(claim,))
    with pytest.raises(InvalidAccessToken):
        asyncio.run(verify_supabase_access_token(token, settings, FakeJwks(public_key_jwk)))


def test_invalid_signature_fails_closed(settings, signing_keys):
    private_key, public_key_jwk = signing_keys
    other_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(InvalidAccessToken):
        asyncio.run(verify_supabase_access_token(make_token(other_private_key), settings, FakeJwks(public_key_jwk)))


def test_malformed_token_fails_closed_without_jwks(settings):
    with pytest.raises(InvalidAccessToken):
        asyncio.run(verify_supabase_access_token("not-a-jwt", settings, FakeJwks({})))


def test_unknown_kid_is_invalid_token(settings):
    class Unknown:
        async def signing_jwk(self, _kid, _algorithm):
            from app.security import UnknownKeyId
            raise UnknownKeyId

    # A syntactically valid asymmetric token header is sufficient; lookup fails before crypto.
    token = "eyJhbGciOiJSUzI1NiIsImtpZCI6Im5vdC1mb3VuZCJ9.eyJzdWIiOiJ4In0.c2ln"
    with pytest.raises(InvalidAccessToken):
        asyncio.run(verify_supabase_access_token(token, settings, Unknown()))


def test_jwks_outage_is_distinct_and_sanitized(settings):
    class Outage:
        async def signing_jwk(self, _kid, _algorithm):
            raise JwksUnavailable("synthetic private upstream detail")

    token = "eyJhbGciOiJSUzI1NiIsImtpZCI6InRlc3QifQ.eyJzdWIiOiJ4In0.c2ln"
    with pytest.raises(JwksUnavailable) as exc:
        asyncio.run(verify_supabase_access_token(token, settings, Outage()))
    assert "synthetic private" not in str(exc.value)


def test_symmetric_algorithm_is_rejected_even_if_token_is_well_formed(settings):
    token = jwt.encode({"sub": USER_A}, "synthetic-test-only-key", algorithm="HS256", headers={"kid": "test"})
    with pytest.raises(InvalidAccessToken):
        asyncio.run(verify_supabase_access_token(token, settings, FakeJwks({})))


def test_missing_bearer_does_not_call_postgrest(settings):
    calls = []
    app = create_app(settings, jwks_client=FakeJwks("unused"),
                     postgrest_transport=httpx.MockTransport(lambda _request: calls.append(True)))
    response = TestClient(app).get("/api/tenant-records", params={"organization_id": str(ORG_A)})
    assert response.status_code == 401
    assert calls == []


def test_malformed_bearer_is_rejected_before_postgrest(settings):
    calls = []
    app = create_app(settings, jwks_client=FakeJwks("unused"),
                     postgrest_transport=httpx.MockTransport(lambda _request: calls.append(True)))
    response = TestClient(app).get("/api/tenant-records", params={"organization_id": str(ORG_A)},
                                  headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401
    assert calls == []


def test_jwks_outage_maps_to_sanitized_503(settings):
    app = create_app(settings, jwks_client=FakeJwks(JwksUnavailable("private upstream detail")))
    response = TestClient(app).get("/api/tenant-records", params={"organization_id": str(ORG_A)},
                                  headers={"Authorization": "Bearer eyJhbGciOiJSUzI1NiIsImtpZCI6InRlc3QifQ.eyJzdWIiOiJ4In0.c2ln"})
    assert response.status_code == 503
    assert "private upstream" not in response.text


def test_missing_project_configuration_fails_closed(settings, monkeypatch):
    from dataclasses import replace
    empty = replace(settings, supabase_url=None, project_host=None, publishable_key=None)
    async def fake_verify(*_args):
        return {"sub": USER_A}
    monkeypatch.setattr("app.main.verify_supabase_access_token", fake_verify)
    calls = []
    app = create_app(empty, jwks_client=FakeJwks("unused"),
                     postgrest_transport=httpx.MockTransport(lambda _request: calls.append(True)))
    response = TestClient(app).get("/api/tenant-records", params={"organization_id": str(ORG_A)},
                                  headers={"Authorization": "Bearer synthetic-test-token"})
    assert response.status_code == 502
    assert calls == []


def test_verified_token_is_forwarded_to_postgrest(settings, monkeypatch):
    token = "synthetic-already-verified-test-token"
    async def fake_verify(*_args):
        return {"sub": USER_A}
    monkeypatch.setattr("app.main.verify_supabase_access_token", fake_verify)
    observed = {}
    def handler(request):
        observed.update(authorization=request.headers.get("authorization"), apikey=request.headers.get("apikey"),
                        schema=request.headers.get("accept-profile"), path=request.url.path,
                        org=request.url.params.get("organization_id"))
        return httpx.Response(200, json=[])
    app = create_app(settings, jwks_client=FakeJwks("unused"), postgrest_transport=httpx.MockTransport(handler))
    response = TestClient(app).get("/api/tenant-records", params={"organization_id": str(ORG_A)},
                                  headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() == []
    assert observed == {"authorization": f"Bearer {token}", "apikey": settings.publishable_key,
                       "schema": "proto_api", "path": "/rest/v1/tenant_records",
                       "org": f"eq.{ORG_A}"}


def test_postgrest_error_is_sanitized(settings, monkeypatch):
    async def fake_verify(*_args):
        return {"sub": USER_A}
    monkeypatch.setattr("app.main.verify_supabase_access_token", fake_verify)
    app = create_app(settings, jwks_client=FakeJwks("unused"),
                     postgrest_transport=httpx.MockTransport(
                         lambda _request: httpx.Response(403, json={"message": "synthetic private upstream detail"})))
    response = TestClient(app).get("/api/tenant-records", params={"organization_id": str(ORG_A)},
                                  headers={"Authorization": "Bearer synthetic-token"})
    assert response.status_code == 502
    assert "synthetic private upstream detail" not in response.text
