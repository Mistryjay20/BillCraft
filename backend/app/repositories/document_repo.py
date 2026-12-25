"""Tenant-scoped Invoice, Quotation, DocumentFile, and DocumentShare repositories."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.models.entities import (
    Customer,
    DocumentFile,
    Invoice,
    InvoiceItem,
    InvoicePayment,
    InvoiceTaxBreakdown,
    Quotation,
    QuotationCustomerResponse,
    QuotationItem,
    QuotationShareLink,
    QuotationStatusHistory,
    User,
)


class InvoiceRepository:
    def __init__(self, db: Session, organization_id: UUID):
        self.db = db
        self.organization_id = organization_id

    def list_invoices(
        self,
        *,
        status: str = "",
        search: str = "",
    ) -> list[tuple[Invoice, Customer, str | None]]:
        today_iso = datetime.now(timezone.utc).date().isoformat()
        stmt = (
            select(Invoice, Customer, User.full_name)
            .join(Customer, Customer.id == Invoice.customer_id)
            .outerjoin(User, User.id == Invoice.created_by)
            .where(Invoice.organization_id == self.organization_id)
        )
        if status and status != "All":
            if status == "Overdue":
                stmt = stmt.where(
                    Invoice.status.in_(["Issued", "Partially Paid", "Overdue"]),
                    Invoice.due_date.is_not(None),
                    Invoice.due_date != "",
                    Invoice.due_date < today_iso,
                    Invoice.grand_total > Invoice.amount_paid,
                )
            elif status == "Unpaid":
                stmt = stmt.where(
                    Invoice.status == "Issued",
                    Invoice.amount_paid <= Decimal("0.00"),
                )
            elif status == "Outstanding":
                stmt = stmt.where(
                    Invoice.status.in_(["Issued", "Partially Paid", "Overdue"]),
                    Invoice.grand_total > Invoice.amount_paid,
                )
            else:
                stmt = stmt.where(Invoice.status == status)
        if search:
            pattern = f"%{search.lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Invoice.invoice_number).like(pattern),
                    func.lower(func.coalesce(Customer.business_name, "")).like(pattern),
                    func.lower(Customer.customer_name).like(pattern),
                )
            )
        stmt = stmt.order_by(Invoice.created_at.desc())
        rows = self.db.execute(stmt).all()
        return [(inv, cust, user_name) for inv, cust, user_name in rows]

    def get_by_id(self, invoice_id: UUID) -> Invoice | None:
        return self.db.execute(
            select(Invoice).where(
                Invoice.id == invoice_id,
                Invoice.organization_id == self.organization_id,
            )
        ).scalar_one_or_none()

    def get_by_id_for_update(self, invoice_id: UUID) -> Invoice | None:
        return self.db.execute(
            select(Invoice)
            .where(
                Invoice.id == invoice_id,
                Invoice.organization_id == self.organization_id,
            )
            .with_for_update()
        ).scalar_one_or_none()

    def replace_items_and_breakdowns(
        self,
        invoice_id: UUID,
        items: list[InvoiceItem],
        breakdowns: list[InvoiceTaxBreakdown],
    ) -> None:
        self.db.execute(delete(InvoiceItem).where(InvoiceItem.invoice_id == invoice_id))
        self.db.execute(delete(InvoiceTaxBreakdown).where(InvoiceTaxBreakdown.invoice_id == invoice_id))
        for item in items:
            self.db.add(item)
        for tb in breakdowns:
            self.db.add(tb)

    def list_payments(self, invoice_id: UUID) -> list[tuple[InvoicePayment, str | None, str | None]]:
        recorder = aliased(User)
        reverser = aliased(User)
        rows = self.db.execute(
            select(InvoicePayment, recorder.full_name, reverser.full_name)
            .outerjoin(recorder, recorder.id == InvoicePayment.recorded_by)
            .outerjoin(reverser, reverser.id == InvoicePayment.reversed_by)
            .where(
                InvoicePayment.invoice_id == invoice_id,
                InvoicePayment.organization_id == self.organization_id,
            )
            .order_by(InvoicePayment.payment_date.desc(), InvoicePayment.created_at.desc())
        ).all()
        return [(p, rec_name, rev_name) for p, rec_name, rev_name in rows]

    def get_payment_by_id_for_update(self, invoice_id: UUID, payment_id: UUID) -> InvoicePayment | None:
        return self.db.execute(
            select(InvoicePayment)
            .where(
                InvoicePayment.id == payment_id,
                InvoicePayment.invoice_id == invoice_id,
                InvoicePayment.organization_id == self.organization_id,
            )
            .with_for_update()
        ).scalar_one_or_none()

    def sum_posted_payments(self, invoice_id: UUID) -> Decimal:
        val = self.db.execute(
            select(func.coalesce(func.sum(InvoicePayment.amount), Decimal("0.00"))).where(
                InvoicePayment.invoice_id == invoice_id,
                InvoicePayment.organization_id == self.organization_id,
                InvoicePayment.status == "Posted",
            )
        ).scalar_one()
        return Decimal(str(val or "0.00"))


class QuotationRepository:
    def __init__(self, db: Session, organization_id: UUID):
        self.db = db
        self.organization_id = organization_id

    def list_quotations(
        self,
        *,
        status: str = "",
        search: str = "",
        customer_id: UUID | None = None,
        date_from: str = "",
        date_to: str = "",
        expiry_filter: str = "",
        sort_by: str = "created_at",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 50,
    ) -> list[tuple[Quotation, Customer, str | None]]:
        rows, _ = self.list_quotations_paginated(
            status=status,
            search=search,
            customer_id=customer_id,
            date_from=date_from,
            date_to=date_to,
            expiry_filter=expiry_filter,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            page_size=page_size,
        )
        return [(quo, cust, user_name) for quo, cust, user_name, _ in rows]

    def list_quotations_paginated(
        self,
        *,
        status: str = "",
        search: str = "",
        customer_id: UUID | None = None,
        date_from: str = "",
        date_to: str = "",
        expiry_filter: str = "",
        sort_by: str = "created_at",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[tuple[Quotation, Customer, str | None, str | None]], int]:
        today = datetime.now(timezone.utc).date()
        today_iso = today.isoformat()
        soon_iso = (today + timedelta(days=7)).isoformat()

        base_filters = [Quotation.organization_id == self.organization_id]

        if status and status != "All":
            if status in ("Converted", "Converted to Invoice"):
                base_filters.append(
                    or_(
                        Quotation.status == "Converted to Invoice",
                        Quotation.converted_invoice_id.is_not(None),
                    )
                )
            else:
                base_filters.append(Quotation.status == status)

        if customer_id is not None:
            base_filters.append(Quotation.customer_id == customer_id)

        if date_from:
            base_filters.append(Quotation.issue_date >= date_from)
        if date_to:
            base_filters.append(Quotation.issue_date <= date_to)

        if expiry_filter == "expiring_soon":
            base_filters.append(
                and_(
                    Quotation.status.in_(["Draft", "Sent"]),
                    Quotation.valid_until.is_not(None),
                    Quotation.valid_until >= today_iso,
                    Quotation.valid_until <= soon_iso,
                )
            )
        elif expiry_filter == "overdue":
            base_filters.append(
                and_(
                    Quotation.status == "Sent",
                    Quotation.valid_until.is_not(None),
                    Quotation.valid_until < today_iso,
                )
            )
        elif expiry_filter == "expired":
            base_filters.append(
                or_(
                    Quotation.status == "Expired",
                    and_(
                        Quotation.status.in_(["Draft", "Sent"]),
                        Quotation.valid_until.is_not(None),
                        Quotation.valid_until < today_iso,
                    ),
                )
            )
        elif expiry_filter == "pending_followup":
            base_filters.append(
                and_(
                    Quotation.status.in_(["Draft", "Sent"]),
                    or_(
                        and_(
                            Quotation.follow_up_date.is_not(None),
                            Quotation.follow_up_date != "",
                            Quotation.follow_up_date <= today_iso,
                        ),
                        Quotation.customer_response_status == "ChangesRequested",
                    ),
                )
            )
        elif expiry_filter == "changes_requested":
            base_filters.append(Quotation.customer_response_status == "ChangesRequested")

        if search:
            pattern = f"%{search.strip().lower()}%"
            base_filters.append(
                or_(
                    func.lower(Quotation.quotation_number).like(pattern),
                    func.lower(func.coalesce(Customer.business_name, "")).like(pattern),
                    func.lower(Customer.customer_name).like(pattern),
                )
            )

        total = int(
            self.db.execute(
                select(func.count(Quotation.id))
                .join(Customer, Customer.id == Quotation.customer_id)
                .where(*base_filters)
            ).scalar()
            or 0
        )

        sort_map = {
            "created_at": Quotation.created_at,
            "issue_date": Quotation.issue_date,
            "valid_until": Quotation.valid_until,
            "grand_total": Quotation.grand_total,
            "quotation_number": Quotation.quotation_number,
        }
        sort_col = sort_map.get(sort_by or "created_at", Quotation.created_at)
        order_expr = sort_col.asc() if (sort_dir or "").lower() == "asc" else sort_col.desc()

        safe_page = max(1, int(page or 1))
        safe_size = max(1, min(100, int(page_size or 50)))
        offset = (safe_page - 1) * safe_size

        stmt = (
            select(Quotation, Customer, User.full_name, Invoice.invoice_number)
            .join(Customer, Customer.id == Quotation.customer_id)
            .outerjoin(User, User.id == Quotation.created_by)
            .outerjoin(Invoice, Invoice.id == Quotation.converted_invoice_id)
            .where(*base_filters)
            .order_by(order_expr, Quotation.created_at.desc())
            .offset(offset)
            .limit(safe_size)
        )
        rows = self.db.execute(stmt).all()
        return [(quo, cust, user_name, inv_num) for quo, cust, user_name, inv_num in rows], total

    def list_all_for_org(self) -> list[Quotation]:
        return list(
            self.db.scalars(
                select(Quotation).where(Quotation.organization_id == self.organization_id)
            ).all()
        )

    def get_by_id(self, quotation_id: UUID) -> Quotation | None:
        return self.db.execute(
            select(Quotation).where(
                Quotation.id == quotation_id,
                Quotation.organization_id == self.organization_id,
            )
        ).scalar_one_or_none()

    def get_by_id_for_update(self, quotation_id: UUID) -> Quotation | None:
        return self.db.execute(
            select(Quotation)
            .where(
                Quotation.id == quotation_id,
                Quotation.organization_id == self.organization_id,
            )
            .with_for_update()
        ).scalar_one_or_none()

    def find_overdue_sent_for_update(self, today_iso: str) -> list[Quotation]:
        return list(
            self.db.scalars(
                select(Quotation)
                .where(
                    Quotation.organization_id == self.organization_id,
                    Quotation.status == "Sent",
                    Quotation.converted_invoice_id.is_(None),
                    Quotation.valid_until.is_not(None),
                    Quotation.valid_until < today_iso,
                )
                .with_for_update()
            ).all()
        )

    def get_items(self, quotation_id: UUID) -> list[QuotationItem]:
        return list(
            self.db.scalars(
                select(QuotationItem).where(QuotationItem.quotation_id == quotation_id)
            ).all()
        )

    def replace_items(self, quotation_id: UUID, items: list[QuotationItem]) -> None:
        self.db.execute(delete(QuotationItem).where(QuotationItem.quotation_id == quotation_id))
        for item in items:
            self.db.add(item)

    def list_status_history(self, quotation_id: UUID) -> list[QuotationStatusHistory]:
        return list(
            self.db.scalars(
                select(QuotationStatusHistory)
                .where(
                    QuotationStatusHistory.quotation_id == quotation_id,
                    QuotationStatusHistory.organization_id == self.organization_id,
                )
                .order_by(QuotationStatusHistory.created_at.desc())
            ).all()
        )

    def list_share_links(self, quotation_id: UUID) -> list[QuotationShareLink]:
        return list(
            self.db.scalars(
                select(QuotationShareLink)
                .where(
                    QuotationShareLink.quotation_id == quotation_id,
                    QuotationShareLink.organization_id == self.organization_id,
                )
                .order_by(QuotationShareLink.created_at.desc())
            ).all()
        )

    def get_share_link_by_id(self, quotation_id: UUID, link_id: UUID) -> QuotationShareLink | None:
        return self.db.execute(
            select(QuotationShareLink).where(
                QuotationShareLink.id == link_id,
                QuotationShareLink.quotation_id == quotation_id,
                QuotationShareLink.organization_id == self.organization_id,
            )
        ).scalar_one_or_none()

    def list_responses(self, quotation_id: UUID) -> list[QuotationCustomerResponse]:
        return list(
            self.db.scalars(
                select(QuotationCustomerResponse)
                .where(
                    QuotationCustomerResponse.quotation_id == quotation_id,
                    QuotationCustomerResponse.organization_id == self.organization_id,
                )
                .order_by(QuotationCustomerResponse.responded_at.desc())
            ).all()
        )


class PublicQuotationShareRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_token_hash_for_update(self, token_hash: str) -> QuotationShareLink | None:
        return self.db.execute(
            select(QuotationShareLink)
            .where(QuotationShareLink.token_hash == token_hash)
            .with_for_update()
        ).scalar_one_or_none()

    def get_response_for_link(self, share_link_id: UUID) -> QuotationCustomerResponse | None:
        return self.db.execute(
            select(QuotationCustomerResponse)
            .where(QuotationCustomerResponse.share_link_id == share_link_id)
            .limit(1)
        ).scalar_one_or_none()

    def get_latest_response_for_quotation(self, quotation_id: UUID) -> QuotationCustomerResponse | None:
        return self.db.execute(
            select(QuotationCustomerResponse)
            .where(QuotationCustomerResponse.quotation_id == quotation_id)
            .order_by(QuotationCustomerResponse.responded_at.desc())
            .limit(1)
        ).scalar_one_or_none()


class DocumentFileRepository:
    def __init__(self, db: Session, organization_id: UUID):
        self.db = db
        self.organization_id = organization_id

    def list_for_document(self, document_id: UUID) -> list[DocumentFile]:
        return list(
            self.db.scalars(
                select(DocumentFile)
                .where(
                    DocumentFile.document_id == document_id,
                    DocumentFile.organization_id == self.organization_id,
                )
                .order_by(DocumentFile.created_at.desc())
            ).all()
        )

    def get_latest_for_document(self, document_id: UUID) -> DocumentFile | None:
        return self.db.execute(
            select(DocumentFile)
            .where(
                DocumentFile.document_id == document_id,
                DocumentFile.organization_id == self.organization_id,
            )
            .order_by(DocumentFile.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def get_file_by_id(self, file_id: UUID) -> DocumentFile | None:
        return self.db.execute(
            select(DocumentFile).where(
                DocumentFile.id == file_id,
                DocumentFile.organization_id == self.organization_id,
            )
        ).scalar_one_or_none()

