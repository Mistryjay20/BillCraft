"""Validated configuration for the isolated prototype; no secret values are logged."""

from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit


POSTGREST_SCHEMA = "proto_api"
JWT_AUDIENCE = "authenticated"
_PUBLISHABLE_KEY = re.compile(r"^sb_publishable_[A-Za-z0-9_-]{1,256}$")


def is_safe_supabase_api_key(value: str | None) -> bool:
    """Accept a publishable key or an explicitly identified legacy anon JWT.

    Legacy anon JWT claims are decoded only to reject elevated role formats. The
    Supabase API gateway remains responsible for authenticating the API key.
    """
    if not isinstance(value, str) or not value or value.strip() != value:
        return False
    if _PUBLISHABLE_KEY.fullmatch(value):
        return True
    if value.startswith("sb_secret_"):
        return False

    parts = value.split(".")
    if len(parts) != 3 or not all(parts):
        return False
    try:
        header = json.loads(_decode_base64url(parts[0]))
        claims = json.loads(_decode_base64url(parts[1]))
    except (ValueError, TypeError, json.JSONDecodeError):
        return False
    return (
        isinstance(header, dict)
        and header.get("alg") == "HS256"
        and header.get("typ") == "JWT"
        and isinstance(claims, dict)
        and claims.get("iss") == "supabase"
        and claims.get("role") == "anon"
        and isinstance(claims.get("exp"), int)
    )


def _decode_base64url(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def is_expected_project_url(url: str | None, expected_host: str | None) -> bool:
    if not url or not expected_host:
        return False
    if expected_host != expected_host.strip().lower() or "/" in expected_host or ":" in expected_host:
        return False
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme == "https"
            and parsed.hostname == expected_host
            and parsed.netloc == expected_host
            and not parsed.username
            and not parsed.password
            and parsed.path == ""
            and parsed.query == ""
            and parsed.fragment == ""
        )
    except ValueError:
        return False


@dataclass(frozen=True)
class Settings:
    supabase_url: str | None
    project_host: str | None
    publishable_key: str | None
    postgrest_timeout_seconds: float
    cors_origins: tuple[str, ...]

    def __post_init__(self) -> None:
        configured = any((self.supabase_url, self.project_host, self.publishable_key))
        if configured and not self.is_ready_for_auth():
            raise ValueError("Invalid Supabase prototype configuration.")

    @classmethod
    def from_environment(cls) -> "Settings":
        # Presence alone is enough to reject privileged key configuration; the
        # value is never read into an object, logged, or included in an error.
        if os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SECRET_KEY"):
            raise ValueError("Invalid Supabase prototype configuration.")
        url = os.getenv("SUPABASE_URL", "").strip().rstrip("/") or None
        host = os.getenv("SUPABASE_PROJECT_HOST", "").strip().lower() or None
        key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip() or None
        origins = tuple(
            part.strip()
            for part in os.getenv("APP_CORS_ORIGINS", "http://localhost:5173").split(",")
            if part.strip()
        )
        try:
            timeout = float(os.getenv("POSTGREST_TIMEOUT_SECONDS", "5"))
        except ValueError:
            timeout = 5.0
        return cls(
            supabase_url=url,
            project_host=host,
            publishable_key=key,
            postgrest_timeout_seconds=max(0.1, min(timeout, 30.0)),
            cors_origins=origins,
        )

    @property
    def issuer(self) -> str | None:
        return f"{self.supabase_url}/auth/v1" if self.supabase_url else None

    @property
    def jwks_url(self) -> str | None:
        return f"{self.supabase_url}/auth/v1/.well-known/jwks.json" if self.supabase_url else None

    @property
    def rest_url(self) -> str | None:
        return f"{self.supabase_url}/rest/v1" if self.supabase_url else None

    @property
    def jwt_audience(self) -> str:
        return JWT_AUDIENCE

    @property
    def postgrest_schema(self) -> str:
        return POSTGREST_SCHEMA

    def is_ready_for_auth(self) -> bool:
        return bool(
            is_expected_project_url(self.supabase_url, self.project_host)
            and is_safe_supabase_api_key(self.publishable_key)
        )
