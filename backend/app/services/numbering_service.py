"""Organization-scoped invoice and quotation number formatting/allocation."""

import re
import uuid
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import DocumentSequence, Invoice, Organization, OrganizationSetting, Quotation


_TOKEN_RE = re.compile(r"\{([^{}]*)\}")
_NAMED_TOKENS = {"PREFIX", "SUFFIX", "YYYY", "YY", "MM", "DD", "SEQ"}
_CUSTOM_SEQUENCE_BUCKET = "__custom__"


def validate_number_pattern(pattern: str | None) -> str | None:
    """Validate the documented token syntax; return a trimmed pattern or None."""
    if pattern is None or not pattern.strip():
        return None
    clean = pattern.strip()
    if len(clean) > 128:
        raise ValueError("Numbering pattern must be at most 128 characters.")

    cursor = 0
    has_sequence = False
    for match in _TOKEN_RE.finditer(clean):
        literal = clean[cursor:match.start()]
        if "{" in literal or "}" in literal:
            raise ValueError("Numbering pattern contains an unmatched brace.")
        token = match.group(1)
        if token not in _NAMED_TOKENS and not re.fullmatch(r"#{1,12}", token):
            raise ValueError(f"Unsupported numbering token '{{{token}}}'.")
        if token == "SEQ" or token.startswith("#"):
            has_sequence = True
        cursor = match.end()
    if "{" in clean[cursor:] or "}" in clean[cursor:]:
        raise ValueError("Numbering pattern contains an unmatched brace.")
    if not has_sequence:
        raise ValueError("Numbering pattern must include {SEQ} or a padded sequence token such as {####}.")
    return clean


def validate_number_format(
    pattern: str | None,
    *,
    prefix: str,
    suffix: str,
    start_number: int,
    padding: int,
) -> str | None:
    """Validate syntax and ensure the configured starting number fits storage."""
    clean = validate_number_pattern(pattern)
    if clean:
        render_number_pattern(
            clean,
            prefix=prefix,
            suffix=suffix,
            sequence=max(1, int(start_number)),
            padding=min(12, max(1, int(padding))),
            on_date=date.today(),
        )
    return clean


def render_number_pattern(
    pattern: str,
    *,
    prefix: str,
    suffix: str,
    sequence: int,
    padding: int,
    on_date: date,
) -> str:
    """Render a validated pattern with literal text preserved exactly."""
    values = {
        "PREFIX": prefix,
        "SUFFIX": suffix,
        "YYYY": f"{on_date.year:04d}",
        "YY": f"{on_date.year % 100:02d}",
        "MM": f"{on_date.month:02d}",
        "DD": f"{on_date.day:02d}",
        "SEQ": str(sequence).zfill(padding),
    }

    def replace(match: re.Match[str]) -> str:
        token = match.group(1)
        if token.startswith("#"):
            return str(sequence).zfill(len(token))
        return values[token]

    result = _TOKEN_RE.sub(replace, pattern)
    if len(result) > 64:
        raise ValueError("Generated document number exceeds the 64-character limit.")
    if not result:
        raise ValueError("Numbering pattern generated an empty document number.")
    return result


def _for_kind(settings: OrganizationSetting | None, doc_kind: str) -> tuple[str, str, int, int, str | None]:
    if doc_kind not in {"invoice", "quotation"}:
        raise ValueError("Document kind must be 'invoice' or 'quotation'.")
    if doc_kind == "invoice":
        prefix = settings.invoice_prefix if settings else "INV"
        suffix = settings.invoice_suffix if settings else ""
        start_num = settings.invoice_start_number if settings else 1
        padding = settings.invoice_padding if settings else 4
        pattern = settings.invoice_number_pattern if settings else None
    else:
        prefix = settings.quotation_prefix if settings else "QUO"
        suffix = settings.quotation_suffix if settings else ""
        start_num = settings.quotation_start_number if settings else 1
        padding = settings.quotation_padding if settings else 4
        pattern = settings.quotation_number_pattern if settings else None
    return (
        str(prefix or ("INV" if doc_kind == "invoice" else "QUO")),
        str(suffix or ""),
        max(1, int(start_num or 1)),
        min(12, max(1, int(padding or 4))),
        validate_number_pattern(pattern),
    )


def _as_date(value: date | datetime | str | None) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value:
        try:
            return date.fromisoformat(str(value).strip()[:10])
        except ValueError:
            # Preserve the legacy acceptance of free-form issue-date strings while
            # keeping date-token expansion deterministic for malformed input.
            return date.today()
    return date.today()


def _settings_for_update(db: Session, organization_id: uuid.UUID) -> OrganizationSetting | None:
    """Serialize allocation, including first-use sequence creation, on a stable row."""
    settings = db.execute(
        select(OrganizationSetting)
        .where(OrganizationSetting.organization_id == organization_id)
        .with_for_update()
    ).scalar_one_or_none()
    if settings is None:
        # Settings normally exist from organization bootstrap. Lock the parent row as
        # the stable serialization point if an older organization has no settings row.
        organization = db.execute(
            select(Organization).where(Organization.id == organization_id).with_for_update()
        ).scalar_one_or_none()
        if organization is None:
            raise ValueError("Organization not found for document numbering.")
        # Another transaction may have created settings while this request waited
        # for the organization lock; re-read instead of using stale defaults.
        settings = db.execute(
            select(OrganizationSetting)
            .where(OrganizationSetting.organization_id == organization_id)
            .with_for_update()
        ).scalar_one_or_none()
    return settings


def _sequence_bucket(settings: OrganizationSetting | None, pattern: str | None) -> str:
    return _CUSTOM_SEQUENCE_BUCKET if pattern else (settings.fiscal_year_label if settings else "2026")


def _read_sequence(db: Session, organization_id: uuid.UUID, doc_kind: str, bucket: str) -> DocumentSequence | None:
    return db.execute(
        select(DocumentSequence)
        .where(
            DocumentSequence.organization_id == organization_id,
            DocumentSequence.doc_kind == doc_kind,
            DocumentSequence.fiscal_year == bucket,
        )
        .with_for_update()
    ).scalar_one_or_none()


def _historical_max(db: Session, organization_id: uuid.UUID, doc_kind: str) -> int:
    value = db.execute(
        select(func.max(DocumentSequence.last_number)).where(
            DocumentSequence.organization_id == organization_id,
            DocumentSequence.doc_kind == doc_kind,
        )
    ).scalar_one()
    return int(value or 0)


def _number_in_use(db: Session, organization_id: uuid.UUID, doc_kind: str, number: str) -> bool:
    model = Invoice if doc_kind == "invoice" else Quotation
    number_column = model.invoice_number if doc_kind == "invoice" else model.quotation_number
    return db.execute(
        select(model.id)
        .where(model.organization_id == organization_id, number_column == number)
        .limit(1)
    ).scalar_one_or_none() is not None


def _format_number(
    settings: OrganizationSetting | None,
    doc_kind: str,
    sequence: int,
    fiscal_year: str,
    on_date: date,
) -> str:
    prefix, suffix, _start_num, padding, pattern = _for_kind(settings, doc_kind)
    if pattern:
        return render_number_pattern(
            pattern,
            prefix=prefix,
            suffix=suffix,
            sequence=sequence,
            padding=padding,
            on_date=on_date,
        )
    result = f"{prefix}-{fiscal_year}-{sequence:0{padding}d}"
    if len(result) > 64:
        raise ValueError("Generated document number exceeds the 64-character limit.")
    return result


def get_next_sequence_value(db: Session, organization_id: uuid.UUID, doc_kind: str) -> int:
    """Read the next sequence value without allocating or mutating database state."""
    settings = db.execute(
        select(OrganizationSetting).where(OrganizationSetting.organization_id == organization_id)
    ).scalar_one_or_none()
    _prefix, _suffix, start_num, _padding, pattern = _for_kind(settings, doc_kind)
    fiscal_year = _sequence_bucket(settings, pattern)
    sequence_row = db.execute(
        select(DocumentSequence).where(
            DocumentSequence.organization_id == organization_id,
            DocumentSequence.doc_kind == doc_kind,
            DocumentSequence.fiscal_year == fiscal_year,
        )
    ).scalar_one_or_none()
    historical = _historical_max(db, organization_id, doc_kind) if pattern else 0
    next_value = max(start_num, (sequence_row.last_number + 1) if sequence_row else 1, historical + 1)
    legacy_year = settings.fiscal_year_label if settings else "2026"
    while _number_in_use(
        db,
        organization_id,
        doc_kind,
        _format_number(settings, doc_kind, next_value, legacy_year, date.today()),
    ):
        next_value += 1
    return next_value


def get_next_sequence_preview(
    db: Session,
    organization_id: uuid.UUID,
    doc_kind: str,
    on_date: date | datetime | str | None = None,
) -> str:
    """Read-only preview; it never creates or increments a sequence."""
    settings = db.execute(
        select(OrganizationSetting).where(OrganizationSetting.organization_id == organization_id)
    ).scalar_one_or_none()
    next_value = get_next_sequence_value(db, organization_id, doc_kind)
    legacy_year = settings.fiscal_year_label if settings else "2026"
    return _format_number(settings, doc_kind, next_value, legacy_year, _as_date(on_date))


def allocate_document_number(
    db: Session,
    organization_id: uuid.UUID,
    doc_kind: str,
    on_date: date | datetime | str | None = None,
) -> str:
    """Allocate within the caller's transaction, serializing on org settings.

    The sequence update and document insert/update must be committed together by
    the caller. A failed transaction therefore does not consume a committed number.
    """
    settings = _settings_for_update(db, organization_id)
    prefix, _suffix, start_num, _padding, pattern = _for_kind(settings, doc_kind)
    fiscal_year = _sequence_bucket(settings, pattern)
    sequence_row = _read_sequence(db, organization_id, doc_kind, fiscal_year)

    # The settings row lock serializes all this organization's allocations, so the
    # history query also safely carries a counter across format changes and mode
    # switches without relying on locking a row that may not exist yet.
    historical = _historical_max(db, organization_id, doc_kind)
    if sequence_row is None:
        next_value = max(start_num, historical + 1)
        sequence_row = DocumentSequence(
            organization_id=organization_id,
            doc_kind=doc_kind,
            prefix=prefix,
            fiscal_year=fiscal_year,
            last_number=next_value,
        )
        db.add(sequence_row)
        db.flush()
    else:
        next_value = max(start_num, int(sequence_row.last_number) + 1, historical + 1)
        sequence_row.last_number = next_value
        sequence_row.prefix = prefix

    legacy_year = settings.fiscal_year_label if settings else "2026"
    while _number_in_use(
        db,
        organization_id,
        doc_kind,
        _format_number(settings, doc_kind, next_value, legacy_year, _as_date(on_date)),
    ):
        next_value += 1
        sequence_row.last_number = next_value
    return _format_number(settings, doc_kind, next_value, legacy_year, _as_date(on_date))
