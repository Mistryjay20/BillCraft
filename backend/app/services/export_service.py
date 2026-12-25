"""Server-side CSV, Excel (.xlsx via openpyxl), and PDF (via Playwright) report export service."""

import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import html
import io
import logging
from typing import Any
from fastapi import HTTPException
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import OrgContext
from app.models.entities import Customer, Invoice, Quotation
from app.repositories.org_repo import OrgRepository
from app.services import report_service
from app.services.billing_service import compute_invoice_payment_metrics
from app.services.tax_service import q2
from app.pdf.playwright_renderer import PDFRenderError, PDFRenderTimeoutError, render_html_to_pdf

MAX_EXPORT_ROWS = 5000
logger = logging.getLogger(__name__)

VALID_REPORT_TYPES = {"history", "sales", "product_sales", "payments", "invoices", "quotations", "gst", "customers", "sharing"}
VALID_FORMATS = {"csv", "xlsx", "pdf"}


def _safe_csv_cell(val: Any) -> Any:
    if isinstance(val, str):
        stripped = val.lstrip()
        if stripped.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + val
        return val
    return val


def _fmt_num(val: Any) -> float:
    return float(q2(val or 0))


def _build_customers_export_dataset(
    db: Session,
    ctx: OrgContext,
    *,
    search: str = "",
    date_from: str = "",
    date_to: str = "",
) -> tuple[str, list[dict[str, Any]], list[tuple[str, str, bool]], dict[str, Any], str]:
    today_iso = datetime.now(timezone.utc).date().isoformat()
    custs = list(
        db.scalars(
            select(Customer)
            .where(Customer.organization_id == ctx.organization_id, Customer.is_archived.is_(False))
            .order_by(Customer.customer_name.asc())
        ).all()
    )
    invs = list(
        db.scalars(
            select(Invoice).where(Invoice.organization_id == ctx.organization_id)
        ).all()
    )
    quos = list(
        db.scalars(
            select(Quotation).where(Quotation.organization_id == ctx.organization_id)
        ).all()
    )

    agg: dict[str, dict[str, Any]] = {}
    for c in custs:
        agg[str(c.id)] = {
            "customerName": c.business_name or c.customer_name,
            "contactName": c.customer_name,
            "phone": c.phone or "",
            "gstin": c.gstin or "",
            "state": c.state or "",
            "invoiceCount": 0,
            "quotationCount": 0,
            "invoicedTotal": Decimal("0.00"),
            "paidTotal": Decimal("0.00"),
            "outstandingBalance": Decimal("0.00"),
            "overdueBalance": Decimal("0.00"),
        }

    for inv in invs:
        cid = str(inv.customer_id)
        if cid not in agg:
            continue
        if date_from and (inv.issue_date or "") < date_from:
            continue
        if date_to and (inv.issue_date or "") > date_to:
            continue
        if inv.status in ("Draft", "Cancelled"):
            continue
        m = compute_invoice_payment_metrics(inv, today_iso)
        entry = agg[cid]
        entry["invoiceCount"] += 1
        entry["invoicedTotal"] += q2(inv.grand_total)
        entry["paidTotal"] += q2(inv.amount_paid)
        entry["outstandingBalance"] += q2(m["outstandingBalance"])
        if m["isOverdue"]:
            entry["overdueBalance"] += q2(m["outstandingBalance"])

    for q in quos:
        cid = str(q.customer_id)
        if cid not in agg:
            continue
        if date_from and (q.issue_date or "") < date_from:
            continue
        if date_to and (q.issue_date or "") > date_to:
            continue
        agg[cid]["quotationCount"] += 1

    rows = []
    s = search.strip().lower()
    for v in agg.values():
        if s and s not in v["customerName"].lower() and s not in v["phone"].lower() and s not in v["gstin"].lower():
            continue
        rows.append(
            {
                "customerName": v["customerName"],
                "phone": v["phone"],
                "gstin": v["gstin"],
                "state": v["state"],
                "invoiceCount": v["invoiceCount"],
                "quotationCount": v["quotationCount"],
                "invoicedTotal": float(q2(v["invoicedTotal"])),
                "paidTotal": float(q2(v["paidTotal"])),
                "outstandingBalance": float(q2(v["outstandingBalance"])),
                "overdueBalance": float(q2(v["overdueBalance"])),
            }
        )
    rows.sort(key=lambda r: r["invoicedTotal"], reverse=True)

    columns = [
        ("customerName", "Customer", False),
        ("phone", "Phone", False),
        ("gstin", "GSTIN", False),
        ("state", "State", False),
        ("invoiceCount", "Issued Invoices", False),
        ("quotationCount", "Quotations", False),
        ("invoicedTotal", "Total Invoiced (INR)", True),
        ("paidTotal", "Total Paid (INR)", True),
        ("outstandingBalance", "Outstanding (INR)", True),
        ("overdueBalance", "Overdue (INR)", True),
    ]
    summary = {
        "customersCount": len(rows),
        "totalInvoiced": float(q2(sum(Decimal(str(r["invoicedTotal"])) for r in rows))),
        "totalPaid": float(q2(sum(Decimal(str(r["paidTotal"])) for r in rows))),
        "totalOutstanding": float(q2(sum(Decimal(str(r["outstandingBalance"])) for r in rows))),
        "totalOverdue": float(q2(sum(Decimal(str(r["overdueBalance"])) for r in rows))),
    }
    return "Customer Financial Summary", rows, columns, summary, ""


def _prepare_dataset(
    db: Session,
    ctx: OrgContext,
    *,
    report_type: str,
    date_from: str = "",
    date_to: str = "",
    status: str = "All",
    search: str = "",
    doc_type: str = "all",
    doc_kind: str = "all",
    method: str = "all",
    min_amount: float | None = None,
    max_amount: float | None = None,
    sort_by: str = "issueDate",
    sort_dir: str = "desc",
) -> dict[str, Any]:
    rt = (report_type or "").strip().lower()
    if rt not in VALID_REPORT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported reportType '{report_type}'. Must be one of: {', '.join(sorted(VALID_REPORT_TYPES))}.",
        )

    extra_sheets: list[tuple[str, list[dict[str, Any]], list[tuple[str, str, bool]]]] = []
    disclaimer = ""

    if rt == "history":
        data = report_service.get_history(
            db,
            ctx,
            doc_type=doc_type,
            search=search,
            status=status,
            from_date=date_from,
            to_date=date_to,
            min_amount=min_amount,
            max_amount=max_amount,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=1,
            page_size=MAX_EXPORT_ROWS,
        )
        title = "Unified Document History"
        rows = data["items"]
        columns = [
            ("documentNumber", "Document #", False),
            ("docKind", "Type", False),
            ("customerName", "Customer", False),
            ("issueDate", "Issue Date", False),
            ("dueDate", "Due Date", False),
            ("validUntil", "Valid Until", False),
            ("amount", "Amount (INR)", True),
            ("amountPaid", "Paid (INR)", True),
            ("outstandingBalance", "Outstanding (INR)", True),
            ("paymentStatus", "Status", False),
            ("convertedInvoiceNumber", "Converted Invoice", False),
            ("createdBy", "Created By", False),
        ]
        summary = data["summary"]

    elif rt == "invoices":
        data = report_service.get_invoice_report(
            db,
            ctx,
            date_from=date_from,
            date_to=date_to,
            status=status,
        )
        title = "Invoice Status & Receivables Report"
        rows = data["items"]
        if search:
            s = search.strip().lower()
            rows = [r for r in rows if s in r["invoiceNumber"].lower() or s in r["customerName"].lower()]
        columns = [
            ("invoiceNumber", "Invoice #", False),
            ("customerName", "Customer", False),
            ("issueDate", "Issue Date", False),
            ("dueDate", "Due Date", False),
            ("grandTotal", "Grand Total (INR)", True),
            ("amountPaid", "Paid (INR)", True),
            ("outstandingBalance", "Outstanding (INR)", True),
            ("status", "Document Status", False),
            ("paymentStatus", "Payment Status", False),
            ("isOverdue", "Overdue", False),
        ]
        summary = data["summary"]

    elif rt == "quotations":
        data = report_service.get_quotation_report(
            db,
            ctx,
            date_from=date_from,
            date_to=date_to,
            status=status,
        )
        title = "Quotation Pipeline & Conversion Report"
        rows = data["items"]
        if search:
            s = search.strip().lower()
            rows = [r for r in rows if s in r["quotationNumber"].lower() or s in r["customerName"].lower()]
        columns = [
            ("quotationNumber", "Quotation #", False),
            ("customerName", "Customer", False),
            ("issueDate", "Issue Date", False),
            ("validUntil", "Valid Until", False),
            ("grandTotal", "Grand Total (INR)", True),
            ("status", "Status", False),
            ("convertedInvoiceNumber", "Converted Invoice #", False),
        ]
        summary = data["summary"]

    elif rt == "sales":
        data = report_service.get_sales_report(db, ctx, date_from=date_from, date_to=date_to)
        title = "Sales & Collection Report"
        rows = data["monthlySales"]
        columns = [
            ("month", "Month", False),
            ("invoiceCount", "Issued Invoices", False),
            ("taxableTotal", "Taxable Value (INR)", True),
            ("taxTotal", "Tax Total (INR)", True),
            ("invoicedTotal", "Invoiced Grand Total (INR)", True),
            ("collectedTotal", "Payments Collected (INR)", True),
            ("paymentCount", "Payments Count", False),
        ]
        summary = data["summary"]
        extra_sheets = [
            (
                "Sales by Customer",
                data["salesByCustomer"],
                [
                    ("customerName", "Customer", False),
                    ("invoiceCount", "Invoices", False),
                    ("taxableTotal", "Taxable Value (INR)", True),
                    ("taxTotal", "Tax (INR)", True),
                    ("invoicedTotal", "Invoiced Total (INR)", True),
                    ("paidOnInvoices", "Paid (INR)", True),
                    ("outstandingBalance", "Outstanding (INR)", True),
                ],
            ),
            (
                "Sales by Product",
                data["salesByProduct"],
                [
                    ("productName", "Product / Service", False),
                    ("categoryName", "Category", False),
                    ("hsnSac", "HSN/SAC", False),
                    ("quantitySold", "Qty Sold", False),
                    ("taxableValue", "Taxable Value (INR)", True),
                    ("taxTotal", "Tax (INR)", True),
                    ("invoicedTotal", "Invoiced Total (INR)", True),
                ],
            ),
            (
                "Sales by Category",
                data["salesByCategory"],
                [
                    ("categoryName", "Category", False),
                    ("lineItemCount", "Line Items", False),
                    ("quantitySold", "Qty Sold", False),
                    ("taxableValue", "Taxable Value (INR)", True),
                    ("taxTotal", "Tax (INR)", True),
                    ("invoicedTotal", "Invoiced Total (INR)", True),
                ],
            ),
        ]

    elif rt == "product_sales":
        data = report_service.get_sales_report(db, ctx, date_from=date_from, date_to=date_to)
        title = "Product & Service Sales Report"
        rows = data["salesByProduct"]
        columns = [
            ("productName", "Product / Service", False),
            ("categoryName", "Category", False),
            ("hsnSac", "HSN/SAC", False),
            ("quantitySold", "Quantity Sold", False),
            ("taxableValue", "Taxable Value (INR)", True),
            ("taxTotal", "Tax Total (INR)", True),
            ("invoicedTotal", "Invoiced Total (INR)", True),
        ]
        summary = {
            "productCount": len(rows),
            "taxableValue": float(q2(sum((Decimal(str(row.get("taxableValue") or 0)) for row in rows), Decimal("0.00")))),
            "taxTotal": float(q2(sum((Decimal(str(row.get("taxTotal") or 0)) for row in rows), Decimal("0.00")))),
            "invoicedTotal": float(q2(sum((Decimal(str(row.get("invoicedTotal") or 0)) for row in rows), Decimal("0.00")))),
        }

    elif rt == "payments":
        data = report_service.get_payment_report(
            db, ctx, date_from=date_from, date_to=date_to, search=search
        )
        title = "Payment & Collections Report"
        rows = data["items"]
        columns = [
            ("paymentDate", "Payment Date", False),
            ("invoiceNumber", "Invoice #", False),
            ("customerName", "Customer", False),
            ("paymentMethod", "Payment Method", False),
            ("referenceNumber", "Reference #", False),
            ("amount", "Amount Collected (INR)", True),
            ("paymentStatus", "Payment Status", False),
        ]
        summary = data["summary"]

    elif rt == "gst":
        data = report_service.get_gst_report(db, ctx, date_from=date_from, date_to=date_to)
        title = "GST Management Summary Report"
        disclaimer = data["disclaimer"]
        rows = data["rateSummary"]
        columns = [
            ("gstRate", "GST Rate (%)", False),
            ("invoiceCount", "Invoices", False),
            ("taxableValue", "Taxable Value (INR)", True),
            ("cgstAmount", "CGST (INR)", True),
            ("sgstAmount", "SGST (INR)", True),
            ("igstAmount", "IGST (INR)", True),
            ("totalTax", "Total Tax (INR)", True),
        ]
        summary = data["totals"]
        extra_sheets = [
            (
                "HSN-SAC Summary",
                data["hsnSummary"],
                [
                    ("hsnSac", "HSN/SAC", False),
                    ("gstRate", "GST Rate (%)", False),
                    ("taxableValue", "Taxable Value (INR)", True),
                    ("cgstAmount", "CGST (INR)", True),
                    ("sgstAmount", "SGST (INR)", True),
                    ("igstAmount", "IGST (INR)", True),
                    ("totalTax", "Total Tax (INR)", True),
                ],
            ),
            (
                "Monthly GST Summary",
                data["monthlySummary"],
                [
                    ("month", "Month", False),
                    ("invoiceCount", "GST Invoices", False),
                    ("taxableValue", "Taxable Value (INR)", True),
                    ("cgstAmount", "CGST (INR)", True),
                    ("sgstAmount", "SGST (INR)", True),
                    ("igstAmount", "IGST (INR)", True),
                    ("totalTax", "Total Tax (INR)", True),
                    ("grandTotal", "Grand Total (INR)", True),
                ],
            ),
        ]

    elif rt == "customers":
        title, rows, columns, summary, disclaimer = _build_customers_export_dataset(
            db, ctx, search=search, date_from=date_from, date_to=date_to
        )

    else:  # sharing
        data = report_service.get_sharing_history(
            db,
            ctx,
            doc_kind=doc_kind,
            method=method,
            status=status if status != "All" else "all",
            search=search,
            date_from=date_from,
            date_to=date_to,
            page=1,
            page_size=MAX_EXPORT_ROWS,
        )
        title = "Document Sharing History"
        rows = data["items"]
        columns = [
            ("documentNumber", "Document #", False),
            ("docKind", "Doc Type", False),
            ("customerName", "Customer", False),
            ("method", "Channel", False),
            ("sharedAt", "Shared At", False),
            ("sharedByName", "Shared By", False),
            ("recipientPhone", "Recipient Phone", False),
            ("linkStatus", "Status", False),
            ("accessCount", "Access Count", False),
            ("expiresAt", "Expires At", False),
        ]
        summary = data["summary"]

    truncated = len(rows) > MAX_EXPORT_ROWS
    rows = rows[:MAX_EXPORT_ROWS]
    return {
        "reportType": rt,
        "title": title,
        "rows": rows,
        "columns": columns,
        "summary": summary,
        "extraSheets": extra_sheets,
        "disclaimer": disclaimer,
        "truncated": truncated,
        "period": {"from": date_from, "to": date_to},
        "generatedAt": datetime.now(timezone.utc).isoformat(),
    }


def _render_csv(dataset: dict[str, Any]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    columns = dataset["columns"]
    writer.writerow([col[1] for col in columns])
    for row in dataset["rows"]:
        out_row = []
        for key, label, is_currency in columns:
            val = row.get(key, "")
            if is_currency and val != "" and val is not None:
                out_row.append(f"{_fmt_num(val):.2f}")
            elif "(%)" in label and val != "" and val is not None:
                out_row.append(f"{float(val):.2f}")
            else:
                out_row.append(_safe_csv_cell("" if val is None else val))
        writer.writerow(out_row)
    return buf.getvalue().encode("utf-8-sig")


def _write_xlsx_sheet(
    ws,
    title: str,
    rows: list[dict[str, Any]],
    columns: list[tuple[str, str, bool]],
    disclaimer: str = "",
) -> None:
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)
    title_font = Font(bold=True, size=12, color="0F172A")

    ws.cell(row=1, column=1, value=title).font = title_font
    start_row = 3
    if disclaimer:
        ws.cell(row=2, column=1, value=disclaimer).font = Font(italic=True, size=9, color="92400E")
        start_row = 4

    for col_idx, (_, label, _) in enumerate(columns, start=1):
        cell = ws.cell(row=start_row, column=col_idx, value=label)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")

    for r_idx, row_data in enumerate(rows[:MAX_EXPORT_ROWS], start=start_row + 1):
        for c_idx, (key, label, is_currency) in enumerate(columns, start=1):
            val = row_data.get(key)
            cell = ws.cell(row=r_idx, column=c_idx)
            if is_currency and val is not None and val != "":
                cell.value = _fmt_num(val)
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right")
            else:
                if isinstance(val, bool):
                    cell.value = str(val)
                elif isinstance(val, (int, float, Decimal)):
                    cell.value = val
                    if "(%)" in label:
                        cell.number_format = "0.00"
                    elif isinstance(val, float):
                        cell.number_format = "#,##0.00"
                elif isinstance(val, str) and len(val) == 10 and val[4] == "-" and val[7] == "-":
                    try:
                        cell.value = date.fromisoformat(val)
                        cell.number_format = "dd mmm yyyy"
                    except ValueError:
                        cell.value = val
                elif isinstance(val, str) and len(val) == 7 and val[4] == "-":
                    try:
                        cell.value = date.fromisoformat(f"{val}-01")
                        cell.number_format = "mmm yyyy"
                    except ValueError:
                        cell.value = val
                else:
                    cell.value = "" if val is None else val

    for c_idx, (key, label, _) in enumerate(columns, start=1):
        max_len = max([len(label)] + [len(str(r.get(key, "") or "")) for r in rows[:200]])
        ws.column_dimensions[get_column_letter(c_idx)].width = min(42, max(12, max_len + 4))
    ws.freeze_panes = f"A{start_row + 1}"
    if columns:
        last_row = start_row + min(len(rows), MAX_EXPORT_ROWS)
        ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(columns))}{last_row}"


def _render_xlsx(dataset: dict[str, Any], business_name: str) -> bytes:
    wb = Workbook()
    summary_ws = wb.active
    summary_ws.title = "Summary"
    title_font = Font(bold=True, size=15, color="0F172A")
    label_font = Font(bold=True, color="334155")
    summary_ws.cell(row=1, column=1, value=f"{business_name} — {dataset['title']}").font = title_font
    period = dataset.get("period") or {}
    period_label = (
        f"{period.get('from') or 'Start'} to {period.get('to') or 'Today'}"
        if (period.get("from") or period.get("to"))
        else "All Dates"
    )
    summary_ws.cell(row=2, column=1, value="Reporting period").font = label_font
    summary_ws.cell(row=2, column=2, value=period_label)
    summary_ws.cell(row=3, column=1, value="Generated (UTC)").font = label_font
    summary_ws.cell(row=3, column=2, value=dataset.get("generatedAt", datetime.now(timezone.utc).isoformat()))
    summary_ws.cell(row=5, column=1, value="Summary metric").font = label_font
    summary_ws.cell(row=5, column=2, value="Value").font = label_font
    for row_index, (key, value) in enumerate((dataset.get("summary") or {}).items(), start=6):
        pretty_key = "".join((" " + ch if ch.isupper() else ch) for ch in str(key)).strip().title()
        summary_ws.cell(row=row_index, column=1, value=pretty_key)
        metric_cell = summary_ws.cell(row=row_index, column=2, value=value)
        if isinstance(value, (float, Decimal)):
            metric_cell.number_format = "#,##0.00"
    summary_ws.column_dimensions["A"].width = 32
    summary_ws.column_dimensions["B"].width = 26

    ws = wb.create_sheet(title="Report Data")
    _write_xlsx_sheet(
        ws,
        dataset["title"],
        dataset["rows"],
        dataset["columns"],
        disclaimer=dataset["disclaimer"],
    )

    for sheet_title, extra_rows, extra_cols in dataset.get("extraSheets", []):
        ews = wb.create_sheet(title=sheet_title[:31])
        _write_xlsx_sheet(ews, f"{business_name} — {sheet_title}", extra_rows, extra_cols)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _render_pdf_html(dataset: dict[str, Any], business_name: str) -> str:
    esc = html.escape
    period = dataset["period"]
    period_label = (
        f"{period['from'] or 'Start'} to {period['to'] or 'Today'}"
        if (period.get("from") or period.get("to"))
        else "All Dates"
    )
    generated_value = dataset.get("generatedAt")
    generated_at = (
        datetime.fromisoformat(generated_value).strftime("%Y-%m-%d %H:%M UTC")
        if generated_value
        else datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    )
    columns = dataset["columns"]
    rows = dataset["rows"]

    summary_cards_html = ""
    if dataset["summary"]:
        cards = []
        for k, v in list(dataset["summary"].items())[:8]:
            if isinstance(v, (list, dict)):
                continue
            pretty_k = "".join((" " + ch if ch.isupper() else ch) for ch in str(k)).strip().title()
            pretty_v = f"{v:,.2f}" if isinstance(v, float) else str(v)
            cards.append(
                f'<div class="kpi"><div class="kpi-l">{esc(pretty_k)}</div><div class="kpi-v">{esc(pretty_v)}</div></div>'
            )
        summary_cards_html = f'<div class="kpi-grid">{"".join(cards)}</div>'

    disclaimer_html = (
        f'<div class="disclaimer">{esc(dataset["disclaimer"])}</div>'
        if dataset["disclaimer"]
        else ""
    )

    headers_html = "".join(
        f'<th class="{"num" if is_curr else ""}">{esc(label)}</th>'
        for _, label, is_curr in columns
    )
    body_rows_html = []
    for r in rows[:MAX_EXPORT_ROWS]:
        tds = []
        for key, _, is_curr in columns:
            val = r.get(key)
            if is_curr and val is not None and val != "":
                cell_txt = f"{_fmt_num(val):,.2f}"
                cls = "num"
            elif key == "gstRate" and val is not None and val != "":
                cell_txt = f"{float(val):.2f}"
                cls = "num"
            else:
                cell_txt = "-" if val is None or val == "" else str(val)
                cls = ""
            tds.append(f'<td class="{cls}">{esc(cell_txt)}</td>')
        body_rows_html.append(f"<tr>{''.join(tds)}</tr>")

    if not body_rows_html:
        body_rows_html.append(f'<tr><td colspan="{len(columns)}" class="empty">No matching records for the selected filters.</td></tr>')

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A4 landscape; margin: 12mm; }}
  body {{ font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: #0f172a; font-size: 10px; margin: 0; padding: 0; }}
  .hdr {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #0f172a; padding-bottom: 8px; margin-bottom: 10px; }}
  .biz {{ font-size: 11px; font-weight: 700; color: #475569; text-transform: uppercase; letter-spacing: 0.06em; }}
  h1 {{ margin: 2px 0 0; font-size: 16px; font-weight: 800; color: #0f172a; }}
  .meta {{ text-align: right; font-size: 9px; color: #64748b; line-height: 1.4; }}
  .disclaimer {{ background: #fffbeb; border: 1px solid #fcd34d; color: #92400e; padding: 6px 10px; border-radius: 4px; margin-bottom: 10px; font-size: 9px; font-weight: 600; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 12px; }}
  .kpi {{ border: 1px solid #e2e8f0; border-radius: 4px; padding: 6px 8px; background: #f8fafc; }}
  .kpi-l {{ font-size: 8px; text-transform: uppercase; letter-spacing: 0.05em; color: #64748b; font-weight: 600; }}
  .kpi-v {{ font-size: 12px; font-weight: 700; color: #0f172a; margin-top: 2px; font-variant-numeric: tabular-nums; }}
  table {{ width: 100%; border-collapse: collapse; }}
  thead {{ display: table-header-group; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  th {{ background: #0f172a; color: #ffffff; text-align: left; padding: 6px 7px; font-size: 8.5px; text-transform: uppercase; letter-spacing: 0.04em; }}
  td {{ border-bottom: 1px solid #e2e8f0; padding: 5px 7px; font-size: 9.5px; vertical-align: top; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .empty {{ text-align: center; color: #64748b; padding: 18px; }}
  .ftr {{ margin-top: 10px; font-size: 8.5px; color: #64748b; display: flex; justify-content: space-between; }}
</style>
</head>
<body>
  <div class="hdr">
    <div>
      <div class="biz">{esc(business_name)}</div>
      <h1>{esc(dataset["title"])}</h1>
    </div>
    <div class="meta">
      <div>Period: <strong>{esc(period_label)}</strong></div>
      <div>Generated: {esc(generated_at)}</div>
      <div>Rows: {len(rows)}</div>
    </div>
  </div>
  {disclaimer_html}
  {summary_cards_html}
  <table>
    <thead><tr>{headers_html}</tr></thead>
    <tbody>{"".join(body_rows_html)}</tbody>
  </table>
  <div class="ftr">
    <span>BillCraft Management Report</span>
    <span>Values formatted to 2 decimal places (INR)</span>
  </div>
</body>
</html>"""


async def generate_report_export(
    db: Session,
    ctx: OrgContext,
    *,
    report_type: str,
    fmt: str,
    date_from: str = "",
    date_to: str = "",
    status: str = "All",
    search: str = "",
    doc_type: str = "all",
    doc_kind: str = "all",
    method: str = "all",
    min_amount: float | None = None,
    max_amount: float | None = None,
    sort_by: str = "issueDate",
    sort_dir: str = "desc",
) -> tuple[bytes, str, str, bool]:
    clean_fmt = (fmt or "csv").strip().lower()
    if clean_fmt not in VALID_FORMATS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported export format '{fmt}'. Must be csv, xlsx, or pdf.",
        )

    dataset = _prepare_dataset(
        db,
        ctx,
        report_type=report_type,
        date_from=date_from,
        date_to=date_to,
        status=status,
        search=search,
        doc_type=doc_type,
        doc_kind=doc_kind,
        method=method,
        min_amount=min_amount,
        max_amount=max_amount,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )

    biz = OrgRepository(db).get_business_profile(ctx.organization_id)
    business_name = (biz.trade_name or biz.business_name) if biz else "BillCraft Business"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    base_name = f"billcraft_{dataset['reportType']}_{stamp}"

    if clean_fmt == "csv":
        content = _render_csv(dataset)
        return content, "text/csv; charset=utf-8", f"{base_name}.csv", dataset["truncated"]
    if clean_fmt == "xlsx":
        content = _render_xlsx(dataset, business_name)
        return (
            content,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"{base_name}.xlsx",
            dataset["truncated"],
        )

    html_doc = _render_pdf_html(dataset, business_name)
    esc = html.escape
    header_template = (
        '<div style="font:8px Arial,sans-serif;color:#475569;width:100%;padding:0 12mm;display:flex;justify-content:space-between">'
        f'<span>{esc(business_name)} · {esc(dataset["title"])}</span>'
        f'<span>{esc((dataset.get("period") or {}).get("from") or "Start")} – {esc((dataset.get("period") or {}).get("to") or "Today")}</span>'
        '</div>'
    )
    footer_template = (
        '<div style="font:8px Arial,sans-serif;color:#64748b;width:100%;padding:0 12mm;display:flex;justify-content:space-between">'
        '<span>BillCraft business report</span>'
        '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span>'
        '</div>'
    )
    try:
        pdf_bytes = await render_html_to_pdf(
            html_doc,
            width_mm=297.0,
            height_mm=210.0,
            header_template=header_template,
            footer_template=footer_template,
        )
    except PDFRenderTimeoutError as exc:
        logger.warning("Report PDF rendering timed out")
        raise HTTPException(status_code=503, detail="The PDF renderer is busy or timed out. Please try again.") from exc
    except PDFRenderError as exc:
        logger.warning("Report PDF rendering is unavailable (error_type=%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The PDF renderer is temporarily unavailable.") from exc
    return pdf_bytes, "application/pdf", f"{base_name}.pdf", dataset["truncated"]
