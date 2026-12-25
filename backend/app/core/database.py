import logging
from collections.abc import Mapping
from typing import Any
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from sqlalchemy.pool import NullPool
from app.core.config import Settings, settings

logger = logging.getLogger(__name__)


def build_engine_kwargs(
    cfg: Settings,
    *,
    url_override: str | None = None,
    for_migrations: bool = False,
) -> tuple[str, dict[str, Any]]:
    """Build SQLAlchemy 2 + psycopg3 engine arguments compatible with local PostgreSQL and Supabase Cloud.

    - Enforces TLS (`sslmode=require`) for remote/Supabase connections unless already specified in the URL.
    - When targeting Supabase Supavisor transaction pooler (port 6543 / `DB_USE_POOLER=true`):
      * Disables psycopg3 server-side prepared statements (`prepare_threshold=None`).
      * Omits unsupported startup `options` (`-c statement_timeout=...`).
      * Uses `NullPool` to avoid double-pooling behind Supavisor.
    - For direct/session connections (including Alembic migrations via `DIRECT_DATABASE_URL`):
      * Preserves SQLAlchemy connection pooling (or `NullPool` for migrations) and applies `statement_timeout`.
    """
    target_url = (
        url_override
        if url_override is not None
        else (cfg.effective_migration_database_url if for_migrations else cfg.DATABASE_URL)
    ).strip()

    connect_args: dict[str, Any] = {}
    ssl_mode = cfg.resolve_ssl_mode(target_url)
    if ssl_mode:
        connect_args["sslmode"] = ssl_mode

    use_tx_pooler = (not for_migrations) and cfg.uses_transaction_pooler

    if use_tx_pooler:
        # Supavisor / PgBouncer transaction pooling requires prepared statements disabled
        # and does not accept arbitrary startup options like `-c statement_timeout=...`.
        connect_args["prepare_threshold"] = None
        engine_kwargs: dict[str, Any] = {
            "poolclass": NullPool,
            "pool_pre_ping": True,
            "connect_args": connect_args,
            "future": True,
        }
        return target_url, engine_kwargs

    if (
        not for_migrations
        and target_url.startswith("postgresql")
        and int(cfg.DB_STATEMENT_TIMEOUT_MS) > 0
    ):
        connect_args["options"] = f"-c statement_timeout={int(cfg.DB_STATEMENT_TIMEOUT_MS)}"

    if for_migrations:
        engine_kwargs = {
            "poolclass": NullPool,
            "connect_args": connect_args,
            "future": True,
        }
        return target_url, engine_kwargs

    engine_kwargs = {
        "pool_pre_ping": True,
        "pool_size": max(1, int(cfg.DB_POOL_SIZE)),
        "max_overflow": max(0, int(cfg.DB_MAX_OVERFLOW)),
        "pool_timeout": max(1, int(cfg.DB_POOL_TIMEOUT)),
        "pool_recycle": max(60, int(cfg.DB_POOL_RECYCLE)),
        "connect_args": connect_args,
        "future": True,
    }
    return target_url, engine_kwargs


_engine_url, _engine_kwargs = build_engine_kwargs(settings)
engine = create_engine(_engine_url, **_engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def verify_runtime_database_role() -> None:
    """Fail closed unless the normal runtime engine has the restricted application role."""
    expected_fields = {
        "runtime_user",
        "is_superuser",
        "bypasses_rls",
        "can_create_db",
        "can_create_role",
    }

    def fail(reason: str) -> None:
        try:
            engine.dispose()
        except Exception:
            pass
        raise RuntimeError(
            f"FastAPI startup blocked: runtime database role verification failed ({reason})."
        ) from None

    role_check = text(
        """
        SELECT
            current_user AS runtime_user,
            r.rolsuper AS is_superuser,
            r.rolbypassrls AS bypasses_rls,
            r.rolcreatedb AS can_create_db,
            r.rolcreaterole AS can_create_role
        FROM pg_catalog.pg_roles AS r
        WHERE r.rolname = current_user
        """
    )

    try:
        with engine.connect() as connection:
            rows = connection.execute(role_check).mappings().all()
    except Exception:
        fail("unable to read role metadata using DATABASE_URL")

    if not isinstance(rows, (list, tuple)):
        fail("unexpected query result shape")
    if not rows:
        fail("no role record returned")
    if len(rows) != 1:
        fail("multiple role records returned")

    row = rows[0]
    if not isinstance(row, Mapping):
        fail("unexpected role record shape")
    try:
        missing_fields = expected_fields.difference(row.keys())
        values = {field: row[field] for field in expected_fields if field in row}
    except Exception:
        fail("unexpected role record shape")
    if missing_fields:
        fail("role record is missing required fields")
    if any(value is None for value in values.values()):
        fail("role record contains NULL values")

    failures = []
    if values["runtime_user"] != "billcraft_app":
        failures.append("current_user must be billcraft_app")
    for column, attribute in (
        ("is_superuser", "rolsuper"),
        ("bypasses_rls", "rolbypassrls"),
        ("can_create_db", "rolcreatedb"),
        ("can_create_role", "rolcreaterole"),
    ):
        if values[column] is not False:
            failures.append(f"{attribute} must be false")

    if failures:
        fail("; ".join(failures))


class Base(DeclarativeBase):
    pass


from app.core.rls import clear_rls_context  # noqa: E402  (registers Session after_begin RLS hook)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        clear_rls_context(db)
        db.close()


def check_database_connectivity() -> tuple[bool, str]:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:
        logger.error("PostgreSQL connectivity check failed: %s", exc)
        if settings.expose_error_details:
            return False, str(exc)
        return False, "Database unavailable"
