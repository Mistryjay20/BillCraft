"""Transaction-scoped PostgreSQL Row Level Security (RLS) context binding.

Uses PostgreSQL transaction-local GUCs (`set_config(..., true)`, equivalent to `SET LOCAL`)
so tenant/auth context:
- Is always bound before tenant queries execute.
- Is automatically reapplied on every new transaction started on the same SQLAlchemy Session
  (including follow-up transactions after mid-request `db.commit()` calls).
- Automatically clears on `COMMIT`/`ROLLBACK` and is never leaked across requests or pooled
  connections (compatible with both Supavisor Session Pooler and Transaction Pooler).
"""

from contextlib import contextmanager
import uuid

from sqlalchemy import event, text
from sqlalchemy.orm import Session

RLS_INFO_KEY = "_billcraft_rls_ctx"
VALID_CONTEXT_MODES = frozenset({"tenant", "auth", "public_quotation"})

_EMPTY_RLS_CTX: dict[str, str] = {
    "org_id": "",
    "user_id": "",
    "mode": "tenant",
    "public_token_hash": "",
}

_SET_CONFIG_SQL = text(
    """
    SELECT
        set_config('app.current_org_id', :org_id, true),
        set_config('app.current_user_id', :user_id, true),
        set_config('app.context_mode', :mode, true),
        set_config('app.public_token_hash', :public_token_hash, true)
    """
)


def _normalize_uuid(val: uuid.UUID | str | None) -> str:
    if val is None or val == "":
        return ""
    if isinstance(val, uuid.UUID):
        return str(val)
    return str(uuid.UUID(str(val).strip()))


def _build_ctx(
    *,
    org_id: uuid.UUID | str | None = None,
    user_id: uuid.UUID | str | None = None,
    mode: str = "tenant",
    public_token_hash: str | None = None,
) -> dict[str, str]:
    clean_mode = (mode or "tenant").strip()
    if clean_mode not in VALID_CONTEXT_MODES:
        raise ValueError(f"Unsupported RLS context mode: {clean_mode!r}")
    return {
        "org_id": _normalize_uuid(org_id),
        "user_id": _normalize_uuid(user_id),
        "mode": clean_mode,
        "public_token_hash": (public_token_hash or "").strip(),
    }


def apply_rls_context_to_connection(connection, ctx: dict[str, str]) -> None:
    """Apply transaction-local RLS GUCs directly on a PostgreSQL SQLAlchemy Connection."""
    if connection.dialect.name != "postgresql":
        return
    connection.execute(_SET_CONFIG_SQL, ctx)


def set_rls_context(
    db: Session,
    *,
    org_id: uuid.UUID | str | None = None,
    user_id: uuid.UUID | str | None = None,
    mode: str = "tenant",
    public_token_hash: str | None = None,
) -> dict[str, str]:
    """Bind transaction-scoped RLS context on the SQLAlchemy Session.

    Stores the context on `db.info` so any subsequent transaction started on this Session
    automatically applies it via the `after_begin` hook, and immediately applies it to the
    active PostgreSQL transaction if one is already open.
    """
    ctx = _build_ctx(
        org_id=org_id,
        user_id=user_id,
        mode=mode,
        public_token_hash=public_token_hash,
    )
    db.info[RLS_INFO_KEY] = ctx
    if db.in_transaction():
        apply_rls_context_to_connection(db.connection(), ctx)
    return ctx


def clear_rls_context(db: Session) -> None:
    """Clear Session-level RLS context and reset GUCs if a transaction is currently active."""
    db.info.pop(RLS_INFO_KEY, None)
    if db.in_transaction():
        try:
            apply_rls_context_to_connection(db.connection(), _EMPTY_RLS_CTX)
        except Exception:
            # Connection may already be invalidated/rolling back during error teardown
            pass


@contextmanager
def rls_context_scope(
    db: Session,
    *,
    org_id: uuid.UUID | str | None = None,
    user_id: uuid.UUID | str | None = None,
    mode: str = "tenant",
    public_token_hash: str | None = None,
):
    """Temporarily apply a scoped RLS context and unconditionally restore the previous context."""
    previous = db.info.get(RLS_INFO_KEY)
    previous_copy = dict(previous) if isinstance(previous, dict) else None
    set_rls_context(
        db,
        org_id=org_id,
        user_id=user_id,
        mode=mode,
        public_token_hash=public_token_hash,
    )
    try:
        yield
    finally:
        if previous_copy is not None:
            db.info[RLS_INFO_KEY] = previous_copy
            if db.in_transaction():
                apply_rls_context_to_connection(db.connection(), previous_copy)
        else:
            clear_rls_context(db)


@event.listens_for(Session, "after_begin")
def _apply_rls_on_after_begin(session: Session, _transaction, connection) -> None:
    """Guarantee every PostgreSQL transaction starts with explicit local RLS GUC state."""
    if connection.dialect.name != "postgresql":
        return
    ctx = session.info.get(RLS_INFO_KEY) or _EMPTY_RLS_CTX
    apply_rls_context_to_connection(connection, ctx)
