"""Phase 9 history ledger, sharing history, sales/invoice/quotation/GST reports, dashboard analytics, exports, and search."""

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import OrgContext, require_org_role
from app.services import export_service, report_service

router = APIRouter(tags=["reports"])


@router.get("/history")
def get_history(
    type: str = Query(default="all"),
    search: str = Query(default=""),
    status: str = Query(default="All"),
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    min_amount: float | None = Query(default=None, alias="minAmount"),
    max_amount: float | None = Query(default=None, alias="maxAmount"),
    customer_id: str = Query(default="", alias="customerId"),
    sort_by: str = Query(default="issueDate", alias="sortBy"),
    sort_dir: str = Query(default="desc", alias="sortDir"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500, alias="pageSize"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.get_history(
        db,
        ctx,
        doc_type=type,
        search=search,
        status=status,
        from_date=from_date,
        to_date=to_date,
        min_amount=min_amount,
        max_amount=max_amount,
        customer_id=customer_id,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.get("/sharing-history")
def get_sharing_history(
    doc_kind: str = Query(default="all", alias="docKind"),
    method: str = Query(default="all"),
    status: str = Query(default="all"),
    search: str = Query(default=""),
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500, alias="pageSize"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.get_sharing_history(
        db,
        ctx,
        doc_kind=doc_kind,
        method=method,
        status=status,
        search=search,
        date_from=from_date,
        date_to=to_date,
        page=page,
        page_size=page_size,
    )


@router.get("/reports/dashboard")
def get_dashboard(
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.get_dashboard(db, ctx, date_from=from_date, date_to=to_date)


@router.get("/reports/analytics")
def get_analytics(
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.get_analytics(db, ctx, date_from=from_date, date_to=to_date)


@router.get("/reports/sales")
def get_sales_report(
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.get_sales_report(db, ctx, date_from=from_date, date_to=to_date)


@router.get("/reports/invoices")
def get_invoice_report(
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    status: str = Query(default="All"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.get_invoice_report(db, ctx, date_from=from_date, date_to=to_date, status=status)


@router.get("/reports/quotations")
def get_quotation_report(
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    status: str = Query(default="All"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.get_quotation_report(db, ctx, date_from=from_date, date_to=to_date, status=status)


@router.get("/reports/payments")
def get_payment_report(
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    search: str = Query(default=""),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.get_payment_report(
        db, ctx, date_from=from_date, date_to=to_date, search=search
    )


@router.get("/reports/gst")
def get_gst_report(
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.get_gst_report(db, ctx, date_from=from_date, date_to=to_date)


@router.get("/reports/export")
async def export_report(
    report_type: str = Query(..., alias="reportType"),
    fmt: str = Query(default="csv", alias="format"),
    from_date: str = Query(default="", alias="from"),
    to_date: str = Query(default="", alias="to"),
    status: str = Query(default="All"),
    search: str = Query(default=""),
    doc_type: str = Query(default="all", alias="type"),
    doc_kind: str = Query(default="all", alias="docKind"),
    method: str = Query(default="all"),
    min_amount: float | None = Query(default=None, alias="minAmount"),
    max_amount: float | None = Query(default=None, alias="maxAmount"),
    sort_by: str = Query(default="issueDate", alias="sortBy"),
    sort_dir: str = Query(default="desc", alias="sortDir"),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    content, media_type, filename, truncated = await export_service.generate_report_export(
        db,
        ctx,
        report_type=report_type,
        fmt=fmt,
        date_from=from_date,
        date_to=to_date,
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
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Truncated": "true" if truncated else "false",
            "Cache-Control": "no-store",
        },
    )


@router.get("/search")
def global_search(
    q: str = Query(default=""),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return report_service.global_search(db, ctx, q=q)
