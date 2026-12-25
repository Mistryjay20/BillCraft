"""Billing service: Tax preview, Invoice lifecycle (Draft/Issued/Paid/Cancelled), and Quotations."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import math
from typing import Any
import uuid
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.deps import OrgContext, parse_uuid
from app.document_engine.schema_engine import (
    apply_form_defaults,
    flatten_form_fields,
    resolve_bound_custom_values,
    validate_submitted_form_values,
)
from app.models.entities import (
    AuditLog,
    BusinessProfile,
    Invoice,
    InvoiceItem,
    InvoicePayment,
    InvoiceTaxBreakdown,
    OrganizationSetting,
    Quotation,
    QuotationItem,
)
from app.repositories.base import write_audit_log
from app.repositories.catalog_repo import CustomerRepository, ProductRepository
from app.repositories.document_repo import DocumentFileRepository, InvoiceRepository, QuotationRepository
from app.repositories.org_repo import OrgRepository
from app.repositories.template_repo import TemplateRepository
from app.schemas.dto import (
    InvoiceCreateRequest,
    InvoiceUpdateRequest,
    PaymentCreateRequest,
    PaymentReverseRequest,
    QuotationCreateRequest,
    QuotationIssueRequest,
    QuotationUpdateRequest,
    TaxCalculationRequest,
)
from app.services.numbering_service import allocate_document_number
from app.services.quotation_lifecycle_service import (
    apply_status_timestamp,
    compute_quotation_flags,
    record_quotation_history,
    transition_quotation_status,
)
from app.services.tax_service import calculate_document_taxes, q2
from app.services.validation_service import (
    INDIAN_STATE_CATALOG,
    STANDARD_GST_RATES,
    validate_gst_rate,
    validate_hsn_sac,
)


def _optional_uuid(val: Any) -> uuid.UUID | None:
    if not val:
        return None
    try:
        return uuid.UUID(str(val))
    except (ValueError, TypeError):
        return None


def _acquire_idempotency_lock_and_check(
    db: Session,
    org_id: uuid.UUID,
    entity_type: str,
    key: str | None,
) -> tuple[str | None, uuid.UUID | None]:
    clean = (key or "").strip()[:120]
    if not clean:
        return None, None
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
        {"lock_key": f"{org_id}:{entity_type}:{clean}"},
    )
    row = db.execute(
        select(AuditLog)
        .where(
            AuditLog.organization_id == org_id,
            AuditLog.entity_type == entity_type,
            AuditLog.metadata_json["idempotencyKey"].astext == clean,
        )
        .order_by(AuditLog.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row and row.entity_id:
        try:
            return clean, uuid.UUID(str(row.entity_id))
        except ValueError:
            return clean, None
    return clean, None


def _validate_org_line_products(
    db: Session,
    org_id: uuid.UUID,
    items: list[dict[str, Any]],
) -> None:
    prod_repo = ProductRepository(db, org_id)
    for it in items:
        pid = it.get("productId")
        if pid:
            parsed = _optional_uuid(pid)
            if not parsed or not prod_repo.get_by_id(parsed):
                raise HTTPException(
                    status_code=400,
                    detail="Referenced product was not found in this organization.",
                )


def _prepare_custom_fields(
    db: Session,
    ctx: OrgContext,
    form_fields: list[dict[str, Any]] | None,
    bindings: list[dict[str, Any]] | None,
    raw_input: dict[str, Any] | None,
    calc: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    raw_custom = apply_form_defaults(form_fields, raw_input if isinstance(raw_input, dict) else {})
    validation_errors = validate_submitted_form_values(form_fields, raw_custom)
    if validation_errors:
        raise HTTPException(
            status_code=400,
            detail="Custom form validation failed: " + "; ".join(validation_errors.values()),
        )

    flat = [x["field"] for x in flatten_form_fields(form_fields or [])]
    needs_customers = any(
        f.get("type") == "customer_selector"
        or any(sub.get("type") == "customer_selector" for sub in (f.get("itemFields") or []) if isinstance(sub, dict))
        for f in flat
    )
    needs_products = any(
        f.get("type") == "product_selector"
        or any(sub.get("type") == "product_selector" for sub in (f.get("itemFields") or []) if isinstance(sub, dict))
        for f in flat
    )

    context_data: dict[str, Any] = {
        "subtotal": calc["subtotal"],
        "discount": calc["totalDiscount"],
    }
    if needs_customers:
        context_data["customers"] = [
            {
                "id": str(c.id),
                "customerName": c.customer_name,
                "businessName": c.business_name or "",
            }
            for c in CustomerRepository(db, ctx.organization_id).list_customers(status="all")
        ]
    if needs_products:
        context_data["products"] = [
            {
                "id": str(p.id),
                "productName": p.product_name,
                "productCode": p.product_code,
                "hsnSac": p.hsn_sac or "",
                "price": float(p.price),
            }
            for p in ProductRepository(db, ctx.organization_id).list_products(status="all")
        ]

    resolved_custom = resolve_bound_custom_values(
        form_fields=form_fields,
        bindings=bindings,
        values=raw_custom,
        context_data=context_data,
    )
    return raw_custom, resolved_custom


def _build_snapshot(
    *,
    biz: BusinessProfile | None,
    settings_row: OrganizationSetting | None = None,
    cust,
    issue_date: str,
    due_or_valid_date: str,
    place_of_supply: str,
    is_gst: bool,
    calc: dict[str, Any],
    resolved_custom: dict[str, Any],
    notes: str,
    body_content: str = "",
    template_version_num: int,
    is_quotation: bool = False,
    payment_mode_override: str | None = None,
    payment_terms_override: str | None = None,
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "issueDate": issue_date,
        "placeOfSupply": place_of_supply,
        "paymentMode": resolved_custom.get("payment_mode") or payment_mode_override or ("As per quotation terms" if is_quotation else ""),
        "paymentTerms": payment_terms_override or (settings_row.default_payment_terms if settings_row else "") or "",
        "referenceNumber": resolved_custom.get("reference_number") or "",
        "termsAndConditions": notes or (settings_row.default_document_notes if settings_row else None) or (biz.default_terms if biz else "") or "",
        "showBankDetails": bool(settings_row.show_bank_details) if settings_row else True,
        "showUpiQr": bool(settings_row.show_upi_qr) if settings_row else True,
        "showSignature": bool(settings_row.show_signature) if settings_row else True,
    }
    if is_quotation:
        meta["validUntil"] = due_or_valid_date
        meta["bodyContent"] = body_content.strip()
    else:
        meta["dueDate"] = due_or_valid_date

    return {
        "business": {
            "businessName": biz.business_name if biz else "Business",
            "legalName": (biz.legal_name or biz.business_name) if biz else "Business",
            "tradeName": (biz.trade_name or biz.business_name) if biz else "Business",
            "businessType": (biz.business_type or "Proprietorship") if biz else "Proprietorship",
            "gstin": (biz.gstin or "") if biz else "",
            "pan": (biz.pan or "") if biz else "",
            "phone": (biz.phone or "") if biz else "",
            "email": (biz.email or "") if biz else "",
            "website": (biz.website or "") if biz else "",
            "address": (biz.address or "") if biz else "",
            "city": (biz.city or "") if biz else "",
            "state": (biz.state or "Gujarat") if biz else "Gujarat",
            "stateCode": (biz.state_code or "24") if biz else "24",
            "pincode": (biz.pincode or "") if biz else "",
            "logoUrl": (biz.logo_url or "") if biz else "",
            "upiId": (biz.upi_id or "") if biz else "",
            "bankDetails": (biz.bank_details or "") if biz else "",
            "defaultTerms": (biz.default_terms or "") if biz else "",
            "authorizedSignatoryName": (biz.authorized_signatory_name or "") if biz else "",
            "authorizedSignatoryDesignation": (biz.authorized_signatory_designation or "") if biz else "",
            "signatureUrl": (biz.signature_url or "") if biz else "",
        },
        "customer": {
            "id": str(cust.id),
            "customerName": cust.business_name or cust.customer_name,
            "contactName": cust.customer_name,
            "customerType": getattr(cust, "customer_type", "Business") or "Business",
            "gstRegistrationType": getattr(cust, "gst_registration_type", "Unregistered") or "Unregistered",
            "phone": cust.phone,
            "email": cust.email or "",
            "gstin": cust.gstin or "",
            "pan": getattr(cust, "pan", "") or "",
            "billingAddress": cust.billing_address or "",
            "shippingAddress": cust.shipping_address or "",
            "state": cust.state,
            "stateCode": getattr(cust, "state_code", "24") or "24",
            "pincode": cust.pincode or "",
        },
        "meta": meta,
        "customFields": resolved_custom,
        "items": calc["items"],
        "totals": calc,
        "taxBreakdowns": calc["taxBreakdowns"],
        "isGst": is_gst,
        "templateVersion": template_version_num,
    }


def _build_invoice_children(
    invoice_id: uuid.UUID,
    calc: dict[str, Any],
) -> tuple[list[InvoiceItem], list[InvoiceTaxBreakdown]]:
    items = [
        InvoiceItem(
            invoice_id=invoice_id,
            product_id=_optional_uuid(it.get("productId")),
            name=it["name"],
            code=it.get("code") or "",
            hsn_sac=it.get("hsnSac") or "",
            unit=it.get("unit") or "Nos",
            quantity=Decimal(str(it["quantity"])),
            unit_price=Decimal(str(it["unitPrice"])),
            discount_percent=Decimal(str(it["discountPercent"])),
            discount_amount=Decimal(str(it["discountAmount"])),
            taxable_value=Decimal(str(it["taxableValue"])),
            gst_rate=Decimal(str(it["gstRate"])),
            cgst_amount=Decimal(str(it["cgstAmount"])),
            sgst_amount=Decimal(str(it["sgstAmount"])),
            igst_amount=Decimal(str(it["igstAmount"])),
            total_tax=Decimal(str(it["totalTax"])),
            line_total=Decimal(str(it["lineTotal"])),
            tax_inclusive=bool(it.get("taxInclusive", False)),
        )
        for it in calc["items"]
    ]
    breakdowns = [
        InvoiceTaxBreakdown(
            invoice_id=invoice_id,
            hsn_sac=tb["hsnSac"],
            gst_rate=Decimal(str(tb["gstRate"])),
            taxable_value=Decimal(str(tb["taxableValue"])),
            cgst_amount=Decimal(str(tb["cgstAmount"])),
            sgst_amount=Decimal(str(tb["sgstAmount"])),
            igst_amount=Decimal(str(tb["igstAmount"])),
            total_tax=Decimal(str(tb["totalTax"])),
        )
        for tb in calc["taxBreakdowns"]
    ]
    return items, breakdowns


def get_tax_configuration(db: Session, ctx: OrgContext) -> dict:
    org_repo = OrgRepository(db)
    biz = org_repo.get_business_profile(ctx.organization_id)
    settings_row = org_repo.get_org_settings(ctx.organization_id)
    return {
        "standardRates": [float(r) for r in STANDARD_GST_RATES],
        "states": INDIAN_STATE_CATALOG,
        "supplyRules": {
            "intraState": "CGST (50%) + SGST (50%) when business state matches Place of Supply.",
            "interState": "IGST (100%) when business state differs from Place of Supply.",
        },
        "organizationDefaults": {
            "defaultGstEnabled": bool(settings_row.default_gst_enabled) if settings_row else True,
            "defaultGstRate": float(settings_row.default_gst_rate if settings_row and settings_row.default_gst_rate is not None else Decimal("18.00")),
            "taxInclusiveDefault": bool(settings_row.tax_inclusive_default) if settings_row else False,
            "roundOffEnabled": bool(settings_row.round_off_enabled) if settings_row else True,
            "businessState": biz.state if biz else "Gujarat",
            "businessStateCode": (biz.state_code if biz else "24") or "24",
            "defaultPlaceOfSupply": (biz.default_place_of_supply or biz.state) if biz else "Gujarat",
        },
    }


def _validate_tax_items(items: list[dict[str, Any]], is_gst: bool) -> None:
    for it in items:
        if is_gst:
            validate_gst_rate(it.get("gstRate", 18))
        if it.get("hsnSac"):
            validate_hsn_sac(it.get("hsnSac"))


def calculate_tax_preview(db: Session, ctx: OrgContext, payload: TaxCalculationRequest) -> dict:
    org_repo = OrgRepository(db)
    biz = org_repo.get_business_profile(ctx.organization_id)
    settings_row: OrganizationSetting | None = org_repo.get_org_settings(ctx.organization_id)
    raw_items = [i.model_dump() for i in payload.items]
    _validate_tax_items(raw_items, payload.isGst)
    try:
        return calculate_document_taxes(
            is_gst=payload.isGst,
            business_state=biz.state if biz else "Gujarat",
            place_of_supply=payload.placeOfSupply or (biz.default_place_of_supply or biz.state if biz else "Gujarat"),
            items=raw_items,
            document_discount=payload.documentDiscountAmount,
            round_off_enabled=bool(settings_row.round_off_enabled) if settings_row else True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def compute_invoice_payment_metrics(inv: Invoice, today_iso: str | None = None) -> dict[str, Any]:
    ref_today = today_iso or datetime.now(timezone.utc).date().isoformat()
    grand_total = q2(inv.grand_total or Decimal("0.00"))
    amount_paid = q2(inv.amount_paid or Decimal("0.00"))
    if inv.status in ("Draft", "Cancelled"):
        outstanding = Decimal("0.00")
        is_overdue = False
        payment_status = inv.status
    else:
        outstanding = max(Decimal("0.00"), q2(grand_total - amount_paid))
        is_overdue = bool(
            inv.due_date
            and str(inv.due_date).strip() != ""
            and str(inv.due_date).strip()[:10] < ref_today
            and outstanding > Decimal("0.00")
        )
        if outstanding <= Decimal("0.00") and (inv.status == "Paid" or amount_paid >= grand_total):
            payment_status = "Paid"
        elif is_overdue:
            payment_status = "Overdue"
        elif amount_paid > Decimal("0.00"):
            payment_status = "Partially Paid"
        else:
            payment_status = "Unpaid"
    return {
        "outstandingBalance": float(outstanding),
        "balanceDue": float(outstanding),
        "isOverdue": is_overdue,
        "paymentStatus": payment_status,
    }


def _serialize_payment(
    p: InvoicePayment,
    recorded_by_name: str | None = None,
    reversed_by_name: str | None = None,
) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "invoiceId": str(p.invoice_id),
        "paymentDate": p.payment_date,
        "amount": float(q2(p.amount)),
        "paymentMethod": p.payment_method,
        "referenceNumber": p.reference_number or "",
        "notes": p.notes or "",
        "status": p.status,
        "recordedBy": str(p.recorded_by) if p.recorded_by else None,
        "recordedByName": recorded_by_name or "System",
        "reversedAt": p.reversed_at.isoformat() if p.reversed_at else None,
        "reversedBy": str(p.reversed_by) if p.reversed_by else None,
        "reversedByName": reversed_by_name,
        "reversalReason": p.reversal_reason or "",
        "createdAt": p.created_at.isoformat(),
    }


def list_invoices(
    db: Session,
    ctx: OrgContext,
    *,
    status: str = "",
    search: str = "",
) -> dict:
    repo = InvoiceRepository(db, ctx.organization_id)
    rows = repo.list_invoices(status=status, search=search)
    today_iso = datetime.now(timezone.utc).date().isoformat()
    return {
        "items": [
            {
                "id": str(inv.id),
                "invoiceNumber": inv.invoice_number,
                "customerId": str(inv.customer_id),
                "customerName": cust.business_name or cust.customer_name,
                "templateId": str(inv.template_id),
                "status": inv.status,
                "isGst": bool(inv.is_gst),
                "issueDate": inv.issue_date,
                "dueDate": inv.due_date,
                "placeOfSupply": inv.place_of_supply,
                "subtotal": float(inv.subtotal),
                "taxTotal": float(inv.tax_total),
                "grandTotal": float(inv.grand_total),
                "amountPaid": float(inv.amount_paid),
                **compute_invoice_payment_metrics(inv, today_iso),
                "createdByName": creator_name or "System",
                "createdAt": inv.created_at.isoformat(),
                "issuedAt": inv.issued_at.isoformat() if inv.issued_at else None,
            }
            for inv, cust, creator_name in rows
        ]
    }


def create_invoice(
    db: Session,
    ctx: OrgContext,
    payload: InvoiceCreateRequest,
    *,
    idempotency_key: str | None = None,
) -> dict:
    if not payload.items:
        raise HTTPException(status_code=400, detail="customerId, templateId, and at least 1 line item are required.")

    clean_key, existing_id = _acquire_idempotency_lock_and_check(
        db,
        ctx.organization_id,
        "invoice",
        idempotency_key or payload.clientRequestId,
    )
    if existing_id:
        existing = InvoiceRepository(db, ctx.organization_id).get_by_id(existing_id)
        if existing:
            return {
                "id": str(existing.id),
                "invoiceNumber": existing.invoice_number,
                "status": existing.status,
                "grandTotal": float(existing.grand_total),
                "customFields": existing.custom_fields_json or {},
                "snapshot": existing.snapshot_json,
                "deduplicated": True,
            }

    cust_id = parse_uuid(payload.customerId, "customerId")
    tpl_id = parse_uuid(payload.templateId, "templateId")

    cust_repo = CustomerRepository(db, ctx.organization_id)
    tpl_repo = TemplateRepository(db, ctx.organization_id)
    org_repo = OrgRepository(db)

    cust = cust_repo.get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found in organization.")
    if cust.is_archived:
        raise HTTPException(status_code=400, detail="Archived customers cannot be selected for new invoices.")
    tpl = tpl_repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found in organization.")
    if tpl.is_archived:
        raise HTTPException(status_code=400, detail="Archived templates cannot be selected for new invoices.")
    if tpl.document_type not in {"gst_invoice", "non_gst_invoice", "retail_bill", "service_invoice"}:
        raise HTTPException(status_code=400, detail="This template is not compatible with invoice documents.")
    ver = tpl_repo.get_version(tpl.id, tpl.current_version)
    if not ver:
        raise HTTPException(status_code=404, detail="Template version not found.")

    biz = org_repo.get_business_profile(ctx.organization_id)
    settings_row = org_repo.get_org_settings(ctx.organization_id)
    is_gst = payload.isGst if payload.isGst is not None else (tpl.document_type != "non_gst_invoice")
    pos = (payload.placeOfSupply or cust.state or (biz.state if biz else "Gujarat")).strip()

    raw_items = [i.model_dump() for i in payload.items]
    _validate_org_line_products(db, ctx.organization_id, raw_items)
    _validate_tax_items(raw_items, is_gst)

    try:
        calc = calculate_document_taxes(
            is_gst=is_gst,
            business_state=biz.state if biz else "Gujarat",
            place_of_supply=pos,
            items=raw_items,
            document_discount=payload.documentDiscountAmount,
            round_off_enabled=bool(settings_row.round_off_enabled) if settings_row else True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = datetime.now(timezone.utc)
    inv_id = uuid.uuid4()
    issue_date = payload.issueDate or now.date().isoformat()
    inv_num = (
        allocate_document_number(db, ctx.organization_id, "invoice", issue_date)
        if payload.issueImmediately
        else f"DRAFT-{str(inv_id)[:8].upper()}"
    )
    terms_days = int(settings_row.default_payment_terms_days if settings_row and settings_row.default_payment_terms_days is not None else 15)
    due_date = payload.dueDate or (now.date() + timedelta(days=terms_days)).isoformat()

    raw_custom, resolved_custom = _prepare_custom_fields(
        db, ctx, ver.form_fields_json, ver.bindings_json, payload.customFields, calc
    )

    snapshot = _build_snapshot(
        biz=biz,
        settings_row=settings_row,
        cust=cust,
        issue_date=issue_date,
        due_or_valid_date=due_date,
        place_of_supply=pos,
        is_gst=is_gst,
        calc=calc,
        resolved_custom=resolved_custom,
        notes=payload.notes,
        template_version_num=tpl.current_version,
        payment_mode_override=payload.paymentMode,
        payment_terms_override=payload.paymentTerms,
    )

    status = "Issued" if payload.issueImmediately else "Draft"
    inv = Invoice(
        id=inv_id,
        organization_id=ctx.organization_id,
        customer_id=cust.id,
        template_id=tpl.id,
        template_version_id=ver.id,
        invoice_number=inv_num,
        status=status,
        is_gst=is_gst,
        issue_date=issue_date,
        due_date=due_date,
        place_of_supply=pos,
        subtotal=Decimal(str(calc["subtotal"])),
        discount_total=Decimal(str(calc["totalDiscount"])),
        taxable_total=Decimal(str(calc["taxableTotal"])),
        cgst_total=Decimal(str(calc["cgstTotal"])),
        sgst_total=Decimal(str(calc["sgstTotal"])),
        igst_total=Decimal(str(calc["igstTotal"])),
        tax_total=Decimal(str(calc["totalTax"])),
        round_off=Decimal(str(calc["roundOff"])),
        grand_total=Decimal(str(calc["grandTotal"])),
        amount_paid=Decimal("0.00"),
        amount_in_words=calc["amountInWords"],
        custom_fields_json=raw_custom,
        snapshot_json=snapshot,
        notes=payload.notes,
        created_by=ctx.user.id,
        issued_at=now if payload.issueImmediately else None,
    )
    db.add(inv)
    db.flush()

    inv_items, inv_breakdowns = _build_invoice_children(inv.id, calc)
    for item in inv_items:
        db.add(item)
    for tb in inv_breakdowns:
        db.add(tb)

    audit_meta: dict[str, Any] = {"invoiceNumber": inv_num, "grandTotal": calc["grandTotal"]}
    if clean_key:
        audit_meta["idempotencyKey"] = clean_key

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="invoice.issued" if payload.issueImmediately else "invoice.draft_created",
        entity_type="invoice",
        entity_id=inv.id,
        metadata=audit_meta,
    )
    db.commit()
    return {
        "id": str(inv.id),
        "invoiceNumber": inv.invoice_number,
        "status": inv.status,
        "grandTotal": float(inv.grand_total),
        "customFields": raw_custom,
        "snapshot": snapshot,
    }


def get_invoice(db: Session, ctx: OrgContext, inv_id: uuid.UUID) -> dict:
    inv_repo = InvoiceRepository(db, ctx.organization_id)
    inv = inv_repo.get_by_id(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    tpl_repo = TemplateRepository(db, ctx.organization_id)
    ver = tpl_repo.get_version_by_id(inv.template_version_id)
    file_repo = DocumentFileRepository(db, ctx.organization_id)
    files = file_repo.list_for_document(inv.id)
    payment_rows = inv_repo.list_payments(inv.id)
    source_quo_number = None
    if inv.source_quotation_id:
        src_q = QuotationRepository(db, ctx.organization_id).get_by_id(inv.source_quotation_id)
        if src_q:
            source_quo_number = src_q.quotation_number
    snapshot = inv.snapshot_json or {}
    meta = snapshot.get("meta") or {}
    totals = snapshot.get("totals") or {}
    pay_metrics = compute_invoice_payment_metrics(inv)

    return {
        "id": str(inv.id),
        "invoiceNumber": inv.invoice_number,
        "customerId": str(inv.customer_id),
        "templateId": str(inv.template_id),
        "templateVersionId": str(inv.template_version_id),
        "status": inv.status,
        "isGst": bool(inv.is_gst),
        "issueDate": inv.issue_date,
        "dueDate": inv.due_date,
        "placeOfSupply": inv.place_of_supply,
        "subtotal": float(inv.subtotal),
        "discountTotal": float(inv.discount_total),
        "documentDiscountAmount": float(totals.get("documentDiscountAmount") or 0),
        "taxableTotal": float(inv.taxable_total),
        "cgstTotal": float(inv.cgst_total),
        "sgstTotal": float(inv.sgst_total),
        "igstTotal": float(inv.igst_total),
        "taxTotal": float(inv.tax_total),
        "roundOff": float(inv.round_off),
        "grandTotal": float(inv.grand_total),
        "amountPaid": float(inv.amount_paid),
        **pay_metrics,
        "amountInWords": inv.amount_in_words or "",
        "notes": inv.notes or "",
        "paymentTerms": meta.get("paymentTerms") or "",
        "paymentMode": meta.get("paymentMode") or "",
        "sourceQuotationId": str(inv.source_quotation_id) if inv.source_quotation_id else None,
        "sourceQuotationNumber": source_quo_number or meta.get("convertedFromQuotation") or None,
        "customFields": inv.custom_fields_json or {},
        "snapshot": inv.snapshot_json,
        "payments": [_serialize_payment(p, rec_n, rev_n) for p, rec_n, rev_n in payment_rows],
        "templateVersion": (
            {
                "paperConfig": ver.paper_config_json,
                "formFields": ver.form_fields_json,
                "documentElements": ver.document_elements_json,
                "bindings": ver.bindings_json,
                "styling": ver.styling_json,
            }
            if ver
            else None
        ),
        "files": [
            {
                "id": str(f.id),
                "fileName": f.file_name,
                "sizeBytes": f.size_bytes,
                "createdAt": f.created_at.isoformat(),
            }
            for f in files
        ],
        "issuedAt": inv.issued_at.isoformat() if inv.issued_at else None,
        "createdAt": inv.created_at.isoformat(),
    }


def update_invoice(db: Session, ctx: OrgContext, inv_id: uuid.UUID, payload: InvoiceUpdateRequest) -> dict:
    inv_repo = InvoiceRepository(db, ctx.organization_id)
    inv = inv_repo.get_by_id_for_update(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status != "Draft":
        raise HTTPException(
            status_code=409,
            detail="Issued financial invoices are immutable and cannot be edited. Cancel and re-issue if corrections are needed.",
        )

    cust_id = parse_uuid(payload.customerId, "customerId") if payload.customerId else inv.customer_id
    tpl_id = parse_uuid(payload.templateId, "templateId") if payload.templateId else inv.template_id

    cust = CustomerRepository(db, ctx.organization_id).get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found in organization.")
    if payload.customerId and cust.is_archived:
        raise HTTPException(status_code=400, detail="Archived customers cannot be selected.")
    tpl_repo = TemplateRepository(db, ctx.organization_id)
    tpl = tpl_repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found in organization.")
    if payload.templateId and tpl.is_archived:
        raise HTTPException(status_code=400, detail="Archived templates cannot be selected.")
    if tpl.document_type not in {"gst_invoice", "non_gst_invoice", "retail_bill", "service_invoice"}:
        raise HTTPException(status_code=400, detail="This template is not compatible with invoice documents.")
    ver = tpl_repo.get_version(tpl.id, tpl.current_version)
    if not ver:
        raise HTTPException(status_code=404, detail="Template version not found.")

    existing_snapshot = inv.snapshot_json or {}
    target_items = [i.model_dump() for i in payload.items] if payload.items is not None else (existing_snapshot.get("items") or [])
    if not target_items:
        raise HTTPException(status_code=400, detail="At least 1 line item is required.")

    org_repo = OrgRepository(db)
    biz = org_repo.get_business_profile(ctx.organization_id)
    settings_row = org_repo.get_org_settings(ctx.organization_id)

    is_gst = payload.isGst if payload.isGst is not None else bool(inv.is_gst)
    pos = (payload.placeOfSupply or inv.place_of_supply or cust.state or (biz.state if biz else "Gujarat")).strip()
    doc_discount = (
        payload.documentDiscountAmount
        if payload.documentDiscountAmount is not None
        else Decimal(str((existing_snapshot.get("totals") or {}).get("documentDiscountAmount", 0)))
    )

    _validate_org_line_products(db, ctx.organization_id, target_items)
    _validate_tax_items(target_items, is_gst)

    try:
        calc = calculate_document_taxes(
            is_gst=is_gst,
            business_state=biz.state if biz else "Gujarat",
            place_of_supply=pos,
            items=target_items,
            document_discount=doc_discount,
            round_off_enabled=bool(settings_row.round_off_enabled) if settings_row else True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    raw_input = payload.customFields if payload.customFields is not None else (inv.custom_fields_json or {})
    raw_custom, resolved_custom = _prepare_custom_fields(
        db, ctx, ver.form_fields_json, ver.bindings_json, raw_input, calc
    )

    issue_date = payload.issueDate or inv.issue_date
    due_date = payload.dueDate or inv.due_date or issue_date
    notes = payload.notes if payload.notes is not None else (inv.notes or "")
    existing_meta = existing_snapshot.get("meta") or {}
    now = datetime.now(timezone.utc)
    inv_num = (
        allocate_document_number(db, ctx.organization_id, "invoice", issue_date)
        if payload.issueImmediately
        else inv.invoice_number
    )
    status = "Issued" if payload.issueImmediately else "Draft"

    snapshot = _build_snapshot(
        biz=biz,
        settings_row=settings_row,
        cust=cust,
        issue_date=issue_date,
        due_or_valid_date=due_date,
        place_of_supply=pos,
        is_gst=is_gst,
        calc=calc,
        resolved_custom=resolved_custom,
        notes=notes,
        template_version_num=tpl.current_version,
        payment_mode_override=payload.paymentMode if payload.paymentMode is not None else existing_meta.get("paymentMode"),
        payment_terms_override=payload.paymentTerms if payload.paymentTerms is not None else existing_meta.get("paymentTerms"),
    )

    inv.customer_id = cust.id
    inv.template_id = tpl.id
    inv.template_version_id = ver.id
    inv.invoice_number = inv_num
    inv.status = status
    inv.is_gst = is_gst
    inv.issue_date = issue_date
    inv.due_date = due_date
    inv.place_of_supply = pos
    inv.subtotal = Decimal(str(calc["subtotal"]))
    inv.discount_total = Decimal(str(calc["totalDiscount"]))
    inv.taxable_total = Decimal(str(calc["taxableTotal"]))
    inv.cgst_total = Decimal(str(calc["cgstTotal"]))
    inv.sgst_total = Decimal(str(calc["sgstTotal"]))
    inv.igst_total = Decimal(str(calc["igstTotal"]))
    inv.tax_total = Decimal(str(calc["totalTax"]))
    inv.round_off = Decimal(str(calc["roundOff"]))
    inv.grand_total = Decimal(str(calc["grandTotal"]))
    inv.amount_in_words = calc["amountInWords"]
    inv.custom_fields_json = raw_custom
    inv.snapshot_json = snapshot
    inv.notes = notes
    if payload.issueImmediately:
        inv.issued_at = now

    inv_items, inv_breakdowns = _build_invoice_children(inv.id, calc)
    inv_repo.replace_items_and_breakdowns(inv.id, inv_items, inv_breakdowns)

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="invoice.issued" if payload.issueImmediately else "invoice.draft_updated",
        entity_type="invoice",
        entity_id=inv.id,
        metadata={"invoiceNumber": inv_num, "grandTotal": calc["grandTotal"]},
    )
    db.commit()
    return {
        "id": str(inv.id),
        "invoiceNumber": inv.invoice_number,
        "status": inv.status,
        "grandTotal": float(inv.grand_total),
        "customFields": raw_custom,
        "snapshot": snapshot,
    }


def delete_invoice_draft(db: Session, ctx: OrgContext, inv_id: uuid.UUID) -> dict:
    inv = InvoiceRepository(db, ctx.organization_id).get_by_id_for_update(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status != "Draft":
        raise HTTPException(
            status_code=409,
            detail="Only Draft invoices can be deleted. Issued invoices are immutable and can only be cancelled.",
        )

    inv_num = inv.invoice_number
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="invoice.draft_deleted",
        entity_type="invoice",
        entity_id=inv.id,
        metadata={"invoiceNumber": inv_num},
    )
    db.delete(inv)
    db.commit()
    return {"deleted": True, "id": str(inv_id), "invoiceNumber": inv_num}


def issue_invoice(db: Session, ctx: OrgContext, inv_id: uuid.UUID) -> dict:
    inv = InvoiceRepository(db, ctx.organization_id).get_by_id_for_update(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status != "Draft":
        raise HTTPException(status_code=409, detail="Only Draft invoices can be issued")

    now = datetime.now(timezone.utc)
    official_num = allocate_document_number(db, ctx.organization_id, "invoice", inv.issue_date)
    inv.invoice_number = official_num
    inv.status = "Issued"
    inv.issued_at = now

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="invoice.issued",
        entity_type="invoice",
        entity_id=inv.id,
        metadata={"invoiceNumber": official_num},
    )
    db.commit()
    return {
        "id": str(inv.id),
        "invoiceNumber": official_num,
        "status": "Issued",
        "issuedAt": now.isoformat(),
    }


def cancel_invoice(db: Session, ctx: OrgContext, inv_id: uuid.UUID) -> dict:
    inv = InvoiceRepository(db, ctx.organization_id).get_by_id(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status == "Cancelled":
        raise HTTPException(status_code=409, detail="Invoice is already cancelled.")

    inv.status = "Cancelled"
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="invoice.cancelled",
        entity_type="invoice",
        entity_id=inv.id,
        metadata={"invoiceNumber": inv.invoice_number},
    )
    db.commit()
    return {"id": str(inv.id), "status": "Cancelled"}


def list_invoice_payments(db: Session, ctx: OrgContext, inv_id: uuid.UUID) -> dict:
    inv_repo = InvoiceRepository(db, ctx.organization_id)
    inv = inv_repo.get_by_id(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    rows = inv_repo.list_payments(inv.id)
    metrics = compute_invoice_payment_metrics(inv)
    return {
        "invoiceId": str(inv.id),
        "invoiceNumber": inv.invoice_number,
        "status": inv.status,
        "grandTotal": float(q2(inv.grand_total)),
        "amountPaid": float(q2(inv.amount_paid)),
        **metrics,
        "items": [_serialize_payment(p, rec_n, rev_n) for p, rec_n, rev_n in rows],
    }


def record_invoice_payment(
    db: Session,
    ctx: OrgContext,
    inv_id: uuid.UUID,
    payload: PaymentCreateRequest,
) -> dict:
    inv_repo = InvoiceRepository(db, ctx.organization_id)
    inv = inv_repo.get_by_id_for_update(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status in ("Draft", "Cancelled"):
        raise HTTPException(status_code=409, detail="Cannot record payment on Draft or Cancelled invoices.")

    add_amt = q2(payload.amount)
    if add_amt <= Decimal("0.00"):
        raise HTTPException(status_code=400, detail="Payment amount must be greater than 0.")

    grand_total = q2(inv.grand_total)
    current_paid = q2(inv.amount_paid)
    remaining = q2(grand_total - current_paid)
    if remaining <= Decimal("0.00"):
        raise HTTPException(status_code=409, detail="Invoice is already fully paid.")
    if add_amt > remaining:
        raise HTTPException(
            status_code=400,
            detail=f"Payment amount ({add_amt}) exceeds remaining balance ({remaining}). Overpayments are not allowed.",
        )

    today_iso = datetime.now(timezone.utc).date().isoformat()
    pay_date = (payload.paymentDate or "").strip()[:10] or today_iso
    try:
        date.fromisoformat(pay_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="paymentDate must be a valid YYYY-MM-DD date.") from exc

    method = (payload.paymentMethod or "Bank Transfer").strip()[:48] or "Bank Transfer"
    ref_num = (payload.referenceNumber or "").strip()[:128] or None
    notes = (payload.notes or "").strip()[:1000] or None

    payment = InvoicePayment(
        organization_id=ctx.organization_id,
        invoice_id=inv.id,
        payment_date=pay_date,
        amount=add_amt,
        payment_method=method,
        reference_number=ref_num,
        notes=notes,
        status="Posted",
        recorded_by=ctx.user.id,
    )
    db.add(payment)
    db.flush()

    summed_paid = q2(inv_repo.sum_posted_payments(inv.id))
    new_paid = min(grand_total, summed_paid)
    new_status = "Paid" if new_paid >= grand_total else ("Partially Paid" if new_paid > Decimal("0.00") else "Issued")
    inv.amount_paid = new_paid
    inv.status = new_status

    metrics = compute_invoice_payment_metrics(inv, today_iso)
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="invoice.payment_recorded",
        entity_type="invoice",
        entity_id=inv.id,
        metadata={
            "paymentId": str(payment.id),
            "invoiceNumber": inv.invoice_number,
            "amount": float(add_amt),
            "paymentDate": pay_date,
            "paymentMethod": method,
            "referenceNumber": ref_num,
            "amountPaid": float(new_paid),
            "outstandingBalance": metrics["outstandingBalance"],
            "status": new_status,
        },
    )
    db.commit()
    db.refresh(payment)
    return {
        "id": str(inv.id),
        "amountPaid": float(new_paid),
        "status": new_status,
        **metrics,
        "payment": _serialize_payment(payment, ctx.user.full_name, None),
    }


def reverse_invoice_payment(
    db: Session,
    ctx: OrgContext,
    inv_id: uuid.UUID,
    payment_id: uuid.UUID,
    payload: PaymentReverseRequest | None = None,
) -> dict:
    inv_repo = InvoiceRepository(db, ctx.organization_id)
    inv = inv_repo.get_by_id_for_update(inv_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")

    payment = inv_repo.get_payment_by_id_for_update(inv.id, payment_id)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment record not found for this invoice.")
    if payment.status == "Reversed":
        raise HTTPException(status_code=409, detail="This payment has already been reversed.")

    now = datetime.now(timezone.utc)
    clean_reason = (payload.reason or "").strip()[:500] if payload and payload.reason else None

    payment.status = "Reversed"
    payment.reversed_at = now
    payment.reversed_by = ctx.user.id
    payment.reversal_reason = clean_reason or "Payment reversed by authorized user"
    db.flush()

    grand_total = q2(inv.grand_total)
    new_paid = max(Decimal("0.00"), min(grand_total, q2(inv_repo.sum_posted_payments(inv.id))))
    inv.amount_paid = new_paid
    if inv.status != "Cancelled":
        if new_paid >= grand_total:
            inv.status = "Paid"
        elif new_paid > Decimal("0.00"):
            inv.status = "Partially Paid"
        else:
            inv.status = "Issued"

    metrics = compute_invoice_payment_metrics(inv)
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="invoice.payment_reversed",
        entity_type="invoice",
        entity_id=inv.id,
        metadata={
            "paymentId": str(payment.id),
            "invoiceNumber": inv.invoice_number,
            "reversedAmount": float(q2(payment.amount)),
            "reason": payment.reversal_reason,
            "amountPaid": float(new_paid),
            "outstandingBalance": metrics["outstandingBalance"],
            "status": inv.status,
        },
    )
    db.commit()
    db.refresh(payment)
    return {
        "id": str(inv.id),
        "amountPaid": float(new_paid),
        "status": inv.status,
        **metrics,
        "payment": _serialize_payment(payment, None, ctx.user.full_name),
    }


def list_quotations(
    db: Session,
    ctx: OrgContext,
    *,
    status: str = "",
    search: str = "",
    customer_id: uuid.UUID | None = None,
    date_from: str = "",
    date_to: str = "",
    expiry_filter: str = "",
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    safe_page = max(1, int(page or 1))
    safe_size = max(1, min(100, int(page_size or 50)))
    rows, total = QuotationRepository(db, ctx.organization_id).list_quotations_paginated(
        status=status,
        search=search,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        expiry_filter=expiry_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=safe_page,
        page_size=safe_size,
    )
    total_pages = max(1, math.ceil(total / safe_size)) if total > 0 else 1
    return {
        "items": [
            {
                "id": str(q.id),
                "quotationNumber": q.quotation_number,
                "customerId": str(q.customer_id),
                "customerName": cust.business_name or cust.customer_name,
                "templateId": str(q.template_id),
                "status": q.status,
                "isGst": bool(q.is_gst),
                "issueDate": q.issue_date,
                "validUntil": q.valid_until,
                "grandTotal": float(q.grand_total),
                "convertedInvoiceId": str(q.converted_invoice_id) if q.converted_invoice_id else None,
                "convertedInvoiceNumber": inv_num,
                "followUpDate": q.follow_up_date,
                "followUpNotes": q.follow_up_notes,
                "lastFollowUpAt": q.last_follow_up_at.isoformat() if q.last_follow_up_at else None,
                "followUpCount": int(q.follow_up_count or 0),
                "customerResponseStatus": q.customer_response_status,
                "lastCustomerResponseAt": q.last_customer_response_at.isoformat() if q.last_customer_response_at else None,
                "createdByName": creator_name or "System",
                "createdAt": q.created_at.isoformat(),
                **compute_quotation_flags(q),
            }
            for q, cust, creator_name, inv_num in rows
        ],
        "total": total,
        "page": safe_page,
        "pageSize": safe_size,
        "totalPages": total_pages,
    }


def create_quotation(
    db: Session,
    ctx: OrgContext,
    payload: QuotationCreateRequest,
    *,
    idempotency_key: str | None = None,
) -> dict:
    if not payload.items and not payload.bodyContent.strip():
        raise HTTPException(status_code=400, detail="Add at least one line item or quotation body content.")

    clean_key, existing_id = _acquire_idempotency_lock_and_check(
        db,
        ctx.organization_id,
        "quotation",
        idempotency_key or payload.clientRequestId,
    )
    if existing_id:
        existing = QuotationRepository(db, ctx.organization_id).get_by_id(existing_id)
        if existing:
            return {
                "id": str(existing.id),
                "quotationNumber": existing.quotation_number,
                "status": existing.status,
                "grandTotal": float(existing.grand_total),
                "customFields": existing.custom_fields_json or {},
                "snapshot": existing.snapshot_json,
                "deduplicated": True,
            }

    cust_id = parse_uuid(payload.customerId, "customerId")
    tpl_id = parse_uuid(payload.templateId, "templateId")

    cust = CustomerRepository(db, ctx.organization_id).get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found.")
    if cust.is_archived:
        raise HTTPException(status_code=400, detail="Archived customers cannot be selected for new quotations.")
    tpl_repo = TemplateRepository(db, ctx.organization_id)
    tpl = tpl_repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found.")
    if tpl.is_archived:
        raise HTTPException(status_code=400, detail="Archived templates cannot be selected for new quotations.")
    if tpl.document_type != "quotation":
        raise HTTPException(status_code=400, detail="Only quotation templates can be used to create quotations.")
    ver = tpl_repo.get_version(tpl.id, tpl.current_version)
    if not ver:
        raise HTTPException(status_code=404, detail="Template version not found.")

    org_repo = OrgRepository(db)
    biz = org_repo.get_business_profile(ctx.organization_id)
    settings_row = org_repo.get_org_settings(ctx.organization_id)

    is_gst = payload.isGst if payload.isGst is not None else (tpl.document_type != "non_gst_invoice")
    pos = (payload.placeOfSupply or cust.state or (biz.state if biz else "Gujarat")).strip()

    raw_q_items = [i.model_dump() for i in payload.items]
    _validate_org_line_products(db, ctx.organization_id, raw_q_items)
    _validate_tax_items(raw_q_items, is_gst)

    try:
        calc = calculate_document_taxes(
            is_gst=is_gst,
            business_state=biz.state if biz else "Gujarat",
            place_of_supply=pos,
            items=raw_q_items,
            document_discount=payload.documentDiscountAmount,
            round_off_enabled=bool(settings_row.round_off_enabled) if settings_row else True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = datetime.now(timezone.utc)
    issue_date = payload.issueDate or now.date().isoformat()
    valid_until = payload.validUntil or (now.date() + timedelta(days=15)).isoformat()
    status = payload.status if payload.status in {"Draft", "Sent", "Accepted", "Rejected", "Expired"} else "Draft"
    quotation_number = allocate_document_number(db, ctx.organization_id, "quotation", issue_date)

    raw_custom, resolved_custom = _prepare_custom_fields(
        db, ctx, ver.form_fields_json, ver.bindings_json, payload.customFields, calc
    )

    snapshot = _build_snapshot(
        biz=biz,
        settings_row=settings_row,
        cust=cust,
        issue_date=issue_date,
        due_or_valid_date=valid_until,
        place_of_supply=pos,
        is_gst=is_gst,
        calc=calc,
        resolved_custom=resolved_custom,
        notes=payload.notes,
        body_content=payload.bodyContent,
        template_version_num=tpl.current_version,
        is_quotation=True,
        payment_mode_override=payload.paymentMode,
        payment_terms_override=payload.paymentTerms,
    )

    quo = Quotation(
        organization_id=ctx.organization_id,
        customer_id=cust.id,
        template_id=tpl.id,
        template_version_id=ver.id,
        quotation_number=quotation_number,
        status=status,
        is_gst=is_gst,
        issue_date=issue_date,
        valid_until=valid_until,
        place_of_supply=pos,
        subtotal=Decimal(str(calc["subtotal"])),
        discount_total=Decimal(str(calc["totalDiscount"])),
        taxable_total=Decimal(str(calc["taxableTotal"])),
        cgst_total=Decimal(str(calc["cgstTotal"])),
        sgst_total=Decimal(str(calc["sgstTotal"])),
        igst_total=Decimal(str(calc["igstTotal"])),
        tax_total=Decimal(str(calc["totalTax"])),
        round_off=Decimal(str(calc["roundOff"])),
        grand_total=Decimal(str(calc["grandTotal"])),
        amount_in_words=calc["amountInWords"],
        custom_fields_json=raw_custom,
        snapshot_json=snapshot,
        created_by=ctx.user.id,
    )
    apply_status_timestamp(quo, status, now)
    db.add(quo)
    db.flush()

    for it in calc["items"]:
        db.add(
            QuotationItem(
                quotation_id=quo.id,
                product_id=_optional_uuid(it.get("productId")),
                name=it["name"],
                code=it.get("code") or "",
                hsn_sac=it.get("hsnSac") or "",
                unit=it.get("unit") or "Nos",
                quantity=Decimal(str(it["quantity"])),
                unit_price=Decimal(str(it["unitPrice"])),
                discount_percent=Decimal(str(it["discountPercent"])),
                discount_amount=Decimal(str(it["discountAmount"])),
                taxable_value=Decimal(str(it["taxableValue"])),
                gst_rate=Decimal(str(it["gstRate"])),
                cgst_amount=Decimal(str(it["cgstAmount"])),
                sgst_amount=Decimal(str(it["sgstAmount"])),
                igst_amount=Decimal(str(it["igstAmount"])),
                total_tax=Decimal(str(it["totalTax"])),
                line_total=Decimal(str(it["lineTotal"])),
                tax_inclusive=bool(it.get("taxInclusive", False)),
            )
        )

    audit_meta: dict[str, Any] = {"quotationNumber": quotation_number, "grandTotal": calc["grandTotal"]}
    if clean_key:
        audit_meta["idempotencyKey"] = clean_key

    record_quotation_history(
        db,
        organization_id=ctx.organization_id,
        quotation_id=quo.id,
        event_type="created",
        from_status=None,
        to_status=status,
        changed_by_type="user",
        changed_by_user_id=ctx.user.id,
        actor_name=ctx.user.full_name,
        reason=f"Created quotation {quotation_number} as {status}",
        metadata={"quotationNumber": quotation_number, "grandTotal": calc["grandTotal"]},
    )

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="quotation.created",
        entity_type="quotation",
        entity_id=quo.id,
        metadata=audit_meta,
    )
    db.commit()
    return {
        "id": str(quo.id),
        "quotationNumber": quo.quotation_number,
        "status": quo.status,
        "grandTotal": float(quo.grand_total),
        "customFields": raw_custom,
        "snapshot": snapshot,
    }


def get_quotation(db: Session, ctx: OrgContext, quo_id: uuid.UUID) -> dict:
    quo = QuotationRepository(db, ctx.organization_id).get_by_id(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")
    ver = TemplateRepository(db, ctx.organization_id).get_version_by_id(quo.template_version_id)
    converted_invoice_number = None
    if quo.converted_invoice_id:
        inv_obj = InvoiceRepository(db, ctx.organization_id).get_by_id(quo.converted_invoice_id)
        if inv_obj:
            converted_invoice_number = inv_obj.invoice_number
    snapshot = quo.snapshot_json or {}
    meta = snapshot.get("meta") or {}
    totals = snapshot.get("totals") or {}

    return {
        "id": str(quo.id),
        "quotationNumber": quo.quotation_number,
        "customerId": str(quo.customer_id),
        "templateId": str(quo.template_id),
        "templateVersionId": str(quo.template_version_id),
        "status": quo.status,
        "isGst": bool(quo.is_gst),
        "issueDate": quo.issue_date,
        "validUntil": quo.valid_until,
        "placeOfSupply": quo.place_of_supply,
        "subtotal": float(quo.subtotal),
        "discountTotal": float(quo.discount_total),
        "documentDiscountAmount": float(totals.get("documentDiscountAmount") or 0),
        "taxableTotal": float(quo.taxable_total),
        "cgstTotal": float(quo.cgst_total),
        "sgstTotal": float(quo.sgst_total),
        "igstTotal": float(quo.igst_total),
        "taxTotal": float(quo.tax_total),
        "roundOff": float(quo.round_off),
        "grandTotal": float(quo.grand_total),
        "amountInWords": quo.amount_in_words or "",
        "notes": meta.get("termsAndConditions") or "",
        "bodyContent": meta.get("bodyContent") or "",
        "paymentTerms": meta.get("paymentTerms") or "",
        "paymentMode": meta.get("paymentMode") or "",
        "customFields": quo.custom_fields_json or {},
        "convertedInvoiceId": str(quo.converted_invoice_id) if quo.converted_invoice_id else None,
        "convertedInvoiceNumber": converted_invoice_number,
        "sentAt": quo.sent_at.isoformat() if quo.sent_at else None,
        "acceptedAt": quo.accepted_at.isoformat() if quo.accepted_at else None,
        "rejectedAt": quo.rejected_at.isoformat() if quo.rejected_at else None,
        "expiredAt": quo.expired_at.isoformat() if quo.expired_at else None,
        "cancelledAt": quo.cancelled_at.isoformat() if quo.cancelled_at else None,
        "convertedAt": quo.converted_at.isoformat() if quo.converted_at else None,
        "cancellationReason": quo.cancellation_reason,
        "followUpDate": quo.follow_up_date,
        "followUpNotes": quo.follow_up_notes,
        "lastFollowUpAt": quo.last_follow_up_at.isoformat() if quo.last_follow_up_at else None,
        "followUpCount": int(quo.follow_up_count or 0),
        "customerResponseStatus": quo.customer_response_status,
        "lastCustomerResponseAt": quo.last_customer_response_at.isoformat() if quo.last_customer_response_at else None,
        **compute_quotation_flags(quo),
        "snapshot": snapshot,
        "createdAt": quo.created_at.isoformat(),
        "templateVersion": (
            {
                "paperConfig": ver.paper_config_json,
                "formFields": ver.form_fields_json,
                "documentElements": ver.document_elements_json,
                "bindings": ver.bindings_json,
                "styling": ver.styling_json,
            }
            if ver
            else None
        ),
    }


def update_quotation(db: Session, ctx: OrgContext, quo_id: uuid.UUID, payload: QuotationUpdateRequest) -> dict:
    q_repo = QuotationRepository(db, ctx.organization_id)
    quo = q_repo.get_by_id_for_update(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")
    if quo.status != "Draft" or quo.converted_invoice_id is not None:
        raise HTTPException(status_code=409, detail="Only Draft quotations can be edited.")

    cust_id = parse_uuid(payload.customerId, "customerId") if payload.customerId else quo.customer_id
    tpl_id = parse_uuid(payload.templateId, "templateId") if payload.templateId else quo.template_id

    cust = CustomerRepository(db, ctx.organization_id).get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found.")
    if payload.customerId and cust.is_archived:
        raise HTTPException(status_code=400, detail="Archived customers cannot be selected.")
    tpl_repo = TemplateRepository(db, ctx.organization_id)
    tpl = tpl_repo.get_by_id(tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found.")
    if payload.templateId and tpl.is_archived:
        raise HTTPException(status_code=400, detail="Archived templates cannot be selected.")
    if tpl.document_type != "quotation":
        raise HTTPException(status_code=400, detail="Only quotation templates can be used to edit quotations.")
    ver = tpl_repo.get_version(tpl.id, tpl.current_version)
    if not ver:
        raise HTTPException(status_code=404, detail="Template version not found.")

    existing_snapshot = quo.snapshot_json or {}
    existing_meta = existing_snapshot.get("meta") or {}
    target_items = [i.model_dump() for i in payload.items] if payload.items is not None else (existing_snapshot.get("items") or [])
    target_body_content = payload.bodyContent if payload.bodyContent is not None else (existing_meta.get("bodyContent") or "")
    if not target_items and not target_body_content.strip():
        raise HTTPException(status_code=400, detail="Add at least one line item or quotation body content.")

    org_repo = OrgRepository(db)
    biz = org_repo.get_business_profile(ctx.organization_id)
    settings_row = org_repo.get_org_settings(ctx.organization_id)

    is_gst = payload.isGst if payload.isGst is not None else bool(quo.is_gst)
    pos = (payload.placeOfSupply or quo.place_of_supply or cust.state or (biz.state if biz else "Gujarat")).strip()
    doc_discount = (
        payload.documentDiscountAmount
        if payload.documentDiscountAmount is not None
        else Decimal(str((existing_snapshot.get("totals") or {}).get("documentDiscountAmount", 0)))
    )
    if not target_items and doc_discount != 0:
        raise HTTPException(status_code=400, detail="A quotation without line items cannot have a document discount.")

    _validate_org_line_products(db, ctx.organization_id, target_items)
    _validate_tax_items(target_items, is_gst)

    try:
        calc = calculate_document_taxes(
            is_gst=is_gst,
            business_state=biz.state if biz else "Gujarat",
            place_of_supply=pos,
            items=target_items,
            document_discount=doc_discount,
            round_off_enabled=bool(settings_row.round_off_enabled) if settings_row else True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    raw_input = payload.customFields if payload.customFields is not None else (quo.custom_fields_json or {})
    raw_custom, resolved_custom = _prepare_custom_fields(
        db, ctx, ver.form_fields_json, ver.bindings_json, raw_input, calc
    )

    issue_date = payload.issueDate or quo.issue_date
    valid_until = payload.validUntil or quo.valid_until or issue_date
    notes = payload.notes if payload.notes is not None else (existing_meta.get("termsAndConditions") or "")
    status = payload.status if payload.status in {"Draft", "Sent", "Accepted", "Rejected", "Expired"} else quo.status

    snapshot = _build_snapshot(
        biz=biz,
        settings_row=settings_row,
        cust=cust,
        issue_date=issue_date,
        due_or_valid_date=valid_until,
        place_of_supply=pos,
        is_gst=is_gst,
        calc=calc,
        resolved_custom=resolved_custom,
        notes=notes,
        body_content=target_body_content,
        template_version_num=tpl.current_version,
        is_quotation=True,
        payment_mode_override=payload.paymentMode if payload.paymentMode is not None else existing_meta.get("paymentMode"),
        payment_terms_override=payload.paymentTerms if payload.paymentTerms is not None else existing_meta.get("paymentTerms"),
    )

    quo.customer_id = cust.id
    quo.template_id = tpl.id
    quo.template_version_id = ver.id
    prev_status = quo.status
    quo.status = status
    if status != prev_status:
        apply_status_timestamp(quo, status, datetime.now(timezone.utc))
    quo.is_gst = is_gst
    quo.issue_date = issue_date
    quo.valid_until = valid_until
    quo.place_of_supply = pos
    quo.subtotal = Decimal(str(calc["subtotal"]))
    quo.discount_total = Decimal(str(calc["totalDiscount"]))
    quo.taxable_total = Decimal(str(calc["taxableTotal"]))
    quo.cgst_total = Decimal(str(calc["cgstTotal"]))
    quo.sgst_total = Decimal(str(calc["sgstTotal"]))
    quo.igst_total = Decimal(str(calc["igstTotal"]))
    quo.tax_total = Decimal(str(calc["totalTax"]))
    quo.round_off = Decimal(str(calc["roundOff"]))
    quo.grand_total = Decimal(str(calc["grandTotal"]))
    quo.amount_in_words = calc["amountInWords"]
    quo.custom_fields_json = raw_custom
    quo.snapshot_json = snapshot

    new_items = [
        QuotationItem(
            quotation_id=quo.id,
            product_id=_optional_uuid(it.get("productId")),
            name=it["name"],
            code=it.get("code") or "",
            hsn_sac=it.get("hsnSac") or "",
            unit=it.get("unit") or "Nos",
            quantity=Decimal(str(it["quantity"])),
            unit_price=Decimal(str(it["unitPrice"])),
            discount_percent=Decimal(str(it["discountPercent"])),
            discount_amount=Decimal(str(it["discountAmount"])),
            taxable_value=Decimal(str(it["taxableValue"])),
            gst_rate=Decimal(str(it["gstRate"])),
            cgst_amount=Decimal(str(it["cgstAmount"])),
            sgst_amount=Decimal(str(it["sgstAmount"])),
            igst_amount=Decimal(str(it["igstAmount"])),
            total_tax=Decimal(str(it["totalTax"])),
            line_total=Decimal(str(it["lineTotal"])),
            tax_inclusive=bool(it.get("taxInclusive", False)),
        )
        for it in calc["items"]
    ]
    q_repo.replace_items(quo.id, new_items)

    if status != prev_status:
        record_quotation_history(
            db,
            organization_id=ctx.organization_id,
            quotation_id=quo.id,
            event_type="status_changed",
            from_status=prev_status,
            to_status=status,
            changed_by_type="user",
            changed_by_user_id=ctx.user.id,
            actor_name=ctx.user.full_name,
            reason=f"Updated draft and moved to {status}",
            metadata={"quotationNumber": quo.quotation_number},
        )

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="quotation.updated",
        entity_type="quotation",
        entity_id=quo.id,
        metadata={"quotationNumber": quo.quotation_number, "status": status, "grandTotal": calc["grandTotal"]},
    )
    db.commit()
    return {
        "id": str(quo.id),
        "quotationNumber": quo.quotation_number,
        "status": quo.status,
        "grandTotal": float(quo.grand_total),
        "customFields": raw_custom,
        "snapshot": snapshot,
    }


def delete_quotation_draft(db: Session, ctx: OrgContext, quo_id: uuid.UUID) -> dict:
    quo = QuotationRepository(db, ctx.organization_id).get_by_id_for_update(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")
    if quo.status != "Draft" or quo.converted_invoice_id is not None:
        raise HTTPException(status_code=409, detail="Only Draft quotations can be deleted.")

    q_num = quo.quotation_number
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="quotation.draft_deleted",
        entity_type="quotation",
        entity_id=quo.id,
        metadata={"quotationNumber": q_num},
    )
    db.delete(quo)
    db.commit()
    return {"deleted": True, "id": str(quo_id), "quotationNumber": q_num}


def issue_quotation(db: Session, ctx: OrgContext, quo_id: uuid.UUID, payload: QuotationIssueRequest) -> dict:
    return transition_quotation_status(
        db,
        ctx,
        quo_id,
        target_status=payload.status,
        reason=payload.reason,
    )


def convert_quotation_to_invoice(db: Session, ctx: OrgContext, quo_id: uuid.UUID) -> dict:
    q_repo = QuotationRepository(db, ctx.organization_id)
    quo = q_repo.get_by_id_for_update(quo_id)
    if not quo:
        raise HTTPException(status_code=404, detail="Quotation not found.")
    if quo.status != "Accepted":
        raise HTTPException(status_code=409, detail="Only Accepted quotations can be converted into invoices.")
    if quo.converted_invoice_id is not None:
        raise HTTPException(
            status_code=409,
            detail="This quotation has already been converted to an invoice.",
        )

    q_items = q_repo.get_items(quo.id)
    tpl_repo = TemplateRepository(db, ctx.organization_id)
    preferred_type = "gst_invoice" if quo.is_gst else "non_gst_invoice"
    fallback_type = "non_gst_invoice" if quo.is_gst else "gst_invoice"
    inv_tpl = (
        tpl_repo.get_first_active_by_type(preferred_type)
        or tpl_repo.get_first_active_by_type(fallback_type)
        or tpl_repo.get_by_id(quo.template_id)
    )
    if inv_tpl:
        ver = tpl_repo.get_version(inv_tpl.id, inv_tpl.current_version)
        target_tpl_id = inv_tpl.id
        target_ver_id = ver.id if ver else quo.template_version_id
    else:
        target_tpl_id = quo.template_id
        target_ver_id = quo.template_version_id

    now = datetime.now(timezone.utc)
    issue_date = now.date().isoformat()
    settings_row = OrgRepository(db).get_org_settings(ctx.organization_id)
    terms_days = int(settings_row.default_payment_terms_days if settings_row and settings_row.default_payment_terms_days is not None else 15)
    due_date = (now.date() + timedelta(days=terms_days)).isoformat()
    inv_num = allocate_document_number(db, ctx.organization_id, "invoice", issue_date)

    snapshot = dict(quo.snapshot_json or {})
    meta = dict(snapshot.get("meta") or {})
    meta["issueDate"] = issue_date
    meta["dueDate"] = due_date
    meta["convertedFromQuotation"] = quo.quotation_number
    snapshot["meta"] = meta

    inv = Invoice(
        organization_id=ctx.organization_id,
        customer_id=quo.customer_id,
        template_id=target_tpl_id,
        template_version_id=target_ver_id,
        invoice_number=inv_num,
        status="Issued",
        is_gst=quo.is_gst,
        issue_date=issue_date,
        due_date=due_date,
        place_of_supply=quo.place_of_supply,
        subtotal=quo.subtotal,
        discount_total=quo.discount_total,
        taxable_total=quo.taxable_total,
        cgst_total=quo.cgst_total,
        sgst_total=quo.sgst_total,
        igst_total=quo.igst_total,
        tax_total=quo.tax_total,
        round_off=quo.round_off,
        grand_total=quo.grand_total,
        amount_paid=Decimal("0.00"),
        amount_in_words=quo.amount_in_words,
        custom_fields_json=quo.custom_fields_json,
        snapshot_json=snapshot,
        notes=f"Converted from {quo.quotation_number}",
        source_quotation_id=quo.id,
        created_by=ctx.user.id,
        issued_at=now,
    )
    db.add(inv)
    db.flush()

    for qi in q_items:
        db.add(
            InvoiceItem(
                invoice_id=inv.id,
                product_id=qi.product_id,
                name=qi.name,
                code=qi.code,
                hsn_sac=qi.hsn_sac,
                unit=qi.unit,
                quantity=qi.quantity,
                unit_price=qi.unit_price,
                discount_percent=qi.discount_percent,
                discount_amount=qi.discount_amount,
                taxable_value=qi.taxable_value,
                gst_rate=qi.gst_rate,
                cgst_amount=qi.cgst_amount,
                sgst_amount=qi.sgst_amount,
                igst_amount=qi.igst_amount,
                total_tax=qi.total_tax,
                line_total=qi.line_total,
                tax_inclusive=qi.tax_inclusive,
            )
        )

    for tb in snapshot.get("taxBreakdowns") or []:
        db.add(
            InvoiceTaxBreakdown(
                invoice_id=inv.id,
                hsn_sac=str(tb.get("hsnSac") or "N/A"),
                gst_rate=Decimal(str(tb.get("gstRate", 0))),
                taxable_value=Decimal(str(tb.get("taxableValue", 0))),
                cgst_amount=Decimal(str(tb.get("cgstAmount", 0))),
                sgst_amount=Decimal(str(tb.get("sgstAmount", 0))),
                igst_amount=Decimal(str(tb.get("igstAmount", 0))),
                total_tax=Decimal(str(tb.get("totalTax", 0))),
            )
        )

    quo.converted_invoice_id = inv.id
    quo.status = "Converted to Invoice"
    apply_status_timestamp(quo, "Converted to Invoice", now)

    record_quotation_history(
        db,
        organization_id=ctx.organization_id,
        quotation_id=quo.id,
        event_type="converted_to_invoice",
        from_status="Accepted",
        to_status="Converted to Invoice",
        changed_by_type="user",
        changed_by_user_id=ctx.user.id,
        actor_name=ctx.user.full_name,
        reason=f"Converted to Invoice {inv_num}",
        metadata={"invoiceId": str(inv.id), "invoiceNumber": inv_num},
    )

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="quotation.converted_to_invoice",
        entity_type="quotation",
        entity_id=quo.id,
        metadata={
            "quotationNumber": quo.quotation_number,
            "invoiceId": str(inv.id),
            "invoiceNumber": inv_num,
        },
    )
    db.commit()
    return {
        "invoiceId": str(inv.id),
        "invoiceNumber": inv.invoice_number,
        "sourceQuotationId": str(quo.id),
        "quotationStatus": quo.status,
    }
