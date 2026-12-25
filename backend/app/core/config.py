from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlparse
import re
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_SECRET_MARKERS = (
    "billcraft-dev-jwt-secret-change-in-production",
    "billcraft-dev-refresh-secret-change-in-production",
    "change-this",
    "replace-with-strong",
    "secret",
    "changeme",
)

_LOCAL_DB_HOSTS = {"", "localhost", "127.0.0.1", "::1", "postgres", "db"}
_BUCKET_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,62}$")
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_DIR.parent


def parse_database_url_parts(url: str) -> tuple[str, int | None, dict[str, list[str]]]:
    """Parse PostgreSQL URL hostname, port, and lower-cased query parameters."""
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").strip().lower()
    try:
        port = parsed.port
    except ValueError:
        port = None
    query = {k.lower(): v for k, v in parse_qs(parsed.query).items()}
    return host, port, query


def is_remote_database_url(url: str) -> bool:
    host, _, _ = parse_database_url_parts(url)
    return host not in _LOCAL_DB_HOSTS


def is_supabase_database_url(url: str) -> bool:
    host, _, _ = parse_database_url_parts(url)
    return host.endswith(".supabase.co") or host.endswith(".supabase.com")


def is_transaction_pooler_url(url: str) -> bool:
    """Detect Supabase Supavisor / PgBouncer transaction pooler connections (port 6543 or pgbouncer=true)."""
    host, port, query = parse_database_url_parts(url)
    if query.get("pgbouncer", [""])[0].lower() in ("1", "true", "yes"):
        return True
    if port == 6543:
        return True
    if host.endswith(".pooler.supabase.com") and port == 6543:
        return True
    return False


class Settings(BaseSettings):
    APP_NAME: str = "BillCraft API"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: Literal["development", "test", "staging", "production"] = "development"

    # PostgreSQL / Supabase Cloud PostgreSQL Configuration
    DATABASE_URL: str = "postgresql+psycopg://billcraft:billcraft@localhost:5432/billcraft"
    DIRECT_DATABASE_URL: str | None = None
    DB_SSL_MODE: Literal["auto", "disable", "allow", "prefer", "require", "verify-ca", "verify-full"] = "auto"
    DB_USE_POOLER: Literal["auto", "true", "false"] = "auto"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    DB_STATEMENT_TIMEOUT_MS: int = 30000

    # Existing FastAPI JWT Authentication
    JWT_SECRET: str = "billcraft-dev-jwt-secret-change-in-production"
    JWT_REFRESH_SECRET: str = "billcraft-dev-refresh-secret-change-in-production"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14

    # Storage Configuration ("local" for dev, "supabase" for production Supabase Storage, optional "s3")
    STORAGE_DRIVER: Literal["local", "supabase", "s3"] = "local"
    LOCAL_STORAGE_DIR: str = "./storage"

    # Supabase Storage Configuration (server-side only, private bucket, validated when STORAGE_DRIVER=supabase)
    SUPABASE_URL: str | None = None
    SUPABASE_SERVICE_ROLE_KEY: str | None = None
    SUPABASE_STORAGE_BUCKET: str = "billcraft-documents"
    SUPABASE_STORAGE_TIMEOUT_SECONDS: float = 30.0

    # Optional S3 / Cloudflare R2 Settings (never required when STORAGE_DRIVER=local or STORAGE_DRIVER=supabase)
    S3_BUCKET: str | None = None
    S3_REGION: str | None = None
    S3_ENDPOINT_URL: str | None = None
    S3_ACCESS_KEY_ID: str | None = None
    S3_SECRET_ACCESS_KEY: str | None = None

    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173"
    TRUSTED_HOSTS: str = "*"
    APP_URL: str | None = None

    # Security, Logging & Operations
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: Literal["text", "json"] = "text"
    ENABLE_API_DOCS: bool | None = None
    EXPOSE_ERROR_DETAILS: bool | None = None
    FORCE_HTTPS_HEADERS: bool = False
    REQUEST_TIMEOUT_SECONDS: float = 45.0
    MAX_UPLOAD_REQUEST_BYTES: int = 10 * 1024 * 1024
    MAX_ORGANIZATION_LOGO_BYTES: int = 20 * 1024 * 1024

    # Rate Limiting (SlowAPI)
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_DEFAULT: str = "120/minute"
    RATE_LIMIT_AUTH: str = "15/minute"
    RATE_LIMIT_PUBLIC: str = "30/minute"

    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT / ".env", _BACKEND_DIR / ".env"),
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_deployed_env(self) -> bool:
        return self.ENVIRONMENT in ("staging", "production")

    @property
    def docs_enabled(self) -> bool:
        if self.ENABLE_API_DOCS is not None:
            return self.ENABLE_API_DOCS
        return not self.is_production

    @property
    def expose_error_details(self) -> bool:
        if self.EXPOSE_ERROR_DETAILS is not None:
            return self.EXPOSE_ERROR_DETAILS
        return not self.is_production

    @property
    def effective_migration_database_url(self) -> str:
        """Prefer DIRECT_DATABASE_URL (direct/session pooler) for Alembic migrations, falling back to DATABASE_URL."""
        direct = (self.DIRECT_DATABASE_URL or "").strip()
        return direct or (self.DATABASE_URL or "").strip()

    @property
    def uses_transaction_pooler(self) -> bool:
        mode = (self.DB_USE_POOLER or "auto").strip().lower()
        if mode == "true":
            return True
        if mode == "false":
            return False
        return is_transaction_pooler_url(self.DATABASE_URL)

    def resolve_ssl_mode(self, url: str | None = None) -> str | None:
        """Resolve effective libpq sslmode for a PostgreSQL URL without duplicating an explicit query param."""
        target = (url or self.DATABASE_URL or "").strip()
        _, _, query = parse_database_url_parts(target)
        if "sslmode" in query and query["sslmode"]:
            return None
        configured = (self.DB_SSL_MODE or "auto").strip().lower()
        if configured != "auto":
            return configured
        if is_remote_database_url(target):
            return "require"
        return None

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]
        if self.APP_URL and self.APP_URL.strip():
            app_origin = self.APP_URL.strip().rstrip("/")
            if app_origin not in origins:
                origins.append(app_origin)
        return origins

    @property
    def trusted_hosts_list(self) -> list[str]:
        hosts = [h.strip() for h in (self.TRUSTED_HOSTS or "*").split(",") if h.strip()]
        return hosts or ["*"]

    @model_validator(mode="after")
    def validate_storage_and_database_settings(self) -> "Settings":
        db_url = (self.DATABASE_URL or "").strip()
        if not db_url.startswith("postgresql"):
            raise ValueError(
                "DATABASE_URL must target PostgreSQL (postgresql+psycopg://...); SQLite fallback is prohibited in FastAPI."
            )

        direct_url = (self.DIRECT_DATABASE_URL or "").strip()
        if direct_url and not direct_url.startswith("postgresql"):
            raise ValueError("DIRECT_DATABASE_URL must target PostgreSQL (postgresql+psycopg://...).")

        # Enforce TLS on remote/Supabase PostgreSQL connections
        for label, url_val in (("DATABASE_URL", db_url), ("DIRECT_DATABASE_URL", direct_url)):
            if not url_val:
                continue
            remote = is_remote_database_url(url_val)
            is_supa = is_supabase_database_url(url_val)
            _, _, query = parse_database_url_parts(url_val)
            url_ssl = query.get("sslmode", [""])[0].lower()
            configured_ssl = (self.DB_SSL_MODE or "auto").strip().lower()
            effective_ssl = url_ssl or (
                "require" if (configured_ssl == "auto" and remote) else configured_ssl
            )
            if (is_supa or (remote and self.is_deployed_env)) and effective_ssl in ("disable", "allow", "prefer"):
                raise ValueError(
                    f"{label} targets a remote/Supabase PostgreSQL host and requires TLS (sslmode=require, verify-ca, or verify-full)."
                )

        if self.is_deployed_env:
            jwt_sec = (self.JWT_SECRET or "").strip()
            ref_sec = (self.JWT_REFRESH_SECRET or "").strip()
            for label, val in (("JWT_SECRET", jwt_sec), ("JWT_REFRESH_SECRET", ref_sec)):
                lower = val.lower()
                if len(val) < 32 or any(marker == lower or lower.startswith(marker) for marker in _INSECURE_SECRET_MARKERS):
                    raise ValueError(
                        f"{label} must be a strong, non-default secret of at least 32 characters when ENVIRONMENT={self.ENVIRONMENT}."
                    )
            if jwt_sec == ref_sec:
                raise ValueError("JWT_SECRET and JWT_REFRESH_SECRET must be distinct in staging/production.")

        if self.is_production:
            origins = self.cors_origins_list
            if not origins or "*" in origins:
                raise ValueError("CORS_ORIGINS must specify explicit allowed origins (wildcard '*' is prohibited in production).")

        driver = (self.STORAGE_DRIVER or "local").strip().lower()
        if driver not in ("local", "supabase", "s3"):
            raise ValueError(
                f"Unsupported STORAGE_DRIVER: {self.STORAGE_DRIVER!r}. Must be 'local', 'supabase', or 's3'."
            )
        self.STORAGE_DRIVER = driver  # type: ignore[assignment]

        if driver == "local":
            if not self.LOCAL_STORAGE_DIR or not self.LOCAL_STORAGE_DIR.strip():
                self.LOCAL_STORAGE_DIR = "./storage"
            return self

        if driver == "supabase":
            supa_url = (self.SUPABASE_URL or "").strip().rstrip("/")
            if not supa_url:
                raise ValueError("SUPABASE_URL is required when STORAGE_DRIVER=supabase.")
            if self.is_deployed_env and not supa_url.startswith("https://"):
                raise ValueError("SUPABASE_URL must use https:// in staging/production.")
            if not (supa_url.startswith("https://") or supa_url.startswith("http://")):
                raise ValueError("SUPABASE_URL must be a valid http(s) URL.")
            self.SUPABASE_URL = supa_url

            service_key = (self.SUPABASE_SERVICE_ROLE_KEY or "").strip()
            if not service_key:
                raise ValueError("SUPABASE_SERVICE_ROLE_KEY is required when STORAGE_DRIVER=supabase.")
            self.SUPABASE_SERVICE_ROLE_KEY = service_key

            bucket = (self.SUPABASE_STORAGE_BUCKET or "").strip()
            if not bucket or not _BUCKET_NAME_RE.match(bucket):
                raise ValueError("SUPABASE_STORAGE_BUCKET must be a valid private bucket name when STORAGE_DRIVER=supabase.")
            self.SUPABASE_STORAGE_BUCKET = bucket
            return self

        # Optional legacy S3 / R2 support: validated ONLY when STORAGE_DRIVER == "s3"
        if not self.S3_BUCKET or not self.S3_BUCKET.strip():
            raise ValueError("S3_BUCKET is required when STORAGE_DRIVER=s3.")

        has_access_key = bool(self.S3_ACCESS_KEY_ID and self.S3_ACCESS_KEY_ID.strip())
        has_secret_key = bool(self.S3_SECRET_ACCESS_KEY and self.S3_SECRET_ACCESS_KEY.strip())
        if has_access_key != has_secret_key:
            raise ValueError("Both S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY must be set together when STORAGE_DRIVER=s3.")
        if self.S3_ENDPOINT_URL and self.S3_ENDPOINT_URL.strip() and not (has_access_key and has_secret_key):
            raise ValueError(
                "S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY are required for custom S3/R2 endpoints when STORAGE_DRIVER=s3."
            )
        return self


settings = Settings()
