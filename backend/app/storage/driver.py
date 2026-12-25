"""Storage driver abstraction supporting local filesystem, private Supabase Storage, and optional S3/R2."""

from __future__ import annotations

from abc import ABC, abstractmethod
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote
import uuid

try:
    import httpx
except ImportError:  # pragma: no cover - allows stdlib-only local checks when httpx is absent
    httpx = None  # type: ignore[assignment]

if TYPE_CHECKING:
    from app.core.config import Settings

logger = logging.getLogger(__name__)


def normalize_storage_key(key: str) -> str:
    """Validate and normalize a relative POSIX object storage key, rejecting path traversal and unsafe characters."""
    if not isinstance(key, str):
        raise ValueError("Storage key must be a string.")
    if "\x00" in key or "\\" in key or "\r" in key or "\n" in key:
        raise ValueError("Storage key contains invalid characters.")

    cleaned = key.strip().lstrip("/")
    if not cleaned:
        raise ValueError("Storage key cannot be empty.")

    parts = cleaned.split("/")
    normalized_parts: list[str] = []
    for segment in parts:
        if not segment or segment in (".", ".."):
            raise ValueError("Storage key contains invalid path segment or traversal.")
        normalized_parts.append(segment)

    return "/".join(normalized_parts)


class StorageDriver(ABC):
    """Abstract interface for organization-scoped object storage backends."""

    driver_name: str = "abstract"

    @abstractmethod
    def save_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        """Persist raw bytes under key and return the normalized storage key."""

    @abstractmethod
    def read_bytes(self, key: str) -> bytes | None:
        """Read raw bytes for key, returning None if the object does not exist."""

    @abstractmethod
    def delete_bytes(self, key: str) -> bool:
        """Delete object at key. Returns True if an object was deleted, False if it did not exist."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True if an object exists at key, False otherwise."""

    @abstractmethod
    def check_health(self) -> tuple[bool, str]:
        """Verify storage backend availability and security posture."""


class LocalStorageDriver(StorageDriver):
    """Local filesystem storage driver for local development and isolated tests."""

    driver_name = "local"

    def __init__(self, base_dir: str) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> tuple[str, Path]:
        normalized = normalize_storage_key(key)
        target = (self.base_dir / normalized).resolve()
        try:
            target.relative_to(self.base_dir)
        except ValueError as exc:
            raise ValueError("Storage key escapes configured base directory.") from exc
        if target == self.base_dir:
            raise ValueError("Storage key must reference a file path.")
        return normalized, target

    def save_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        normalized, target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return normalized

    def read_bytes(self, key: str) -> bytes | None:
        _, target = self._resolve(key)
        if not target.is_file():
            return None
        return target.read_bytes()

    def delete_bytes(self, key: str) -> bool:
        _, target = self._resolve(key)
        if not target.is_file():
            return False
        target.unlink()
        return True

    def exists(self, key: str) -> bool:
        _, target = self._resolve(key)
        return target.is_file()

    def check_health(self) -> tuple[bool, str]:
        try:
            self.base_dir.mkdir(parents=True, exist_ok=True)
            probe = self.base_dir / f".healthcheck-{uuid.uuid4().hex}"
            probe.write_bytes(b"ok")
            probe.unlink(missing_ok=True)
            return True, "ok"
        except Exception as exc:
            logger.warning("Local storage health check failed: %s", exc)
            return False, f"Local storage unavailable: {exc.__class__.__name__}"


class SupabaseStorageDriver(StorageDriver):
    """Server-side private Supabase Storage REST API driver using httpx and service-role authentication."""

    driver_name = "supabase"

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket: str,
        timeout_seconds: float = 30.0,
        client: Any | None = None,
    ) -> None:
        clean_url = (supabase_url or "").strip().rstrip("/")
        clean_key = (service_role_key or "").strip()
        clean_bucket = (bucket or "").strip()
        if not clean_url:
            raise ValueError("SUPABASE_URL is required for SupabaseStorageDriver.")
        if not clean_key:
            raise ValueError("SUPABASE_SERVICE_ROLE_KEY is required for SupabaseStorageDriver.")
        if not clean_bucket:
            raise ValueError("SUPABASE_STORAGE_BUCKET is required for SupabaseStorageDriver.")

        self._base_url = clean_url
        self._service_role_key = clean_key
        self._bucket = clean_bucket
        self._timeout_seconds = float(timeout_seconds or 30.0)
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if httpx is None:
            raise RuntimeError("httpx package is required for SupabaseStorageDriver.")
        self._client = httpx.Client(timeout=self._timeout_seconds)
        return self._client

    def _auth_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._service_role_key}",
            "apikey": self._service_role_key,
        }
        if extra:
            headers.update(extra)
        return headers

    def _object_url(self, normalized_key: str) -> str:
        encoded_bucket = quote(self._bucket, safe="")
        encoded_key = quote(normalized_key, safe="/")
        return f"{self._base_url}/storage/v1/object/{encoded_bucket}/{encoded_key}"

    def _bucket_delete_url(self) -> str:
        encoded_bucket = quote(self._bucket, safe="")
        return f"{self._base_url}/storage/v1/object/{encoded_bucket}"

    def _bucket_info_url(self) -> str:
        encoded_bucket = quote(self._bucket, safe="")
        return f"{self._base_url}/storage/v1/bucket/{encoded_bucket}"

    @staticmethod
    def _is_not_found_response(response: Any) -> bool:
        if response.status_code == 404:
            return True
        if response.status_code == 400:
            try:
                payload = response.json()
            except Exception:
                payload = None
            if isinstance(payload, dict):
                status_code = str(payload.get("statusCode", "")).strip()
                error_val = str(payload.get("error", "")).lower()
                message_val = str(payload.get("message", "")).lower()
                if status_code == "404" or "not_found" in error_val or "not found" in message_val:
                    return True
        return False

    def _request(self, method: str, url: str, operation: str, **kwargs: Any) -> Any:
        client = self._get_client()
        timeout_exc_types = (httpx.TimeoutException,) if httpx is not None else ()
        http_exc_types = (httpx.HTTPError,) if httpx is not None else ()
        try:
            return client.request(method, url, **kwargs)
        except timeout_exc_types as exc:
            logger.warning("Supabase Storage %s timed out", operation)
            raise RuntimeError(f"Supabase Storage {operation} timed out.") from exc
        except http_exc_types as exc:
            logger.warning("Supabase Storage %s network error: %s", operation, exc.__class__.__name__)
            raise RuntimeError(f"Supabase Storage {operation} network error ({exc.__class__.__name__}).") from exc

    def save_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        normalized = normalize_storage_key(key)
        headers = self._auth_headers(
            {
                "Content-Type": content_type or "application/octet-stream",
                "x-upsert": "true",
            }
        )
        resp = self._request(
            "POST",
            self._object_url(normalized),
            operation="upload",
            headers=headers,
            content=data,
        )
        if resp.status_code not in (200, 201):
            raise RuntimeError(f"Supabase Storage upload failed with HTTP {resp.status_code}.")
        return normalized

    def read_bytes(self, key: str) -> bytes | None:
        normalized = normalize_storage_key(key)
        resp = self._request(
            "GET",
            self._object_url(normalized),
            operation="download",
            headers=self._auth_headers(),
        )
        if resp.status_code == 200:
            return bytes(resp.content)
        if self._is_not_found_response(resp):
            return None
        raise RuntimeError(f"Supabase Storage download failed with HTTP {resp.status_code}.")

    def delete_bytes(self, key: str) -> bool:
        normalized = normalize_storage_key(key)
        resp = self._request(
            "DELETE",
            self._bucket_delete_url(),
            operation="delete",
            headers=self._auth_headers({"Content-Type": "application/json"}),
            json={"prefixes": [normalized]},
        )
        if resp.status_code == 404:
            return False
        if resp.status_code not in (200, 204):
            raise RuntimeError(f"Supabase Storage delete failed with HTTP {resp.status_code}.")
        if resp.status_code == 204:
            return True
        try:
            payload = resp.json()
        except Exception:
            return False
        return isinstance(payload, list) and len(payload) > 0

    def exists(self, key: str) -> bool:
        normalized = normalize_storage_key(key)
        resp = self._request(
            "HEAD",
            self._object_url(normalized),
            operation="exists check",
            headers=self._auth_headers(),
        )
        if resp.status_code == 200:
            return True
        if resp.status_code in (400, 404):
            return False
        raise RuntimeError(f"Supabase Storage exists check failed with HTTP {resp.status_code}.")

    def check_health(self) -> tuple[bool, str]:
        try:
            resp = self._request(
                "GET",
                self._bucket_info_url(),
                operation="health check",
                headers=self._auth_headers(),
            )
        except RuntimeError as exc:
            return False, str(exc)
        except Exception as exc:
            logger.warning("Supabase Storage health check error: %s", exc.__class__.__name__)
            return False, f"Supabase Storage health check failed ({exc.__class__.__name__})."

        if resp.status_code != 200:
            return False, f"Supabase Storage bucket check failed with HTTP {resp.status_code}."

        try:
            payload = resp.json()
        except Exception:
            return False, "Supabase Storage returned invalid bucket metadata."

        if isinstance(payload, dict) and payload.get("public") is True:
            return False, "Supabase Storage bucket must be private (public=false)."

        return True, "ok"


class S3StorageDriver(StorageDriver):
    """Optional S3 / Cloudflare R2 storage driver (lazily imports boto3 only when configured)."""

    driver_name = "s3"

    def __init__(
        self,
        bucket: str,
        region: str | None = None,
        endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
    ) -> None:
        clean_bucket = (bucket or "").strip()
        if not clean_bucket:
            raise ValueError("S3_BUCKET is required for S3StorageDriver.")
        self._bucket = clean_bucket
        self._region = (region or "").strip() or None
        self._endpoint_url = (endpoint_url or "").strip() or None
        self._access_key_id = (access_key_id or "").strip() or None
        self._secret_access_key = (secret_access_key or "").strip() or None
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        import boto3  # Lazy import so local/supabase modes never require boto3

        kwargs: dict[str, Any] = {}
        if self._region:
            kwargs["region_name"] = self._region
        if self._endpoint_url:
            kwargs["endpoint_url"] = self._endpoint_url
        if self._access_key_id and self._secret_access_key:
            kwargs["aws_access_key_id"] = self._access_key_id
            kwargs["aws_secret_access_key"] = self._secret_access_key
        self._client = boto3.client("s3", **kwargs)
        return self._client

    def save_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        normalized = normalize_storage_key(key)
        self._get_client().put_object(
            Bucket=self._bucket,
            Key=normalized,
            Body=data,
            ContentType=content_type or "application/octet-stream",
        )
        return normalized

    def read_bytes(self, key: str) -> bytes | None:
        normalized = normalize_storage_key(key)
        try:
            resp = self._get_client().get_object(Bucket=self._bucket, Key=normalized)
            return resp["Body"].read()
        except Exception as exc:
            err_code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
            if err_code in ("NoSuchKey", "404", "NotFound"):
                return None
            raise

    def delete_bytes(self, key: str) -> bool:
        normalized = normalize_storage_key(key)
        if not self.exists(normalized):
            return False
        self._get_client().delete_object(Bucket=self._bucket, Key=normalized)
        return True

    def exists(self, key: str) -> bool:
        normalized = normalize_storage_key(key)
        try:
            self._get_client().head_object(Bucket=self._bucket, Key=normalized)
            return True
        except Exception as exc:
            err_code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
            if err_code in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def check_health(self) -> tuple[bool, str]:
        try:
            self._get_client().head_bucket(Bucket=self._bucket)
            return True, "ok"
        except Exception as exc:
            logger.warning("S3 storage health check failed: %s", exc.__class__.__name__)
            return False, f"S3 storage unavailable: {exc.__class__.__name__}"


def get_storage_driver(cfg: Settings | None = None) -> StorageDriver:
    """Instantiate the configured storage driver from application settings."""
    if cfg is None:
        from app.core.config import settings as active_cfg
    else:
        active_cfg = cfg

    driver_name = (active_cfg.STORAGE_DRIVER or "local").strip().lower()
    if driver_name == "supabase":
        return SupabaseStorageDriver(
            supabase_url=active_cfg.SUPABASE_URL or "",
            service_role_key=active_cfg.SUPABASE_SERVICE_ROLE_KEY or "",
            bucket=active_cfg.SUPABASE_STORAGE_BUCKET,
            timeout_seconds=active_cfg.SUPABASE_STORAGE_TIMEOUT_SECONDS,
        )
    if driver_name == "s3":
        return S3StorageDriver(
            bucket=active_cfg.S3_BUCKET or "",
            region=active_cfg.S3_REGION,
            endpoint_url=active_cfg.S3_ENDPOINT_URL,
            access_key_id=active_cfg.S3_ACCESS_KEY_ID,
            secret_access_key=active_cfg.S3_SECRET_ACCESS_KEY,
        )
    if driver_name == "local":
        return LocalStorageDriver(active_cfg.LOCAL_STORAGE_DIR)
    raise ValueError(f"Unsupported STORAGE_DRIVER: {driver_name!r}")
