from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Lock
from types import SimpleNamespace
import uuid

import pytest

from app.models.entities import DocumentSequence, OrganizationSetting
from app.services import numbering_service as numbering


def test_custom_patterns_render_date_sequence_prefix_suffix_and_literals():
    sample_date = date(2026, 12, 14)
    assert numbering.render_number_pattern(
        "{PREFIX}-{YYYY}-{####}",
        prefix="INV",
        suffix="",
        sequence=1,
        padding=4,
        on_date=sample_date,
    ) == "INV-2026-0001"
    assert numbering.render_number_pattern(
        "TFI/{YYYY}/{#####}",
        prefix="unused",
        suffix="",
        sequence=42,
        padding=4,
        on_date=sample_date,
    ) == "TFI/2026/00042"
    assert numbering.render_number_pattern(
        "{PREFIX}-{YY}-{MM}-{DD}-{SEQ}-{SUFFIX}",
        prefix="QUO",
        suffix="-FINAL",
        sequence=7,
        padding=4,
        on_date=sample_date,
    ) == "QUO-26-12-14-0007--FINAL"


@pytest.mark.parametrize(
    "pattern",
    ["INV-{UNKNOWN}-{####}", "INV-{###", "INV-###}", "{#############}", "{}"],
)
def test_invalid_number_patterns_fail_closed(pattern):
    with pytest.raises(ValueError):
        numbering.validate_number_pattern(pattern)


def test_number_pattern_must_contain_a_sequence_token():
    with pytest.raises(ValueError, match="must include"):
        numbering.validate_number_pattern("FIXED-INVOICE")


def test_number_format_rejects_generated_values_over_database_limit():
    with pytest.raises(ValueError, match="64-character"):
        numbering.validate_number_format(
            "{PREFIX}-" + ("X" * 60) + "-{####}",
            prefix="INVOICE",
            suffix="",
            start_number=1,
            padding=4,
        )


def _settings(
    pattern,
    *,
    prefix="INV",
    suffix="",
    start=1,
    padding=4,
    fiscal_year="2026",
    quotation_pattern=None,
):
    return SimpleNamespace(
        invoice_prefix=prefix,
        invoice_suffix=suffix,
        invoice_number_pattern=pattern,
        invoice_start_number=start,
        invoice_padding=padding,
        quotation_prefix="QUO",
        quotation_suffix="",
        quotation_number_pattern=pattern if quotation_pattern is None else quotation_pattern,
        quotation_start_number=start,
        quotation_padding=padding,
        fiscal_year_label=fiscal_year,
    )


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _FakeSession:
    def __init__(self, settings, rows, lock=None):
        self.settings = settings
        self.rows = rows
        self.lock = lock
        self.held = False

    def execute(self, statement):
        entity = statement.column_descriptions[0].get("entity")
        if entity is OrganizationSetting:
            assert statement._for_update_arg is not None
            if self.lock is not None:
                self.lock.acquire()
                self.held = True
            return _Result(self.settings)
        raise AssertionError(f"Unexpected SQL in numbering unit test: {statement}")

    def add(self, row):
        self.rows[(row.organization_id, row.doc_kind, row.fiscal_year)] = row

    def flush(self):
        pass

    def commit(self):
        if self.held:
            self.held = False
            self.lock.release()

    def rollback(self):
        if self.held:
            self.held = False
            self.lock.release()


class _StateSession:
    def __init__(self, rows):
        self.rows = rows

    def add(self, row):
        self.rows[(row.organization_id, row.doc_kind, row.fiscal_year)] = row

    def flush(self):
        pass


def _patch_fake_sequences(monkeypatch, settings_by_org, rows):
    def lock_settings(_db, organization_id):
        return settings_by_org[organization_id]

    def read_sequence(_db, organization_id, doc_kind, bucket):
        return rows.get((organization_id, doc_kind, bucket))

    def historical_max(_db, organization_id, doc_kind):
        return max(
            (
                row.last_number
                for (org_id, kind, _bucket), row in rows.items()
                if org_id == organization_id and kind == doc_kind
            ),
            default=0,
        )

    monkeypatch.setattr(numbering, "_settings_for_update", lock_settings)
    monkeypatch.setattr(numbering, "_read_sequence", read_sequence)
    monkeypatch.setattr(numbering, "_historical_max", historical_max)
    monkeypatch.setattr(numbering, "_number_in_use", lambda *_args: False)


def test_invoice_quotation_and_organizations_have_independent_sequences(monkeypatch):
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    settings_by_org = {
        org_a: _settings("{PREFIX}-{YYYY}-{####}", prefix="ACME", quotation_pattern="{PREFIX}/{YY}/{#####}"),
        org_b: _settings("{PREFIX}/{MM}/{#####}", prefix="NORTH"),
    }
    rows = {}
    _patch_fake_sequences(monkeypatch, settings_by_org, rows)
    db = _StateSession(rows)

    assert numbering.allocate_document_number(db, org_a, "invoice", "2026-12-14") == "ACME-2026-0001"
    assert numbering.allocate_document_number(db, org_a, "quotation", "2026-12-14") == "QUO/26/00001"
    assert numbering.allocate_document_number(db, org_a, "invoice", "2026-12-14") == "ACME-2026-0002"
    assert numbering.allocate_document_number(db, org_b, "invoice", "2026-12-14") == "NORTH/12/00001"


def test_settings_or_pattern_changes_do_not_reset_custom_sequence(monkeypatch):
    org_id = uuid.uuid4()
    settings_by_org = {org_id: _settings("{PREFIX}-{####}", prefix="OLD")}
    rows = {}
    _patch_fake_sequences(monkeypatch, settings_by_org, rows)
    db = _StateSession(rows)
    assert numbering.allocate_document_number(db, org_id, "invoice", "2026-01-02") == "OLD-0001"

    settings_by_org[org_id] = _settings("{PREFIX}/{MM}/{####}", prefix="NEW", start=1, fiscal_year="2027")
    assert numbering.allocate_document_number(db, org_id, "invoice", "2027-02-03") == "NEW/02/0002"


def test_legacy_numbering_remains_unchanged_without_custom_pattern(monkeypatch):
    org_id = uuid.uuid4()
    settings_by_org = {org_id: _settings(None, prefix="INV", fiscal_year="FY26")}
    rows = {}
    _patch_fake_sequences(monkeypatch, settings_by_org, rows)
    assert numbering.allocate_document_number(_StateSession(rows), org_id, "invoice", "2026-12-14") == "INV-FY26-0001"


def test_configured_start_padding_prefix_and_suffix_are_applied(monkeypatch):
    org_id = uuid.uuid4()
    settings_by_org = {
        org_id: _settings("{PREFIX}-{SEQ}-{SUFFIX}", prefix="NORTH", suffix="-B", start=37, padding=5)
    }
    rows = {}
    _patch_fake_sequences(monkeypatch, settings_by_org, rows)
    assert numbering.allocate_document_number(_StateSession(rows), org_id, "invoice", "2026-12-14") == "NORTH-00037--B"


def test_allocation_serializes_concurrent_first_use_on_settings_row(monkeypatch):
    org_id = uuid.uuid4()
    config = _settings("{PREFIX}-{####}")
    rows = {}
    org_lock = Lock()
    sessions = [_FakeSession(config, rows, org_lock) for _ in range(2)]

    def read_sequence(_db, organization_id, doc_kind, bucket):
        return rows.get((organization_id, doc_kind, bucket))

    def historical_max(_db, organization_id, doc_kind):
        return max(
            (
                row.last_number
                for (row_org, kind, _bucket), row in rows.items()
                if row_org == organization_id and kind == doc_kind
            ),
            default=0,
        )

    monkeypatch.setattr(numbering, "_read_sequence", read_sequence)
    monkeypatch.setattr(numbering, "_historical_max", historical_max)
    monkeypatch.setattr(numbering, "_number_in_use", lambda *_args: False)

    def create(session):
        try:
            result = numbering.allocate_document_number(session, org_id, "invoice", "2026-12-14")
            session.commit()
            return result
        except Exception:
            session.rollback()
            raise

    with ThreadPoolExecutor(max_workers=2) as executor:
        numbers = list(executor.map(create, sessions))
    assert sorted(numbers) == ["INV-0001", "INV-0002"]


def test_allocation_skips_a_number_already_used_by_an_existing_document(monkeypatch):
    org_id = uuid.uuid4()
    settings_by_org = {org_id: _settings("{PREFIX}-{####}")}
    rows = {}
    _patch_fake_sequences(monkeypatch, settings_by_org, rows)
    monkeypatch.setattr(numbering, "_number_in_use", lambda _db, _org, _kind, number: number == "INV-0001")

    result = numbering.allocate_document_number(_StateSession(rows), org_id, "invoice", "2026-12-14")
    assert result == "INV-0002"
    assert rows[(org_id, "invoice", "__custom__")].last_number == 2
