"""Tax calculation, Invoice lifecycle, and Quotation lifecycle endpoints."""

from typing import Optional
from fastapi import APIRouter, Body, Depends, Header, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import OrgContext, parse_uuid, require_org_role
from app.schemas.dto import (
    InvoiceCreateRequest,
    InvoiceUpdateRequest,
    PaymentCreateRequest,
    PaymentReverseRequest,
    QuotationCreateRequest,
    QuotationFollowUpRequest,
    QuotationIssueRequest,
    QuotationShareLinkCreateRequest,
    QuotationTransitionRequest,
    QuotationUpdateRequest,
    TaxCalculationRequest,
)
from app.services import billing_service, quotation_lifecycle_service

router = APIRouter(tags=["billing"])


@router.get("/tax/config")
def tax_config(
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return billing_service.get_tax_configuration(db, ctx)


@router.post("/tax/calculate")
def tax_calculate(
    payload: TaxCalculationRequest,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return billing_service.calculate_tax_preview(db, ctx, payload)


@router.get("/invoices")
def list_invoices(
    status: str = Query(default=""),
    search: str = Query(default=""),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return billing_service.list_invoices(db, ctx, status=status, search=search)


@router.post("/invoices", status_code=201)
def create_invoice(
    payload: InvoiceCreateRequest,
    x_idempotency_key: Optional[str] = Header(default=None, alias="X-Idempotency-Key"),
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return billing_service.create_invoice(db, ctx, payload, idempotency_key=x_idempotency_key)


@router.get("/invoices/{inv_id}")
def get_invoice(
    inv_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return billing_service.get_invoice(db, ctx, parse_uuid(inv_id, "invoiceId"))


@router.put("/invoices/{inv_id}")
def update_invoice(
    inv_id: str,
    payload: InvoiceUpdateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return billing_service.update_invoice(db, ctx, parse_uuid(inv_id, "invoiceId"), payload)


@router.delete("/invoices/{inv_id}")
def delete_invoice_draft(
    inv_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return billing_service.delete_invoice_draft(db, ctx, parse_uuid(inv_id, "invoiceId"))


@router.post("/invoices/{inv_id}/issue")
def issue_invoice(
    inv_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return billing_service.issue_invoice(db, ctx, parse_uuid(inv_id, "invoiceId"))


@router.post("/invoices/{inv_id}/cancel")
def cancel_invoice(
    inv_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin"])),
    db: Session = Depends(get_db),
):
    return billing_service.cancel_invoice(db, ctx, parse_uuid(inv_id, "invoiceId"))


@router.get("/invoices/{inv_id}/payments")
def list_payments(
    inv_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return billing_service.list_invoice_payments(db, ctx, parse_uuid(inv_id, "invoiceId"))


@router.post("/invoices/{inv_id}/payments")
def record_payment(
    inv_id: str,
    payload: PaymentCreateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return billing_service.record_invoice_payment(db, ctx, parse_uuid(inv_id, "invoiceId"), payload)


@router.post("/invoices/{inv_id}/payments/{payment_id}/reverse")
def reverse_payment(
    inv_id: str,
    payment_id: str,
    payload: Optional[PaymentReverseRequest] = Body(default=None),
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin"])),
    db: Session = Depends(get_db),
):
    return billing_service.reverse_invoice_payment(
        db,
        ctx,
        parse_uuid(inv_id, "invoiceId"),
        parse_uuid(payment_id, "paymentId"),
        payload,
    )


@router.get("/quotations")
def list_quotations(
    status: str = Query(default=""),
    search: str = Query(default=""),
    customerId: str = Query(default=""),
    dateFrom: str = Query(default=""),
    dateTo: str = Query(default=""),
    expiryFilter: str = Query(default=""),
    sortBy: str = Query(default="created_at"),
    sortDir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=50, ge=1, le=100),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    cust_uuid = parse_uuid(customerId, "customerId") if customerId else None
    return billing_service.list_quotations(
        db,
        ctx,
        status=status,
        search=search,
        customer_id=cust_uuid,
        date_from=dateFrom,
        date_to=dateTo,
        expiry_filter=expiryFilter,
        sort_by=sortBy,
        sort_dir=sortDir,
        page=page,
        page_size=pageSize,
    )


@router.get("/quotations/analytics")
def quotation_analytics(
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return quotation_lifecycle_service.get_quotation_analytics(db, ctx)


@router.post("/quotations/process-expired")
def process_expired_quotations(
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return quotation_lifecycle_service.process_expired_quotations(db, ctx)


@router.post("/quotations", status_code=201)
def create_quotation(
    payload: QuotationCreateRequest,
    x_idempotency_key: Optional[str] = Header(default=None, alias="X-Idempotency-Key"),
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return billing_service.create_quotation(db, ctx, payload, idempotency_key=x_idempotency_key)


@router.get("/quotations/{quo_id}")
def get_quotation(
    quo_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return billing_service.get_quotation(db, ctx, parse_uuid(quo_id, "quotationId"))


@router.put("/quotations/{quo_id}")
def update_quotation(
    quo_id: str,
    payload: QuotationUpdateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return billing_service.update_quotation(db, ctx, parse_uuid(quo_id, "quotationId"), payload)


@router.delete("/quotations/{quo_id}")
def delete_quotation_draft(
    quo_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return billing_service.delete_quotation_draft(db, ctx, parse_uuid(quo_id, "quotationId"))


@router.post("/quotations/{quo_id}/issue")
def issue_quotation(
    quo_id: str,
    payload: Optional[QuotationIssueRequest] = Body(default=None),
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    req = payload or QuotationIssueRequest()
    return billing_service.issue_quotation(db, ctx, parse_uuid(quo_id, "quotationId"), req)


@router.post("/quotations/{quo_id}/transition")
def transition_quotation(
    quo_id: str,
    payload: QuotationTransitionRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return quotation_lifecycle_service.transition_quotation_status(
        db,
        ctx,
        parse_uuid(quo_id, "quotationId"),
        target_status=payload.status,
        reason=payload.reason,
    )


@router.post("/quotations/{quo_id}/cancel")
def cancel_quotation(
    quo_id: str,
    payload: Optional[dict] = Body(default=None),
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin"])),
    db: Session = Depends(get_db),
):
    reason = payload.get("reason") if isinstance(payload, dict) else None
    return quotation_lifecycle_service.transition_quotation_status(
        db,
        ctx,
        parse_uuid(quo_id, "quotationId"),
        target_status="Cancelled",
        reason=reason,
    )


@router.get("/quotations/{quo_id}/history")
def quotation_history(
    quo_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return quotation_lifecycle_service.get_quotation_history(db, ctx, parse_uuid(quo_id, "quotationId"))


@router.put("/quotations/{quo_id}/follow-up")
@router.post("/quotations/{quo_id}/follow-up")
def update_quotation_follow_up(
    quo_id: str,
    payload: QuotationFollowUpRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return quotation_lifecycle_service.update_quotation_follow_up(
        db,
        ctx,
        parse_uuid(quo_id, "quotationId"),
        payload,
    )


@router.get("/quotations/{quo_id}/share-links")
def list_quotation_share_links(
    quo_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return quotation_lifecycle_service.list_quotation_share_links(
        db,
        ctx,
        parse_uuid(quo_id, "quotationId"),
    )


@router.post("/quotations/{quo_id}/share-links", status_code=201)
def create_quotation_share_link(
    quo_id: str,
    payload: Optional[QuotationShareLinkCreateRequest] = Body(default=None),
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    req = payload or QuotationShareLinkCreateRequest()
    return quotation_lifecycle_service.create_quotation_share_link(
        db,
        ctx,
        parse_uuid(quo_id, "quotationId"),
        req,
    )


@router.delete("/quotations/{quo_id}/share-links/{link_id}")
def revoke_quotation_share_link(
    quo_id: str,
    link_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin"])),
    db: Session = Depends(get_db),
):
    return quotation_lifecycle_service.revoke_quotation_share_link(
        db,
        ctx,
        parse_uuid(quo_id, "quotationId"),
        parse_uuid(link_id, "linkId"),
    )


@router.post("/quotations/{quo_id}/convert", status_code=201)
def convert_quotation(
    quo_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return billing_service.convert_quotation_to_invoice(db, ctx, parse_uuid(quo_id, "quotationId"))
