"""Asynchronous, fail-closed Supabase Auth JWT verification."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
import jwt

from app.settings import Settings

SUPPORTED_ASYMMETRIC_ALGORITHMS = frozenset({"ES256", "RS256", "EdDSA"})
_JWKS_CACHE_TTL_SECONDS = 300.0


class InvalidAccessToken(Exception):
    """The supplied token is invalid, expired, or not an authenticated user token."""


class UnknownKeyId(InvalidAccessToken):
    """The token's key ID is absent from the current trusted JWKS set."""


class JwksUnavailable(Exception):
    """The configured JWKS service cannot supply a trustworthy key set."""


class AsyncJwksCache:
    """Async JWKS cache; unknown kids never trigger refresh while the cache is fresh."""

    def __init__(
        self,
        url: str,
        *,
        ttl_seconds: float = _JWKS_CACHE_TTL_SECONDS,
        timeout_seconds: float = 3.0,
        transport: httpx.AsyncBaseTransport | None = None,
        clock=time.monotonic,
    ) -> None:
        self._url = url
        self._ttl_seconds = ttl_seconds
        self._timeout_seconds = timeout_seconds
        self._transport = transport
        self._clock = clock
        self._keys: dict[str, dict[str, Any]] = {}
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    async def signing_jwk(self, kid: str, algorithm: str) -> dict[str, Any]:
        if not kid or algorithm not in SUPPORTED_ASYMMETRIC_ALGORITHMS:
            raise InvalidAccessToken from None

        now = self._clock()
        if now >= self._expires_at:
            async with self._lock:
                if self._clock() >= self._expires_at:
                    await self._refresh()

        jwk = self._keys.get(kid)
        if jwk is None:
            # Do not let arbitrary kid values cause repeated network refreshes.
            raise UnknownKeyId from None
        if jwk.get("alg") not in (None, algorithm):
            raise InvalidAccessToken from None
        if not _jwk_matches_algorithm(jwk, algorithm):
            raise InvalidAccessToken from None
        return jwk

    async def _refresh(self) -> None:
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                timeout=self._timeout_seconds,
                follow_redirects=False,
            ) as client:
                response = await client.get(self._url, headers={"Accept": "application/json"})
            response.raise_for_status()
            document = response.json()
        except (httpx.HTTPError, ValueError):
            raise JwksUnavailable from None

        if not isinstance(document, dict) or not isinstance(document.get("keys"), list):
            raise JwksUnavailable from None

        keys: dict[str, dict[str, Any]] = {}
        for jwk in document["keys"]:
            if not isinstance(jwk, dict):
                raise JwksUnavailable from None
            kid = jwk.get("kid")
            if not isinstance(kid, str) or not kid:
                continue
            if jwk.get("use") not in (None, "sig"):
                continue
            key_ops = jwk.get("key_ops")
            if key_ops is not None and (not isinstance(key_ops, list) or "verify" not in key_ops):
                continue
            if jwk.get("alg") not in (None, *SUPPORTED_ASYMMETRIC_ALGORITHMS):
                continue
            if kid in keys:
                raise JwksUnavailable from None
            keys[kid] = jwk

        if not keys:
            raise JwksUnavailable from None
        self._keys = keys
        self._expires_at = self._clock() + self._ttl_seconds


def _jwk_matches_algorithm(jwk: dict[str, Any], algorithm: str) -> bool:
    expected_type = {"RS256": "RSA", "ES256": "EC", "EdDSA": "OKP"}.get(algorithm)
    if jwk.get("kty") != expected_type:
        return False
    if algorithm == "ES256" and jwk.get("crv") != "P-256":
        return False
    if algorithm == "EdDSA" and jwk.get("crv") not in ("Ed25519", "Ed448"):
        return False
    return True


def make_jwks_client(settings: Settings) -> AsyncJwksCache | None:
    if not settings.jwks_url:
        return None
    return AsyncJwksCache(settings.jwks_url)


def _decode_and_validate(token: str, jwk_data: dict[str, Any], algorithm: str, settings: Settings) -> dict[str, Any]:
    try:
        signing_key = jwt.PyJWK.from_dict(jwk_data, algorithm=algorithm).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=[algorithm],
            audience=settings.jwt_audience,
            issuer=settings.issuer,
            options={"require": ["exp", "iss", "sub", "aud", "role"], "verify_nbf": True},
        )
    except jwt.PyJWTError:
        raise InvalidAccessToken from None
    except (TypeError, ValueError):
        raise JwksUnavailable from None

    if claims.get("role") != "authenticated":
        raise InvalidAccessToken from None
    subject = claims.get("sub")
    if not isinstance(subject, str):
        raise InvalidAccessToken from None
    try:
        import uuid

        uuid.UUID(subject)
    except (ValueError, TypeError, AttributeError):
        raise InvalidAccessToken from None
    return claims


async def verify_supabase_access_token(
    token: str,
    settings: Settings,
    jwks_client: AsyncJwksCache | Any | None = None,
) -> dict[str, Any]:
    """Verify a token asynchronously, including all cryptographic verification off-loop."""
    if not settings.is_ready_for_auth():
        raise JwksUnavailable from None
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        raise InvalidAccessToken from None

    algorithm = header.get("alg")
    kid = header.get("kid")
    if algorithm not in SUPPORTED_ASYMMETRIC_ALGORITHMS or not isinstance(kid, str) or not kid:
        raise InvalidAccessToken from None

    client = jwks_client or make_jwks_client(settings)
    if client is None:
        raise JwksUnavailable from None
    try:
        jwk_data = await client.signing_jwk(kid, algorithm)
    except (UnknownKeyId, InvalidAccessToken):
        raise
    except JwksUnavailable:
        # Normalize even injected/provider exceptions so upstream details cannot escape.
        raise JwksUnavailable from None
    except Exception:
        # Never surface URLs, tokens, key data, or provider exception text.
        raise JwksUnavailable from None

    try:
        return await asyncio.to_thread(_decode_and_validate, token, jwk_data, algorithm, settings)
    except (InvalidAccessToken, JwksUnavailable):
        raise
    except Exception:
        raise JwksUnavailable from None
