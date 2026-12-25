"""Focused report-rendering tests that never open a database connection."""

import csv
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

from openpyxl import load_workbook

from app.services import export_service, report_service


def _sample_dataset():
    return {
        "reportType": "invoices",
        "title": "Invoice Report",
        "rows": [{"invoiceNumber": "INV-1", "issueDate": "2026-12-01", "grandTotal": 1250.5}],
        "columns": [
            ("invoiceNumber", "Invoice #", False),
            ("issueDate", "Issue Date", False),
            ("grandTotal", "Grand Total (INR)", True),
        ],
        "summary": {"invoiceCount": 1, "totalAmount": 1250.5},
        "extraSheets": [],
        "disclaimer": "",
        "truncated": False,
        "period": {"from": "2026-12-01", "to": "2026-12-14"},
        "generatedAt": "2026-12-14T10:00:00+00:00",
    }


def test_csv_remains_tabular_and_escapes_formula_cells():
    dataset = _sample_dataset()
    dataset["rows"][0]["invoiceNumber"] = "=HYPERLINK(\"https://example.test\")"
    result = export_service._render_csv(dataset).decode("utf-8-sig")
    rows = list(csv.reader(result.splitlines()))
    assert rows[0] == ["Invoice #", "Issue Date", "Grand Total (INR)"]
    assert rows[1][0].startswith("'=HYPERLINK")
    assert rows[1][2] == "1250.50"


def test_xlsx_has_summary_metadata_typed_dates_and_numeric_amounts():
    wb = load_workbook(BytesIO(export_service._render_xlsx(_sample_dataset(), "Example Business")))
    assert wb.sheetnames == ["Summary", "Report Data"]
    summary = wb["Summary"]
    data = wb["Report Data"]
    assert summary["A1"].value == "Example Business — Invoice Report"
    assert summary["B2"].value == "2026-12-01 to 2026-12-14"
    assert summary["B6"].value == 1
    assert data["A3"].value == "Invoice #"
    assert data["B4"].value == datetime(2026, 12, 1)
    assert data["C4"].value == 1250.5


def test_pdf_html_has_business_period_generation_summary_and_print_table_headers():
    html = export_service._render_pdf_html(_sample_dataset(), "Example Business")
    assert "Example Business" in html
    assert "2026-12-01 to 2026-12-14" in html
    assert "Generated: 2026-12-14 10:00 UTC" in html
    assert "thead { display: table-header-group; }" in html
    assert "Invoice Report" in html


def test_pdf_export_supplies_business_header_and_page_number_footer(monkeypatch):
    import asyncio

    captured = {}

    class FakeOrgRepository:
        def __init__(self, _db):
            pass

        def get_business_profile(self, _org_id):
            return SimpleNamespace(trade_name="Example Trade", business_name="Example Business")

    async def fake_pdf(html, **kwargs):
        captured.update(html=html, **kwargs)
        return b"%PDF-test"

    monkeypatch.setattr(export_service, "_prepare_dataset", lambda *_args, **_kwargs: _sample_dataset())
    monkeypatch.setattr(export_service, "OrgRepository", FakeOrgRepository)
    monkeypatch.setattr(export_service, "render_html_to_pdf", fake_pdf)
    result = asyncio.run(export_service.generate_report_export(
        object(), SimpleNamespace(organization_id="org-a"), report_type="invoices", fmt="pdf"
    ))
    assert result[0] == b"%PDF-test"
    assert "Example Trade" in captured["header_template"]
    assert "class=\"pageNumber\"" in captured["footer_template"]
    assert "class=\"totalPages\"" in captured["footer_template"]


def test_pdf_export_returns_sanitized_unavailable_error_when_renderer_fails(monkeypatch):
    import asyncio
    import pytest
    from fastapi import HTTPException
    from app.pdf.playwright_renderer import PDFRenderError

    class FakeOrgRepository:
        def __init__(self, _db):
            pass

        def get_business_profile(self, _org_id):
            return SimpleNamespace(trade_name="Example Trade", business_name="Example Business")

    async def failed_renderer(*_args, **_kwargs):
        raise PDFRenderError("simulated renderer process failure")

    monkeypatch.setattr(export_service, "_prepare_dataset", lambda *_args, **_kwargs: _sample_dataset())
    monkeypatch.setattr(export_service, "OrgRepository", FakeOrgRepository)
    monkeypatch.setattr(export_service, "render_html_to_pdf", failed_renderer)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(export_service.generate_report_export(
            object(), SimpleNamespace(organization_id="org-a"), report_type="invoices", fmt="pdf"
        ))
    assert exc.value.status_code == 503
    assert exc.value.detail == "The PDF renderer is temporarily unavailable."
    assert "simulated" not in exc.value.detail


def test_reports_export_route_returns_pdf_content_and_headers(monkeypatch):
    import asyncio
    from app.api.v1 import reports

    async def fake_generate(*_args, **_kwargs):
        return b"%PDF-sample", "application/pdf", "report.pdf", False

    monkeypatch.setattr(reports.export_service, "generate_report_export", fake_generate)
    response = asyncio.run(reports.export_report(
        report_type="invoices", fmt="pdf", from_date="", to_date="", status="All", search="",
        doc_type="all", doc_kind="all", method="all", min_amount=None, max_amount=None,
        sort_by="issueDate", sort_dir="desc", ctx=SimpleNamespace(organization_id="org-a"), db=object(),
    ))
    assert response.status_code == 200
    assert response.body == b"%PDF-sample"
    assert response.media_type == "application/pdf"
    assert response.headers["content-disposition"] == 'attachment; filename="report.pdf"'


def test_payment_report_is_org_scoped_date_filtered_and_uses_posted_totals():
    org_id = "org-a"
    payment = SimpleNamespace(
        id="payment-1", payment_date="2026-12-10", reference_number="UTR-1",
        payment_method="Bank Transfer", amount=Decimal("125.50"), status="Posted",
    )
    db = SimpleNamespace()
    statements = []

    class Result:
        def all(self):
            return [(payment, "INV-1", "Issued", "A. Customer", "Example Customer Co")]

    def execute(statement):
        statements.append(statement)
        return Result()

    db.execute = execute
    ctx = SimpleNamespace(organization_id=org_id)
    result = report_service.get_payment_report(
        db, ctx, date_from="2026-12-01", date_to="2026-12-14", search="UTR-1"
    )
    sql = str(statements[0])
    assert "invoice_payments.organization_id" in sql
    assert "invoice_payments.status" in sql
    assert result["summary"] == {"paymentCount": 1, "totalCollected": 125.5}
    assert result["items"][0]["customerName"] == "Example Customer Co"


def test_product_sales_export_uses_existing_sales_aggregates(monkeypatch):
    expected_rows = [{
        "productName": "Sample Service", "categoryName": "Services", "hsnSac": "998314",
        "quantitySold": 2, "taxableValue": 2000.0, "taxTotal": 360.0, "invoicedTotal": 2360.0,
    }]
    captured = {}

    def sales_report(_db, _ctx, *, date_from, date_to):
        captured.update(date_from=date_from, date_to=date_to)
        return {"salesByProduct": expected_rows}

    monkeypatch.setattr(export_service.report_service, "get_sales_report", sales_report)
    dataset = export_service._prepare_dataset(
        object(), object(), report_type="product_sales", date_from="2026-12-01", date_to="2026-12-14"
    )
    assert captured == {"date_from": "2026-12-01", "date_to": "2026-12-14"}
    assert dataset["rows"] == expected_rows
    assert dataset["summary"]["invoicedTotal"] == 2360.0


def test_payment_export_uses_payment_report_and_selected_period(monkeypatch):
    expected_rows = [{
        "id": "payment-1", "paymentDate": "2026-12-10", "invoiceNumber": "INV-1",
        "customerName": "Sample Customer", "paymentMethod": "Bank Transfer",
        "referenceNumber": "UTR-1", "amount": 125.5, "paymentStatus": "Posted",
    }]
    captured = {}

    def payment_report(_db, _ctx, *, date_from, date_to, search):
        captured.update(date_from=date_from, date_to=date_to, search=search)
        return {"items": expected_rows, "summary": {"paymentCount": 1, "totalCollected": 125.5}}

    monkeypatch.setattr(export_service.report_service, "get_payment_report", payment_report)
    dataset = export_service._prepare_dataset(
        object(), object(), report_type="payments", date_from="2026-12-01", date_to="2026-12-14", search="UTR-1"
    )
    assert captured == {"date_from": "2026-12-01", "date_to": "2026-12-14", "search": "UTR-1"}
    assert dataset["rows"] == expected_rows
    assert dataset["summary"]["totalCollected"] == 125.5


def test_duplicate_mark_is_output_only_and_leaves_original_html_unchanged():
    from app.services.document_service import apply_duplicate_mark

    original = "<html><body><h1>INV-1</h1><p>₹1,250.50</p></body></html>"
    duplicate = apply_duplicate_mark(original)
    assert "DUPLICATE" not in original
    assert "DUPLICATE" in duplicate
    assert "INV-1" in duplicate and "₹1,250.50" in duplicate
    assert duplicate.endswith("</body></html>")


def test_saved_document_duplicate_render_does_not_mutate_or_store(monkeypatch):
    import asyncio

    from app.services import document_service

    doc = SimpleNamespace(
        invoice_number="INV-1", quotation_number=None, template_version_id="version-1",
        snapshot_json={"totals": {"grandTotal": 1250.5}},
    )
    version = SimpleNamespace(
        paper_config_json={"size": "A4", "widthMm": 210, "heightMm": 297},
        form_fields_json=[], document_elements_json=[], bindings_json=[], styling_json={},
    )
    rendered_html = []

    class FakeTemplateRepository:
        def __init__(self, _db, _org_id):
            pass

        def get_version_by_id(self, _version_id):
            return version

    async def fake_pdf(html, **_kwargs):
        rendered_html.append(html)
        return b"%PDF-test"

    monkeypatch.setattr(document_service, "_resolve_document_record", lambda *_args: (doc, "invoice"))
    monkeypatch.setattr(document_service, "TemplateRepository", FakeTemplateRepository)
    monkeypatch.setattr(document_service, "collect_attachment_data_uris", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(document_service, "render_document_html", lambda **_kwargs: "<html><body><p>INV-1</p></body></html>")
    monkeypatch.setattr(document_service, "render_html_to_pdf", fake_pdf)

    original_snapshot = {"totals": {"grandTotal": 1250.5}}
    original = asyncio.run(document_service.render_document_pdf_for_org(object(), "org-a", "doc-1"))
    duplicate = asyncio.run(document_service.render_document_pdf_for_org(object(), "org-a", "doc-1", duplicate=True))

    assert b"DUPLICATE" not in original[4]
    assert b"DUPLICATE" not in duplicate[4]  # The test renderer returns a synthetic PDF marker.
    assert "DUPLICATE" not in rendered_html[0]
    assert "DUPLICATE" in rendered_html[1]
    assert doc.snapshot_json == original_snapshot


def test_duplicate_download_bypasses_storage_and_returns_duplicate_filename(monkeypatch):
    import asyncio

    from app.services import document_service

    doc = SimpleNamespace(invoice_number="INV-1")
    async def render(_db, _org_id, _doc_id, *, kind_hint, duplicate):
        assert kind_hint == "invoice"
        assert duplicate is True
        return doc, "invoice", "INV-1", {}, b"%PDF-duplicate"

    async def fail_store(*_args, **_kwargs):
        raise AssertionError("Duplicate output must not use the persistent generation path")

    monkeypatch.setattr(document_service, "_resolve_document_record", lambda *_args: (doc, "invoice"))
    monkeypatch.setattr(document_service, "render_document_pdf_for_org", render)
    monkeypatch.setattr(document_service, "render_and_store_document_for_org", fail_store)
    content, filename = asyncio.run(document_service.download_document_bytes_for_org(
        object(), "org-a", "doc-1", kind_hint="invoice", duplicate=True
    ))
    assert content == b"%PDF-duplicate"
    assert filename == "INV-1-DUPLICATE.pdf"
