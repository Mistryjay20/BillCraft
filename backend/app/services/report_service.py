"""Phase 9 Unified Document History, Sharing History, Business Reports, Dashboard Analytics, and Global Search service."""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import math
from typing import Any
import uuid
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.deps import OrgContext, parse_uuid
from app.models.entities import (
    Customer,
    DocumentShare,
    Invoice,
    InvoiceItem,
    InvoicePayment,
    InvoiceTaxBreakdown,
    Product,
    Quotation,
    QuotationShareLink,
    Template,
    User,
)
from app.repositories.catalog_repo import CustomerRepository, ProductRepository
from app.repositories.document_repo import InvoiceRepository, QuotationRepository
from app.repositories.org_repo import OrgRepository
from app.repositories.template_repo import TemplateRepository
from app.services.billing_service import compute_invoice_payment_metrics
from app.services.tax_service import q2


GST_REPORT_DISCLAIMER = (
    "Management GST Summary for internal accounting and reconciliation only. "
    "Not a statutory GSTR-1 / GSTR-3B filing or government-certified GST return."
)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _today_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _in_date_range(date_str: str | None, date_from: str, date_to: str) -> bool:
    d = (date_str or "").strip()[:10]
    if date_from and (not d or d < date_from):
        return False
    if date_to and (not d or d > date_to):
        return False
    return True


def _compute_quotation_rate_summary(quotations: list[Quotation], today_iso: str) -> dict[str, Any]:
    counts: dict[str, int] = {
        "Draft": 0,
        "Sent": 0,
        "Accepted": 0,
        "Rejected": 0,
        "Expired": 0,
        "Converted to Invoice": 0,
        "Cancelled": 0,
    }
    total_quoted_val = Decimal("0.00")
    accepted_val = Decimal("0.00")
    converted_val = Decimal("0.00")
    total_pipeline_val = Decimal("0.00")

    for q in quotations:
        is_conv = q.status == "Converted to Invoice" or q.converted_invoice_id is not None
        eff_status = "Converted to Invoice" if is_conv else q.status
        counts[eff_status] = counts.get(eff_status, 0) + 1

        amt = q2(q.grand_total or Decimal("0.00"))
        if eff_status != "Cancelled":
            total_pipeline_val += amt
        if eff_status not in ("Draft", "Cancelled"):
            total_quoted_val += amt
        if eff_status in ("Accepted", "Converted to Invoice"):
            accepted_val += amt
        if is_conv:
            converted_val += amt

    accepted_total = counts["Accepted"] + counts["Converted to Invoice"]
    converted_count = counts["Converted to Invoice"]
    issued_denom = counts["Sent"] + accepted_total + counts["Rejected"] + counts["Expired"]
    acceptance_rate = round((accepted_total / issued_denom) * 100, 2) if issued_denom > 0 else 0.0
    conversion_rate = round((converted_count / issued_denom) * 100, 2) if issued_denom > 0 else 0.0
    accepted_to_converted_rate = round((converted_count / accepted_total) * 100, 2) if accepted_total > 0 else 0.0

    overdue_sent = sum(
        1
        for q in quotations
        if q.status == "Sent"
        and q.converted_invoice_id is None
        and q.valid_until
        and str(q.valid_until).strip()[:10] < today_iso
    )

    return {
        "totalQuotations": len(quotations),
        "draftCount": counts["Draft"],
        "sentCount": counts["Sent"],
        "acceptedCount": counts["Accepted"],
        "rejectedCount": counts["Rejected"],
        "expiredCount": counts["Expired"],
        "convertedCount": converted_count,
        "cancelledCount": counts["Cancelled"],
        "overdueSentCount": overdue_sent,
        "totalPipelineValue": float(q2(total_pipeline_val)),
        "totalQuotedValue": float(q2(total_quoted_val)),
        "acceptedValue": float(q2(accepted_val)),
        "convertedValue": float(q2(converted_val)),
        "acceptanceRate": acceptance_rate,
        "conversionRate": conversion_rate,
        "acceptedToConvertedRate": accepted_to_converted_rate,
        "statusBreakdown": [{"status": k, "count": v} for k, v in counts.items()],
    }


def get_history(
    db: Session,
    ctx: OrgContext,
    *,
    doc_type: str = "all",
    search: str = "",
    status: str = "All",
    from_date: str = "",
    to_date: str = "",
    min_amount: float | None = None,
    max_amount: float | None = None,
    customer_id: str = "",
    sort_by: str = "issueDate",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    today_iso = _today_iso()
    cust_uuid = parse_uuid(customer_id, "customerId") if customer_id else None
    normalized_type = (doc_type or "all").strip().lower()

    inv_num_map: dict[uuid.UUID, str] = {}
    inv_rows = db.execute(
        select(Invoice, Customer, User.full_name)
        .join(Customer, Customer.id == Invoice.customer_id)
        .outerjoin(User, User.id == Invoice.created_by)
        .where(Invoice.organization_id == ctx.organization_id)
    ).all()
    for inv, _, _ in inv_rows:
        inv_num_map[inv.id] = inv.invoice_number

    combined: list[dict[str, Any]] = []

    if normalized_type in ("all", "invoices", "invoice"):
        for inv, cust, creator_name in inv_rows:
            if cust_uuid and inv.customer_id != cust_uuid:
                continue
            metrics = compute_invoice_payment_metrics(inv, today_iso)
            combined.append(
                {
                    "id": str(inv.id),
                    "docKind": "invoice",
                    "documentNumber": inv.invoice_number,
                    "customerId": str(inv.customer_id),
                    "customerName": cust.business_name or cust.customer_name,
                    "issueDate": inv.issue_date,
                    "dueDate": inv.due_date,
                    "validUntil": None,
                    "amount": float(q2(inv.grand_total)),
                    "amountPaid": float(q2(inv.amount_paid)),
                    "outstandingBalance": metrics["outstandingBalance"],
                    "balanceDue": metrics["balanceDue"],
                    "status": inv.status,
                    "paymentStatus": metrics["paymentStatus"],
                    "isOverdue": metrics["isOverdue"],
                    "isGst": bool(inv.is_gst),
                    "convertedInvoiceId": None,
                    "convertedInvoiceNumber": None,
                    "sourceQuotationId": str(inv.source_quotation_id) if inv.source_quotation_id else None,
                    "createdBy": creator_name or "System",
                    "createdAt": inv.created_at.isoformat(),
                }
            )

    if normalized_type in ("all", "quotations", "quotation", "converted"):
        quo_rows = db.execute(
            select(Quotation, Customer, User.full_name)
            .join(Customer, Customer.id == Quotation.customer_id)
            .outerjoin(User, User.id == Quotation.created_by)
            .where(Quotation.organization_id == ctx.organization_id)
        ).all()
        for q, cust, creator_name in quo_rows:
            if cust_uuid and q.customer_id != cust_uuid:
                continue
            is_converted = bool(q.converted_invoice_id or q.status == "Converted to Invoice")
            if normalized_type == "converted" and not is_converted:
                continue
            is_q_overdue = bool(
                q.status == "Sent"
                and q.converted_invoice_id is None
                and q.valid_until
                and str(q.valid_until).strip()[:10] < today_iso
            )
            combined.append(
                {
                    "id": str(q.id),
                    "docKind": "quotation",
                    "documentNumber": q.quotation_number,
                    "customerId": str(q.customer_id),
                    "customerName": cust.business_name or cust.customer_name,
                    "issueDate": q.issue_date,
                    "dueDate": None,
                    "validUntil": q.valid_until,
                    "amount": float(q2(q.grand_total)),
                    "amountPaid": 0.0,
                    "outstandingBalance": 0.0,
                    "balanceDue": 0.0,
                    "status": "Converted to Invoice" if is_converted else q.status,
                    "paymentStatus": "Converted to Invoice" if is_converted else q.status,
                    "isOverdue": is_q_overdue,
                    "isGst": bool(q.is_gst),
                    "convertedInvoiceId": str(q.converted_invoice_id) if q.converted_invoice_id else None,
                    "convertedInvoiceNumber": inv_num_map.get(q.converted_invoice_id) if q.converted_invoice_id else None,
                    "sourceQuotationId": None,
                    "createdBy": creator_name or "System",
                    "createdAt": q.created_at.isoformat(),
                }
            )

    if status and status != "All":
        if status == "Overdue":
            combined = [d for d in combined if d["isOverdue"] is True]
        elif status == "Unpaid":
            combined = [d for d in combined if d["docKind"] == "invoice" and d["paymentStatus"] == "Unpaid"]
        elif status == "Outstanding":
            combined = [d for d in combined if d["docKind"] == "invoice" and d["outstandingBalance"] > 0]
        elif status in ("Converted", "Converted to Invoice"):
            combined = [
                d for d in combined if d["docKind"] == "quotation" and (d["status"] == "Converted to Invoice" or d["convertedInvoiceId"])
            ]
        else:
            combined = [d for d in combined if d["status"] == status]

    if from_date:
        combined = [d for d in combined if (d.get("issueDate") or "") >= from_date]
    if to_date:
        combined = [d for d in combined if (d.get("issueDate") or "") <= to_date]
    if min_amount is not None:
        combined = [d for d in combined if d["amount"] >= float(min_amount)]
    if max_amount is not None:
        combined = [d for d in combined if d["amount"] <= float(max_amount)]

    if search:
        s = search.strip().lower()
        combined = [
            d
            for d in combined
            if s in d["documentNumber"].lower()
            or s in (d.get("customerName") or "").lower()
        ]

    reverse = (sort_dir or "desc").lower() != "asc"
    if sort_by == "amount":
        combined.sort(key=lambda d: (d["amount"], d.get("issueDate") or "", d["createdAt"]), reverse=reverse)
    elif sort_by == "documentNumber":
        combined.sort(key=lambda d: (d["documentNumber"].lower(), d["createdAt"]), reverse=reverse)
    elif sort_by == "createdAt":
        combined.sort(key=lambda d: d["createdAt"], reverse=reverse)
    else:
        combined.sort(key=lambda d: (d.get("issueDate") or "", d["createdAt"]), reverse=reverse)

    total = len(combined)
    safe_page = max(1, int(page or 1))
    safe_size = max(1, min(500, int(page_size or 50)))
    total_pages = max(1, math.ceil(total / safe_size)) if total > 0 else 1
    offset = (safe_page - 1) * safe_size
    page_items = combined[offset : offset + safe_size]

    inv_count = sum(1 for d in combined if d["docKind"] == "invoice")
    quo_count = sum(1 for d in combined if d["docKind"] == "quotation")
    conv_count = sum(1 for d in combined if d["docKind"] == "quotation" and (d["status"] == "Converted to Invoice" or d["convertedInvoiceId"]))
    overdue_count = sum(1 for d in combined if d["docKind"] == "invoice" and d["isOverdue"])
    total_amt = sum((Decimal(str(d["amount"])) for d in combined if d["status"] != "Cancelled"), Decimal("0.00"))
    total_out = sum((Decimal(str(d["outstandingBalance"])) for d in combined), Decimal("0.00"))

    return {
        "items": page_items,
        "pagination": {
            "page": safe_page,
            "pageSize": safe_size,
            "total": total,
            "totalPages": total_pages,
        },
        "summary": {
            "totalCount": total,
            "invoiceCount": inv_count,
            "quotationCount": quo_count,
            "convertedCount": conv_count,
            "overdueCount": overdue_count,
            "totalAmount": float(q2(total_amt)),
            "totalOutstanding": float(q2(total_out)),
        },
    }


def get_sharing_history(
    db: Session,
    ctx: OrgContext,
    *,
    doc_kind: str = "all",
    method: str = "all",
    status: str = "all",
    search: str = "",
    date_from: str = "",
    date_to: str = "",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    now = datetime.now(timezone.utc)
    inv_map: dict[uuid.UUID, tuple[Invoice, str]] = {}
    for inv, cust in db.execute(
        select(Invoice, Customer)
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(Invoice.organization_id == ctx.organization_id)
    ).all():
        inv_map[inv.id] = (inv, cust.business_name or cust.customer_name)

    quo_map: dict[uuid.UUID, tuple[Quotation, str]] = {}
    for q, cust in db.execute(
        select(Quotation, Customer)
        .join(Customer, Customer.id == Quotation.customer_id)
        .where(Quotation.organization_id == ctx.organization_id)
    ).all():
        quo_map[q.id] = (q, cust.business_name or cust.customer_name)

    items: list[dict[str, Any]] = []

    if method in ("all", "public_link", "Public Link"):
        creator = aliased(User)
        revoker = aliased(User)
        link_rows = db.execute(
            select(QuotationShareLink, creator.full_name, revoker.full_name)
            .outerjoin(creator, creator.id == QuotationShareLink.created_by)
            .outerjoin(revoker, revoker.id == QuotationShareLink.revoked_by)
            .where(QuotationShareLink.organization_id == ctx.organization_id)
        ).all()
        for link, creator_name, revoker_name in link_rows:
            q_entry = quo_map.get(link.quotation_id)
            doc_num = q_entry[0].quotation_number if q_entry else "Unknown"
            cust_name = q_entry[1] if q_entry else "Unknown Customer"
            exp_utc = _as_utc(link.expires_at)
            if link.revoked_at is not None:
                link_status = "Revoked"
            elif exp_utc is not None and exp_utc < now:
                link_status = "Expired"
            else:
                link_status = "Active"

            items.append(
                {
                    "id": str(link.id),
                    "source": "share_link",
                    "docKind": "quotation",
                    "documentId": str(link.quotation_id),
                    "documentNumber": doc_num,
                    "customerName": cust_name,
                    "method": "Public Link",
                    "sharedAt": link.created_at.isoformat(),
                    "sharedDate": link.created_at.date().isoformat(),
                    "sharedByName": creator_name or "System",
                    "recipientPhone": "",
                    "tokenPreview": link.token_preview,
                    "linkStatus": link_status,
                    "expiresAt": exp_utc.isoformat() if exp_utc else None,
                    "revokedAt": link.revoked_at.isoformat() if link.revoked_at else None,
                    "revokedByName": revoker_name,
                    "accessCount": int(link.access_count or 0),
                    "lastAccessedAt": link.last_accessed_at.isoformat() if link.last_accessed_at else None,
                    "allowPdfDownload": bool(link.allow_pdf_download),
                    "messagePreview": "",
                }
            )

    if method in ("all", "whatsapp", "WhatsApp"):
        sharer = aliased(User)
        share_rows = db.execute(
            select(DocumentShare, sharer.full_name)
            .outerjoin(sharer, sharer.id == DocumentShare.shared_by)
            .where(DocumentShare.organization_id == ctx.organization_id)
        ).all()
        for s_row, sharer_name in share_rows:
            kind = (s_row.document_kind or "invoice").lower()
            if kind == "quotation":
                entry = quo_map.get(s_row.document_id)
                doc_num = entry[0].quotation_number if entry else "Unknown"
                cust_name = entry[1] if entry else "Unknown Customer"
            else:
                entry = inv_map.get(s_row.document_id)
                doc_num = entry[0].invoice_number if entry else "Unknown"
                cust_name = entry[1] if entry else "Unknown Customer"

            items.append(
                {
                    "id": str(s_row.id),
                    "source": "document_share",
                    "docKind": kind,
                    "documentId": str(s_row.document_id),
                    "documentNumber": doc_num,
                    "customerName": cust_name,
                    "method": s_row.channel or "WhatsApp",
                    "sharedAt": s_row.created_at.isoformat(),
                    "sharedDate": s_row.created_at.date().isoformat(),
                    "sharedByName": sharer_name or "System",
                    "recipientPhone": s_row.recipient_phone or "",
                    "tokenPreview": "",
                    "linkStatus": "Logged",
                    "expiresAt": None,
                    "revokedAt": None,
                    "revokedByName": None,
                    "accessCount": 0,
                    "lastAccessedAt": None,
                    "allowPdfDownload": True,
                    "messagePreview": (s_row.message_preview or "")[:180],
                }
            )

    if doc_kind and doc_kind != "all":
        items = [x for x in items if x["docKind"] == doc_kind.lower()]
    if status and status != "all":
        items = [x for x in items if x["linkStatus"].lower() == status.lower()]
    if date_from:
        items = [x for x in items if x["sharedDate"] >= date_from]
    if date_to:
        items = [x for x in items if x["sharedDate"] <= date_to]
    if search:
        s = search.strip().lower()
        items = [
            x
            for x in items
            if s in x["documentNumber"].lower()
            or s in (x["customerName"] or "").lower()
            or s in (x["recipientPhone"] or "").lower()
            or s in (x["tokenPreview"] or "").lower()
        ]

    items.sort(key=lambda x: x["sharedAt"], reverse=True)

    total = len(items)
    safe_page = max(1, int(page or 1))
    safe_size = max(1, min(500, int(page_size or 50)))
    total_pages = max(1, math.ceil(total / safe_size)) if total > 0 else 1
    offset = (safe_page - 1) * safe_size

    return {
        "items": items[offset : offset + safe_size],
        "pagination": {
            "page": safe_page,
            "pageSize": safe_size,
            "total": total,
            "totalPages": total_pages,
        },
        "summary": {
            "totalShares": total,
            "publicLinkCount": sum(1 for x in items if x["source"] == "share_link"),
            "whatsappCount": sum(1 for x in items if x["source"] == "document_share"),
            "activeLinkCount": sum(1 for x in items if x["linkStatus"] == "Active"),
            "revokedLinkCount": sum(1 for x in items if x["linkStatus"] == "Revoked"),
            "expiredLinkCount": sum(1 for x in items if x["linkStatus"] == "Expired"),
            "totalAccessCount": sum(x["accessCount"] for x in items),
        },
    }


def get_sales_report(
    db: Session,
    ctx: OrgContext,
    *,
    date_from: str = "",
    date_to: str = "",
) -> dict:
    inv_rows = db.execute(
        select(Invoice, Customer)
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(
            Invoice.organization_id == ctx.organization_id,
            Invoice.status.notin_(["Draft", "Cancelled"]),
        )
    ).all()

    filtered_invoices = [
        (inv, cust)
        for inv, cust in inv_rows
        if _in_date_range(inv.issue_date, date_from, date_to)
    ]

    pay_rows = db.execute(
        select(InvoicePayment, Invoice.status)
        .join(Invoice, Invoice.id == InvoicePayment.invoice_id)
        .where(
            InvoicePayment.organization_id == ctx.organization_id,
            Invoice.organization_id == ctx.organization_id,
            InvoicePayment.status == "Posted",
            Invoice.status != "Cancelled",
        )
    ).all()
    filtered_payments = [
        p
        for p, _ in pay_rows
        if _in_date_range(p.payment_date, date_from, date_to)
    ]

    invoiced_subtotal = Decimal("0.00")
    invoiced_discount = Decimal("0.00")
    invoiced_taxable = Decimal("0.00")
    invoiced_tax = Decimal("0.00")
    invoiced_grand = Decimal("0.00")
    outstanding_on_period_invoices = Decimal("0.00")

    daily_map: dict[str, dict[str, Any]] = {}
    monthly_map: dict[str, dict[str, Any]] = {}
    yearly_map: dict[str, dict[str, Any]] = {}
    cust_map: dict[str, dict[str, Any]] = {}

    def _ensure_bucket(bucket_map: dict[str, dict[str, Any]], key: str, label_field: str) -> dict[str, Any]:
        if key not in bucket_map:
            bucket_map[key] = {
                label_field: key,
                "invoiceCount": 0,
                "invoicedTotal": Decimal("0.00"),
                "taxableTotal": Decimal("0.00"),
                "taxTotal": Decimal("0.00"),
                "collectedTotal": Decimal("0.00"),
                "paymentCount": 0,
            }
        return bucket_map[key]

    for inv, cust in filtered_invoices:
        sub = q2(inv.subtotal)
        disc = q2(inv.discount_total)
        taxable = q2(inv.taxable_total)
        tax = q2(inv.tax_total)
        gt = q2(inv.grand_total)
        ap = q2(inv.amount_paid)
        out = max(Decimal("0.00"), q2(gt - ap))

        invoiced_subtotal += sub
        invoiced_discount += disc
        invoiced_taxable += taxable
        invoiced_tax += tax
        invoiced_grand += gt
        outstanding_on_period_invoices += out

        d_key = (inv.issue_date or "")[:10] or "Unknown"
        m_key = d_key[:7] if len(d_key) >= 7 else "Unknown"
        y_key = d_key[:4] if len(d_key) >= 4 else "Unknown"

        for b_map, k, lbl in ((daily_map, d_key, "date"), (monthly_map, m_key, "month"), (yearly_map, y_key, "year")):
            b = _ensure_bucket(b_map, k, lbl)
            b["invoiceCount"] += 1
            b["invoicedTotal"] += gt
            b["taxableTotal"] += taxable
            b["taxTotal"] += tax

        cid = str(cust.id)
        if cid not in cust_map:
            cust_map[cid] = {
                "customerId": cid,
                "customerName": cust.business_name or cust.customer_name,
                "invoiceCount": 0,
                "taxableTotal": Decimal("0.00"),
                "taxTotal": Decimal("0.00"),
                "invoicedTotal": Decimal("0.00"),
                "paidOnInvoices": Decimal("0.00"),
                "outstandingBalance": Decimal("0.00"),
            }
        cm = cust_map[cid]
        cm["invoiceCount"] += 1
        cm["taxableTotal"] += taxable
        cm["taxTotal"] += tax
        cm["invoicedTotal"] += gt
        cm["paidOnInvoices"] += ap
        cm["outstandingBalance"] += out

    collected_amount = Decimal("0.00")
    for p in filtered_payments:
        amt = q2(p.amount)
        collected_amount += amt
        d_key = (p.payment_date or "")[:10] or "Unknown"
        m_key = d_key[:7] if len(d_key) >= 7 else "Unknown"
        y_key = d_key[:4] if len(d_key) >= 4 else "Unknown"
        for b_map, k, lbl in ((daily_map, d_key, "date"), (monthly_map, m_key, "month"), (yearly_map, y_key, "year")):
            b = _ensure_bucket(b_map, k, lbl)
            b["collectedTotal"] += amt
            b["paymentCount"] += 1

    def _finalize_buckets(bucket_map: dict[str, dict[str, Any]], key_field: str) -> list[dict[str, Any]]:
        out = []
        for entry in sorted(bucket_map.values(), key=lambda x: x[key_field]):
            out.append(
                {
                    key_field: entry[key_field],
                    "invoiceCount": entry["invoiceCount"],
                    "invoicedTotal": float(q2(entry["invoicedTotal"])),
                    "taxableTotal": float(q2(entry["taxableTotal"])),
                    "taxTotal": float(q2(entry["taxTotal"])),
                    "collectedTotal": float(q2(entry["collectedTotal"])),
                    "paymentCount": entry["paymentCount"],
                }
            )
        return out

    inv_ids = [inv.id for inv, _ in filtered_invoices]
    sales_by_product: list[dict[str, Any]] = []
    sales_by_category: list[dict[str, Any]] = []
    sales_by_gst_rate: list[dict[str, Any]] = []

    if inv_ids:
        item_rows = db.execute(
            select(
                InvoiceItem,
                Product.category_name,
                Product.item_type,
            )
            .outerjoin(Product, Product.id == InvoiceItem.product_id)
            .where(InvoiceItem.invoice_id.in_(inv_ids))
        ).all()

        prod_agg: dict[tuple[str, str], dict[str, Any]] = {}
        cat_agg: dict[str, dict[str, Any]] = {}
        rate_agg: dict[Decimal, dict[str, Any]] = {}

        for item, prod_cat, prod_type in item_rows:
            cat_name = (prod_cat or "").strip() or "Uncategorized"
            item_type = prod_type or "product"
            qty = Decimal(str(item.quantity or 0))
            taxable = q2(item.taxable_value)
            cgst = q2(item.cgst_amount)
            sgst = q2(item.sgst_amount)
            igst = q2(item.igst_amount)
            tot_tax = q2(item.total_tax)
            line_tot = q2(item.line_total)
            rate_val = q2(item.gst_rate)

            p_key = (str(item.product_id or ""), item.name)
            if p_key not in prod_agg:
                prod_agg[p_key] = {
                    "productId": str(item.product_id) if item.product_id else None,
                    "productName": item.name,
                    "itemType": item_type,
                    "categoryName": cat_name,
                    "hsnSac": item.hsn_sac or "",
                    "quantitySold": Decimal("0"),
                    "taxableValue": Decimal("0.00"),
                    "taxTotal": Decimal("0.00"),
                    "invoicedTotal": Decimal("0.00"),
                }
            pa = prod_agg[p_key]
            pa["quantitySold"] += qty
            pa["taxableValue"] += taxable
            pa["taxTotal"] += tot_tax
            pa["invoicedTotal"] += line_tot

            if cat_name not in cat_agg:
                cat_agg[cat_name] = {
                    "categoryName": cat_name,
                    "lineItemCount": 0,
                    "quantitySold": Decimal("0"),
                    "taxableValue": Decimal("0.00"),
                    "taxTotal": Decimal("0.00"),
                    "invoicedTotal": Decimal("0.00"),
                }
            ca = cat_agg[cat_name]
            ca["lineItemCount"] += 1
            ca["quantitySold"] += qty
            ca["taxableValue"] += taxable
            ca["taxTotal"] += tot_tax
            ca["invoicedTotal"] += line_tot

            if rate_val not in rate_agg:
                rate_agg[rate_val] = {
                    "gstRate": float(rate_val),
                    "taxableValue": Decimal("0.00"),
                    "cgstAmount": Decimal("0.00"),
                    "sgstAmount": Decimal("0.00"),
                    "igstAmount": Decimal("0.00"),
                    "totalTax": Decimal("0.00"),
                    "invoicedTotal": Decimal("0.00"),
                }
            ra = rate_agg[rate_val]
            ra["taxableValue"] += taxable
            ra["cgstAmount"] += cgst
            ra["sgstAmount"] += sgst
            ra["igstAmount"] += igst
            ra["totalTax"] += tot_tax
            ra["invoicedTotal"] += line_tot

        sales_by_product = [
            {
                "productId": v["productId"],
                "productName": v["productName"],
                "itemType": v["itemType"],
                "categoryName": v["categoryName"],
                "hsnSac": v["hsnSac"],
                "quantitySold": round(float(v["quantitySold"]), 3),
                "taxableValue": float(q2(v["taxableValue"])),
                "taxTotal": float(q2(v["taxTotal"])),
                "invoicedTotal": float(q2(v["invoicedTotal"])),
            }
            for v in sorted(prod_agg.values(), key=lambda x: x["invoicedTotal"], reverse=True)
        ]

        sales_by_category = [
            {
                "categoryName": v["categoryName"],
                "lineItemCount": v["lineItemCount"],
                "quantitySold": round(float(v["quantitySold"]), 3),
                "taxableValue": float(q2(v["taxableValue"])),
                "taxTotal": float(q2(v["taxTotal"])),
                "invoicedTotal": float(q2(v["invoicedTotal"])),
            }
            for v in sorted(cat_agg.values(), key=lambda x: x["invoicedTotal"], reverse=True)
        ]

        sales_by_gst_rate = [
            {
                "gstRate": v["gstRate"],
                "taxableValue": float(q2(v["taxableValue"])),
                "cgstAmount": float(q2(v["cgstAmount"])),
                "sgstAmount": float(q2(v["sgstAmount"])),
                "igstAmount": float(q2(v["igstAmount"])),
                "totalTax": float(q2(v["totalTax"])),
                "invoicedTotal": float(q2(v["invoicedTotal"])),
            }
            for v in sorted(rate_agg.values(), key=lambda x: x["gstRate"])
        ]

    sales_by_customer = [
        {
            "customerId": v["customerId"],
            "customerName": v["customerName"],
            "invoiceCount": v["invoiceCount"],
            "taxableTotal": float(q2(v["taxableTotal"])),
            "taxTotal": float(q2(v["taxTotal"])),
            "invoicedTotal": float(q2(v["invoicedTotal"])),
            "paidOnInvoices": float(q2(v["paidOnInvoices"])),
            "outstandingBalance": float(q2(v["outstandingBalance"])),
        }
        for v in sorted(cust_map.values(), key=lambda x: x["invoicedTotal"], reverse=True)
    ]

    return {
        "period": {"from": date_from, "to": date_to},
        "definitions": {
            "invoicedValue": "Sum of grand totals for issued, partially paid, and paid invoices (excludes Draft and Cancelled invoices) within the issueDate range.",
            "collectedValue": "Sum of Posted payments in the invoice_payments ledger within the paymentDate range (excludes Reversed payments and Cancelled invoices).",
        },
        "summary": {
            "invoiceCount": len(filtered_invoices),
            "invoicedSubtotal": float(q2(invoiced_subtotal)),
            "invoicedDiscount": float(q2(invoiced_discount)),
            "invoicedTaxable": float(q2(invoiced_taxable)),
            "invoicedTax": float(q2(invoiced_tax)),
            "invoicedGrandTotal": float(q2(invoiced_grand)),
            "collectedAmount": float(q2(collected_amount)),
            "paymentCount": len(filtered_payments),
            "outstandingOnPeriodInvoices": float(q2(outstanding_on_period_invoices)),
        },
        "dailySales": _finalize_buckets(daily_map, "date"),
        "monthlySales": _finalize_buckets(monthly_map, "month"),
        "yearlySales": _finalize_buckets(yearly_map, "year"),
        "salesByCustomer": sales_by_customer,
        "salesByProduct": sales_by_product,
        "salesByCategory": sales_by_category,
        "salesByGstRate": sales_by_gst_rate,
    }


def get_payment_report(
    db: Session,
    ctx: OrgContext,
    *,
    date_from: str = "",
    date_to: str = "",
    search: str = "",
) -> dict:
    """Return posted, organization-scoped payments for accounting export and review."""
    rows = db.execute(
        select(
            InvoicePayment,
            Invoice.invoice_number,
            Invoice.status,
            Customer.customer_name,
            Customer.business_name,
        )
        .join(Invoice, Invoice.id == InvoicePayment.invoice_id)
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(
            InvoicePayment.organization_id == ctx.organization_id,
            Invoice.organization_id == ctx.organization_id,
            Customer.organization_id == ctx.organization_id,
            InvoicePayment.status == "Posted",
            Invoice.status != "Cancelled",
        )
    ).all()
    needle = search.strip().lower()
    items = []
    total_collected = Decimal("0.00")
    for payment, invoice_number, invoice_status, customer_name, business_name in rows:
        if not _in_date_range(payment.payment_date, date_from, date_to):
            continue
        customer = business_name or customer_name
        haystack = " ".join((invoice_number or "", customer or "", payment.reference_number or "", payment.payment_method or "")).lower()
        if needle and needle not in haystack:
            continue
        total_collected += q2(payment.amount)
        items.append({
            "id": str(payment.id),
            "paymentDate": payment.payment_date,
            "invoiceNumber": invoice_number,
            "customerName": customer,
            "paymentMethod": payment.payment_method,
            "referenceNumber": payment.reference_number or "",
            "amount": float(q2(payment.amount)),
            "paymentStatus": payment.status,
            "invoiceStatus": invoice_status,
        })
    items.sort(key=lambda item: (item["paymentDate"] or "", item["invoiceNumber"]), reverse=True)
    return {
        "period": {"from": date_from, "to": date_to},
        "summary": {
            "paymentCount": len(items),
            "totalCollected": float(q2(total_collected)),
        },
        "items": items,
    }


def get_invoice_report(
    db: Session,
    ctx: OrgContext,
    *,
    date_from: str = "",
    date_to: str = "",
    status: str = "All",
) -> dict:
    today_iso = _today_iso()
    rows = db.execute(
        select(Invoice, Customer)
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(Invoice.organization_id == ctx.organization_id)
        .order_by(Invoice.issue_date.desc(), Invoice.created_at.desc())
    ).all()

    in_range = [(inv, cust) for inv, cust in rows if _in_date_range(inv.issue_date, date_from, date_to)]

    summary_buckets: dict[str, dict[str, Any]] = {
        "Draft": {"count": 0, "invoicedTotal": Decimal("0.00"), "paidTotal": Decimal("0.00"), "outstandingTotal": Decimal("0.00")},
        "Unpaid": {"count": 0, "invoicedTotal": Decimal("0.00"), "paidTotal": Decimal("0.00"), "outstandingTotal": Decimal("0.00")},
        "Partially Paid": {"count": 0, "invoicedTotal": Decimal("0.00"), "paidTotal": Decimal("0.00"), "outstandingTotal": Decimal("0.00")},
        "Paid": {"count": 0, "invoicedTotal": Decimal("0.00"), "paidTotal": Decimal("0.00"), "outstandingTotal": Decimal("0.00")},
        "Overdue": {"count": 0, "invoicedTotal": Decimal("0.00"), "paidTotal": Decimal("0.00"), "outstandingTotal": Decimal("0.00")},
        "Cancelled": {"count": 0, "invoicedTotal": Decimal("0.00"), "paidTotal": Decimal("0.00"), "outstandingTotal": Decimal("0.00")},
    }

    total_invoiced = Decimal("0.00")
    total_collected = Decimal("0.00")
    outstanding_count = 0
    outstanding_amount = Decimal("0.00")
    unpaid_issued_count = 0
    unpaid_issued_amount = Decimal("0.00")

    serialized_all: list[dict[str, Any]] = []
    for inv, cust in in_range:
        metrics = compute_invoice_payment_metrics(inv, today_iso)
        gt = q2(inv.grand_total)
        ap = q2(inv.amount_paid)
        out = q2(metrics["outstandingBalance"])
        p_status = metrics["paymentStatus"]

        if inv.status == "Draft":
            b = summary_buckets["Draft"]
            b["count"] += 1
            b["invoicedTotal"] += gt
        elif inv.status == "Cancelled":
            b = summary_buckets["Cancelled"]
            b["count"] += 1
            b["invoicedTotal"] += gt
        else:
            total_invoiced += gt
            total_collected += ap
            if out > Decimal("0.00"):
                outstanding_count += 1
                outstanding_amount += out
            if ap <= Decimal("0.00"):
                unpaid_issued_count += 1
                unpaid_issued_amount += gt

            if p_status in summary_buckets:
                b = summary_buckets[p_status]
                b["count"] += 1
                b["invoicedTotal"] += gt
                b["paidTotal"] += ap
                b["outstandingTotal"] += out

        serialized_all.append(
            {
                "id": str(inv.id),
                "invoiceNumber": inv.invoice_number,
                "customerId": str(inv.customer_id),
                "customerName": cust.business_name or cust.customer_name,
                "issueDate": inv.issue_date,
                "dueDate": inv.due_date,
                "grandTotal": float(gt),
                "amountPaid": float(ap),
                "outstandingBalance": float(out),
                "status": inv.status,
                "paymentStatus": p_status,
                "isOverdue": metrics["isOverdue"],
                "isGst": bool(inv.is_gst),
            }
        )

    if status and status != "All":
        if status == "Overdue":
            filtered_items = [x for x in serialized_all if x["isOverdue"]]
        elif status == "Outstanding":
            filtered_items = [x for x in serialized_all if x["outstandingBalance"] > 0]
        elif status in ("Unpaid", "Issued"):
            if status == "Unpaid":
                filtered_items = [x for x in serialized_all if x["status"] not in ("Draft", "Cancelled") and x["amountPaid"] <= 0]
            else:
                filtered_items = [x for x in serialized_all if x["status"] == "Issued"]
        else:
            filtered_items = [x for x in serialized_all if x["status"] == status or x["paymentStatus"] == status]
    else:
        filtered_items = serialized_all

    return {
        "period": {"from": date_from, "to": date_to},
        "summary": {
            "totalCount": len(in_range),
            "draftCount": summary_buckets["Draft"]["count"],
            "draftAmount": float(q2(summary_buckets["Draft"]["invoicedTotal"])),
            "issuedUnpaidCount": unpaid_issued_count,
            "issuedUnpaidAmount": float(q2(unpaid_issued_amount)),
            "unpaidNotOverdueCount": summary_buckets["Unpaid"]["count"],
            "partiallyPaidCount": summary_buckets["Partially Paid"]["count"],
            "partiallyPaidAmount": float(q2(summary_buckets["Partially Paid"]["invoicedTotal"])),
            "partiallyPaidOutstanding": float(q2(summary_buckets["Partially Paid"]["outstandingTotal"])),
            "paidCount": summary_buckets["Paid"]["count"],
            "paidAmount": float(q2(summary_buckets["Paid"]["invoicedTotal"])),
            "outstandingCount": outstanding_count,
            "outstandingAmount": float(q2(outstanding_amount)),
            "overdueCount": summary_buckets["Overdue"]["count"],
            "overdueAmount": float(q2(summary_buckets["Overdue"]["outstandingTotal"])),
            "cancelledCount": summary_buckets["Cancelled"]["count"],
            "cancelledAmount": float(q2(summary_buckets["Cancelled"]["invoicedTotal"])),
            "totalInvoicedAmount": float(q2(total_invoiced)),
            "totalCollectedAmount": float(q2(total_collected)),
        },
        "statusBreakdown": [
            {
                "status": k,
                "count": v["count"],
                "invoicedTotal": float(q2(v["invoicedTotal"])),
                "paidTotal": float(q2(v["paidTotal"])),
                "outstandingTotal": float(q2(v["outstandingTotal"])),
            }
            for k, v in summary_buckets.items()
        ],
        "items": filtered_items,
    }


def get_quotation_report(
    db: Session,
    ctx: OrgContext,
    *,
    date_from: str = "",
    date_to: str = "",
    status: str = "All",
) -> dict:
    today_iso = _today_iso()
    rows = db.execute(
        select(Quotation, Customer, Invoice.invoice_number)
        .join(Customer, Customer.id == Quotation.customer_id)
        .outerjoin(Invoice, Invoice.id == Quotation.converted_invoice_id)
        .where(Quotation.organization_id == ctx.organization_id)
        .order_by(Quotation.issue_date.desc(), Quotation.created_at.desc())
    ).all()

    in_range = [(q, cust, inv_num) for q, cust, inv_num in rows if _in_date_range(q.issue_date, date_from, date_to)]
    summary = _compute_quotation_rate_summary([q for q, _, _ in in_range], today_iso)

    items = []
    for q, cust, inv_num in in_range:
        is_conv = q.status == "Converted to Invoice" or q.converted_invoice_id is not None
        eff_status = "Converted to Invoice" if is_conv else q.status
        if status and status != "All":
            if status in ("Converted", "Converted to Invoice"):
                if not is_conv:
                    continue
            elif eff_status != status:
                continue
        items.append(
            {
                "id": str(q.id),
                "quotationNumber": q.quotation_number,
                "customerId": str(q.customer_id),
                "customerName": cust.business_name or cust.customer_name,
                "issueDate": q.issue_date,
                "validUntil": q.valid_until,
                "grandTotal": float(q2(q.grand_total)),
                "status": eff_status,
                "convertedInvoiceId": str(q.converted_invoice_id) if q.converted_invoice_id else None,
                "convertedInvoiceNumber": inv_num,
            }
        )

    return {
        "period": {"from": date_from, "to": date_to},
        "summary": summary,
        "items": items,
    }


def get_gst_report(
    db: Session,
    ctx: OrgContext,
    *,
    date_from: str = "",
    date_to: str = "",
) -> dict:
    invs = list(
        db.scalars(
            select(Invoice).where(
                Invoice.organization_id == ctx.organization_id,
                Invoice.status.notin_(["Draft", "Cancelled"]),
            )
        ).all()
    )
    in_range_invs = [inv for inv in invs if _in_date_range(inv.issue_date, date_from, date_to)]
    gst_invs = [inv for inv in in_range_invs if inv.is_gst]
    non_gst_invs = [inv for inv in in_range_invs if not inv.is_gst]

    tot_taxable = Decimal("0.00")
    tot_cgst = Decimal("0.00")
    tot_sgst = Decimal("0.00")
    tot_igst = Decimal("0.00")
    tot_tax = Decimal("0.00")
    tot_grand = Decimal("0.00")

    monthly_map: dict[str, dict[str, Any]] = {}
    for inv in gst_invs:
        tx = q2(inv.taxable_total)
        cg = q2(inv.cgst_amount if hasattr(inv, "cgst_amount") else inv.cgst_total)
        sg = q2(inv.sgst_total)
        ig = q2(inv.igst_total)
        tt = q2(inv.tax_total)
        gt = q2(inv.grand_total)
        tot_taxable += tx
        tot_cgst += cg
        tot_sgst += sg
        tot_igst += ig
        tot_tax += tt
        tot_grand += gt

        m_key = (inv.issue_date or "")[:7] or "Unknown"
        if m_key not in monthly_map:
            monthly_map[m_key] = {
                "month": m_key,
                "invoiceCount": 0,
                "taxableValue": Decimal("0.00"),
                "cgstAmount": Decimal("0.00"),
                "sgstAmount": Decimal("0.00"),
                "igstAmount": Decimal("0.00"),
                "totalTax": Decimal("0.00"),
                "grandTotal": Decimal("0.00"),
            }
        mb = monthly_map[m_key]
        mb["invoiceCount"] += 1
        mb["taxableValue"] += tx
        mb["cgstAmount"] += cg
        mb["sgstAmount"] += sg
        mb["igstAmount"] += ig
        mb["totalTax"] += tt
        mb["grandTotal"] += gt

    rate_summary: list[dict[str, Any]] = []
    hsn_summary: list[dict[str, Any]] = []
    gst_inv_ids = [inv.id for inv in gst_invs]

    if gst_inv_ids:
        tb_rows = db.scalars(
            select(InvoiceTaxBreakdown).where(InvoiceTaxBreakdown.invoice_id.in_(gst_inv_ids))
        ).all()

        rate_agg: dict[Decimal, dict[str, Any]] = {}
        hsn_agg: dict[tuple[str, Decimal], dict[str, Any]] = {}

        for tb in tb_rows:
            rate = q2(tb.gst_rate)
            tx = q2(tb.taxable_value)
            cg = q2(tb.cgst_amount)
            sg = q2(tb.sgst_amount)
            ig = q2(tb.igst_amount)
            tt = q2(tb.total_tax)

            if rate not in rate_agg:
                rate_agg[rate] = {
                    "gstRate": float(rate),
                    "invoiceIds": set(),
                    "taxableValue": Decimal("0.00"),
                    "cgstAmount": Decimal("0.00"),
                    "sgstAmount": Decimal("0.00"),
                    "igstAmount": Decimal("0.00"),
                    "totalTax": Decimal("0.00"),
                }
            ra = rate_agg[rate]
            ra["invoiceIds"].add(tb.invoice_id)
            ra["taxableValue"] += tx
            ra["cgstAmount"] += cg
            ra["sgstAmount"] += sg
            ra["igstAmount"] += ig
            ra["totalTax"] += tt

            h_key = ((tb.hsn_sac or "").strip() or "N/A", rate)
            if h_key not in hsn_agg:
                hsn_agg[h_key] = {
                    "hsnSac": h_key[0],
                    "gstRate": float(rate),
                    "taxableValue": Decimal("0.00"),
                    "cgstAmount": Decimal("0.00"),
                    "sgstAmount": Decimal("0.00"),
                    "igstAmount": Decimal("0.00"),
                    "totalTax": Decimal("0.00"),
                }
            ha = hsn_agg[h_key]
            ha["taxableValue"] += tx
            ha["cgstAmount"] += cg
            ha["sgstAmount"] += sg
            ha["igstAmount"] += ig
            ha["totalTax"] += tt

        rate_summary = [
            {
                "gstRate": v["gstRate"],
                "invoiceCount": len(v["invoiceIds"]),
                "taxableValue": float(q2(v["taxableValue"])),
                "cgstAmount": float(q2(v["cgstAmount"])),
                "sgstAmount": float(q2(v["sgstAmount"])),
                "igstAmount": float(q2(v["igstAmount"])),
                "totalTax": float(q2(v["totalTax"])),
            }
            for v in sorted(rate_agg.values(), key=lambda x: x["gstRate"])
        ]
        hsn_summary = [
            {
                "hsnSac": v["hsnSac"],
                "gstRate": v["gstRate"],
                "taxableValue": float(q2(v["taxableValue"])),
                "cgstAmount": float(q2(v["cgstAmount"])),
                "sgstAmount": float(q2(v["sgstAmount"])),
                "igstAmount": float(q2(v["igstAmount"])),
                "totalTax": float(q2(v["totalTax"])),
            }
            for v in sorted(hsn_agg.values(), key=lambda x: x["taxableValue"], reverse=True)
        ]

    monthly_summary = [
        {
            "month": v["month"],
            "invoiceCount": v["invoiceCount"],
            "taxableValue": float(q2(v["taxableValue"])),
            "cgstAmount": float(q2(v["cgstAmount"])),
            "sgstAmount": float(q2(v["sgstAmount"])),
            "igstAmount": float(q2(v["igstAmount"])),
            "totalTax": float(q2(v["totalTax"])),
            "grandTotal": float(q2(v["grandTotal"])),
        }
        for v in sorted(monthly_map.values(), key=lambda x: x["month"])
    ]

    return {
        "period": {"from": date_from, "to": date_to},
        "disclaimer": GST_REPORT_DISCLAIMER,
        "isStatutoryReturn": False,
        "totals": {
            "gstInvoiceCount": len(gst_invs),
            "nonGstInvoiceCount": len(non_gst_invs),
            "nonGstTotal": float(q2(sum((q2(i.grand_total) for i in non_gst_invs), Decimal("0.00")))),
            "taxableValue": float(q2(tot_taxable)),
            "cgstAmount": float(q2(tot_cgst)),
            "sgstAmount": float(q2(tot_sgst)),
            "igstAmount": float(q2(tot_igst)),
            "totalTax": float(q2(tot_tax)),
            "grandTotal": float(q2(tot_grand)),
        },
        "rateSummary": rate_summary,
        "hsnSummary": hsn_summary,
        "monthlySummary": monthly_summary,
    }


def get_dashboard(
    db: Session,
    ctx: OrgContext,
    *,
    date_from: str = "",
    date_to: str = "",
) -> dict:
    today_iso = _today_iso()
    inv_rows = InvoiceRepository(db, ctx.organization_id).list_invoices()
    quo_rows = QuotationRepository(db, ctx.organization_id).list_quotations()
    customer_count = CustomerRepository(db, ctx.organization_id).count_active()
    template_count = TemplateRepository(db, ctx.organization_id).count_active()
    product_count = ProductRepository(db, ctx.organization_id).count_active()
    audit_rows = OrgRepository(db).list_audit_logs(ctx.organization_id, limit=8)

    in_range_invs = [(inv, cust, creator) for inv, cust, creator in inv_rows if _in_date_range(inv.issue_date, date_from, date_to)]
    in_range_quos = [(q, cust, creator) for q, cust, creator in quo_rows if _in_date_range(q.issue_date, date_from, date_to)]

    # Valid invoiced documents exclude Draft and Cancelled
    valid_invoices = [(inv, cust) for inv, cust, _ in in_range_invs if inv.status not in ("Draft", "Cancelled")]
    total_invoiced = sum((q2(inv.grand_total) for inv, _ in valid_invoices), Decimal("0.00"))
    outstanding_balance = sum(
        (max(Decimal("0.00"), q2(inv.grand_total) - q2(inv.amount_paid)) for inv, _ in valid_invoices),
        Decimal("0.00"),
    )

    overdue_balance = Decimal("0.00")
    overdue_invoice_count = 0
    for inv, _ in valid_invoices:
        m = compute_invoice_payment_metrics(inv, today_iso)
        if m["isOverdue"]:
            overdue_invoice_count += 1
            overdue_balance += q2(m["outstandingBalance"])

    pay_rows = db.execute(
        select(InvoicePayment, Invoice.status)
        .join(Invoice, Invoice.id == InvoicePayment.invoice_id)
        .where(
            InvoicePayment.organization_id == ctx.organization_id,
            InvoicePayment.status == "Posted",
            Invoice.status != "Cancelled",
        )
    ).all()
    filtered_payments = [p for p, _ in pay_rows if _in_date_range(p.payment_date, date_from, date_to)]
    total_collected = sum((q2(p.amount) for p in filtered_payments), Decimal("0.00"))

    month_map: dict[str, dict[str, Any]] = {}
    for inv, _ in valid_invoices:
        month = (inv.issue_date or "")[:7] or today_iso[:7]
        if month not in month_map:
            month_map[month] = {
                "month": month,
                "revenue": Decimal("0.00"),
                "invoicedTotal": Decimal("0.00"),
                "collected": Decimal("0.00"),
                "invoices": 0,
            }
        gt = q2(inv.grand_total)
        month_map[month]["revenue"] += gt
        month_map[month]["invoicedTotal"] += gt
        month_map[month]["invoices"] += 1

    for p in filtered_payments:
        month = (p.payment_date or "")[:7] or today_iso[:7]
        if month not in month_map:
            month_map[month] = {
                "month": month,
                "revenue": Decimal("0.00"),
                "invoicedTotal": Decimal("0.00"),
                "collected": Decimal("0.00"),
                "invoices": 0,
            }
        month_map[month]["collected"] += q2(p.amount)

    monthly_trends = [
        {
            "month": entry["month"],
            "revenue": float(q2(entry["revenue"])),
            "invoicedTotal": float(q2(entry["invoicedTotal"])),
            "collected": float(q2(entry["collected"])),
            "invoices": entry["invoices"],
        }
        for entry in sorted(month_map.values(), key=lambda x: x["month"])
    ]

    status_counts: dict[str, int] = defaultdict(int)
    for inv, _, _ in in_range_invs:
        m = compute_invoice_payment_metrics(inv, today_iso)
        bucket_name = m["paymentStatus"] if inv.status not in ("Draft", "Cancelled") else inv.status
        status_counts[bucket_name] += 1
    payment_status_overview = [{"name": k, "value": v} for k, v in status_counts.items()]

    quo_summary = _compute_quotation_rate_summary([q for q, _, _ in in_range_quos], today_iso)

    # Top customers & top products within date filter
    analytics_data = get_analytics(db, ctx, date_from=date_from, date_to=date_to)

    return {
        "period": {"from": date_from, "to": date_to},
        "definitions": {
            "totalInvoiced": "Grand total of issued, partially paid, and paid invoices in the selected period (excludes Draft & Cancelled).",
            "totalCollected": "Sum of Posted payments recorded in invoice_payments within the selected period.",
            "outstandingBalance": "Remaining unpaid balance across issued invoices in the selected period.",
            "overdueBalance": "Outstanding balance on issued invoices whose dueDate is earlier than today.",
            "quotationConversionRate": "Percentage of non-Draft, non-Cancelled quotations converted to invoices.",
        },
        "stats": {
            "totalInvoices": len(in_range_invs),
            "issuedInvoices": len(valid_invoices),
            "totalRevenue": float(q2(total_invoiced)),
            "totalInvoicedAmount": float(q2(total_invoiced)),
            "totalCollectedAmount": float(q2(total_collected)),
            "pendingPayments": float(q2(outstanding_balance)),
            "outstandingBalance": float(q2(outstanding_balance)),
            "overdueBalance": float(q2(overdue_balance)),
            "overdueInvoiceCount": overdue_invoice_count,
            "totalQuotations": len(in_range_quos),
            "convertedQuotations": quo_summary["convertedCount"],
            "quotationConversionRate": quo_summary["conversionRate"],
            "quotationAcceptanceRate": quo_summary["acceptanceRate"],
            "totalCustomers": customer_count,
            "totalTemplates": template_count,
            "totalProducts": product_count,
        },
        "monthlyTrends": monthly_trends,
        "paymentStatusOverview": payment_status_overview,
        "quotationSummary": quo_summary,
        "topCustomers": analytics_data["topCustomers"][:5],
        "topProducts": analytics_data["topProducts"][:5],
        "recentInvoices": [
            {
                "id": str(inv.id),
                "invoiceNumber": inv.invoice_number,
                "customerName": cust.business_name or cust.customer_name,
                "issueDate": inv.issue_date,
                "dueDate": inv.due_date,
                "grandTotal": float(q2(inv.grand_total)),
                "amountPaid": float(q2(inv.amount_paid)),
                "status": inv.status,
                **compute_invoice_payment_metrics(inv, today_iso),
            }
            for inv, cust, _ in in_range_invs[:5]
        ],
        "recentQuotations": [
            {
                "id": str(q.id),
                "quotationNumber": q.quotation_number,
                "customerName": cust.business_name or cust.customer_name,
                "issueDate": q.issue_date,
                "validUntil": q.valid_until,
                "grandTotal": float(q2(q.grand_total)),
                "status": q.status,
            }
            for q, cust, _ in in_range_quos[:5]
        ],
        "recentActivities": [
            {
                "id": str(log.id),
                "action": log.action,
                "entityType": log.entity_type,
                "entityId": log.entity_id,
                "metadata": log.metadata_json or {},
                "createdAt": log.created_at.isoformat(),
                "userName": user_name or "System",
            }
            for log, user_name in audit_rows
        ],
    }


def get_analytics(
    db: Session,
    ctx: OrgContext,
    *,
    date_from: str = "",
    date_to: str = "",
) -> dict:
    inv_filters = [
        Invoice.organization_id == ctx.organization_id,
        Invoice.status.notin_(["Draft", "Cancelled"]),
    ]
    if date_from:
        inv_filters.append(Invoice.issue_date >= date_from)
    if date_to:
        inv_filters.append(Invoice.issue_date <= date_to)

    gst_rows = db.execute(
        select(
            InvoiceTaxBreakdown.hsn_sac,
            InvoiceTaxBreakdown.gst_rate,
            func.sum(InvoiceTaxBreakdown.taxable_value).label("taxable_value"),
            func.sum(InvoiceTaxBreakdown.cgst_amount).label("cgst_amount"),
            func.sum(InvoiceTaxBreakdown.sgst_amount).label("sgst_amount"),
            func.sum(InvoiceTaxBreakdown.igst_amount).label("igst_amount"),
            func.sum(InvoiceTaxBreakdown.total_tax).label("total_tax"),
        )
        .join(Invoice, Invoice.id == InvoiceTaxBreakdown.invoice_id)
        .where(*inv_filters, Invoice.is_gst.is_(True))
        .group_by(InvoiceTaxBreakdown.hsn_sac, InvoiceTaxBreakdown.gst_rate)
        .order_by(func.sum(InvoiceTaxBreakdown.taxable_value).desc())
    ).all()

    cust_rows = db.execute(
        select(
            Customer.id,
            Customer.business_name,
            Customer.customer_name,
            func.count(Invoice.id).label("invoice_count"),
            func.sum(Invoice.grand_total).label("total_billed"),
            func.sum(Invoice.amount_paid).label("total_paid"),
        )
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(*inv_filters)
        .group_by(Customer.id, Customer.business_name, Customer.customer_name)
        .order_by(func.sum(Invoice.grand_total).desc())
        .limit(10)
    ).all()

    prod_rows = db.execute(
        select(
            InvoiceItem.name,
            InvoiceItem.hsn_sac,
            func.sum(InvoiceItem.quantity).label("total_quantity"),
            func.sum(InvoiceItem.line_total).label("total_revenue"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .where(*inv_filters)
        .group_by(InvoiceItem.name, InvoiceItem.hsn_sac)
        .order_by(func.sum(InvoiceItem.line_total).desc())
        .limit(10)
    ).all()

    return {
        "period": {"from": date_from, "to": date_to},
        "gstSummary": [
            {
                "hsnSac": r.hsn_sac,
                "gstRate": float(r.gst_rate),
                "taxableValue": float(r.taxable_value or 0),
                "cgstAmount": float(r.cgst_amount or 0),
                "sgstAmount": float(r.sgst_amount or 0),
                "igstAmount": float(r.igst_amount or 0),
                "totalTax": float(r.total_tax or 0),
            }
            for r in gst_rows
        ],
        "topCustomers": [
            {
                "id": str(r.id),
                "customerName": r.business_name or r.customer_name,
                "invoiceCount": int(r.invoice_count),
                "totalBilled": float(r.total_billed or 0),
                "totalPaid": float(r.total_paid or 0),
                "outstandingBalance": float(max(Decimal("0.00"), q2(r.total_billed or 0) - q2(r.total_paid or 0))),
            }
            for r in cust_rows
        ],
        "topProducts": [
            {
                "productName": r.name,
                "hsnSac": r.hsn_sac or "",
                "totalQuantity": float(r.total_quantity or 0),
                "totalRevenue": float(r.total_revenue or 0),
            }
            for r in prod_rows
        ],
    }


def global_search(db: Session, ctx: OrgContext, q: str) -> dict:
    clean = q.strip().lower()
    if not clean:
        return {"results": []}
    pattern = f"%{clean}%"

    invs = db.execute(
        select(Invoice.id, Invoice.invoice_number, Invoice.status)
        .where(Invoice.organization_id == ctx.organization_id, func.lower(Invoice.invoice_number).like(pattern))
        .limit(4)
    ).all()
    quos = db.execute(
        select(Quotation.id, Quotation.quotation_number, Quotation.status)
        .where(Quotation.organization_id == ctx.organization_id, func.lower(Quotation.quotation_number).like(pattern))
        .limit(4)
    ).all()
    custs = db.execute(
        select(Customer.id, Customer.business_name, Customer.customer_name, Customer.phone)
        .where(
            Customer.organization_id == ctx.organization_id,
            Customer.is_archived.is_(False),
            or_(
                func.lower(func.coalesce(Customer.business_name, "")).like(pattern),
                func.lower(Customer.customer_name).like(pattern),
            ),
        )
        .limit(4)
    ).all()
    prods = db.execute(
        select(Product.id, Product.product_name, Product.product_code)
        .where(
            Product.organization_id == ctx.organization_id,
            Product.is_archived.is_(False),
            or_(
                func.lower(Product.product_name).like(pattern),
                func.lower(Product.product_code).like(pattern),
            ),
        )
        .limit(4)
    ).all()
    tpls = db.execute(
        select(Template.id, Template.name, Template.document_type)
        .where(
            Template.organization_id == ctx.organization_id,
            Template.is_archived.is_(False),
            func.lower(Template.name).like(pattern),
        )
        .limit(4)
    ).all()

    results = (
        [{"id": str(r.id), "title": r.invoice_number, "subtitle": r.status, "type": "invoice", "path": f"/invoices/{r.id}"} for r in invs]
        + [{"id": str(r.id), "title": r.quotation_number, "subtitle": r.status, "type": "quotation", "path": f"/quotations/{r.id}"} for r in quos]
        + [{"id": str(r.id), "title": r.business_name or r.customer_name, "subtitle": r.phone, "type": "customer", "path": "/customers"} for r in custs]
        + [{"id": str(r.id), "title": r.product_name, "subtitle": r.product_code, "type": "product", "path": "/products"} for r in prods]
        + [{"id": str(r.id), "title": r.name, "subtitle": r.document_type, "type": "template", "path": f"/templates/{r.id}/design"} for r in tpls]
    )
    return {"results": results}
