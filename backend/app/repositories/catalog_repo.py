"""Tenant-scoped Customer, CustomerAddress, ProductCategory, and Product repositories."""

from uuid import UUID
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session, aliased, selectinload

from app.models.entities import (
    Customer,
    CustomerAddress,
    Invoice,
    InvoiceItem,
    InvoicePayment,
    Product,
    ProductCategory,
    Quotation,
    QuotationItem,
    User,
)


class CustomerRepository:
    def __init__(self, db: Session, organization_id: UUID):
        self.db = db
        self.organization_id = organization_id

    def list_customers(
        self,
        *,
        search: str = "",
        include_archived: bool = False,
        status: str = "",
        customer_type: str = "",
    ) -> list[Customer]:
        stmt = (
            select(Customer)
            .options(selectinload(Customer.addresses))
            .where(Customer.organization_id == self.organization_id)
        )
        normalized_status = status.strip().lower()
        if normalized_status == "archived":
            stmt = stmt.where(Customer.is_archived.is_(True))
        elif normalized_status == "all":
            pass
        elif normalized_status == "active" or not include_archived:
            stmt = stmt.where(Customer.is_archived.is_(False))

        if customer_type and customer_type != "All":
            stmt = stmt.where(Customer.customer_type == customer_type)

        if search:
            pattern = f"%{search.lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Customer.customer_name).like(pattern),
                    func.lower(func.coalesce(Customer.business_name, "")).like(pattern),
                    func.lower(func.coalesce(Customer.phone, "")).like(pattern),
                    func.lower(func.coalesce(Customer.email, "")).like(pattern),
                    func.lower(func.coalesce(Customer.gstin, "")).like(pattern),
                    func.lower(func.coalesce(Customer.pan, "")).like(pattern),
                )
            )
        stmt = stmt.order_by(Customer.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def get_by_id(self, customer_id: UUID) -> Customer | None:
        return self.db.execute(
            select(Customer)
            .options(selectinload(Customer.addresses))
            .where(
                Customer.id == customer_id,
                Customer.organization_id == self.organization_id,
            )
        ).scalar_one_or_none()

    def list_addresses(self, customer_id: UUID) -> list[CustomerAddress]:
        return list(
            self.db.scalars(
                select(CustomerAddress)
                .where(CustomerAddress.customer_id == customer_id)
                .order_by(CustomerAddress.is_default.desc(), CustomerAddress.address_type.asc())
            ).all()
        )

    def get_address_by_id(self, customer_id: UUID, address_id: UUID) -> CustomerAddress | None:
        return self.db.execute(
            select(CustomerAddress).where(
                CustomerAddress.id == address_id,
                CustomerAddress.customer_id == customer_id,
            )
        ).scalar_one_or_none()

    def replace_addresses(self, customer_id: UUID, addresses: list[CustomerAddress]) -> None:
        self.db.execute(delete(CustomerAddress).where(CustomerAddress.customer_id == customer_id))
        for addr in addresses:
            self.db.add(addr)

    def get_customer_documents(self, customer_id: UUID) -> tuple[list[Invoice], list[Quotation]]:
        invoices = list(
            self.db.scalars(
                select(Invoice)
                .where(Invoice.customer_id == customer_id, Invoice.organization_id == self.organization_id)
                .order_by(Invoice.created_at.desc())
            ).all()
        )
        quotations = list(
            self.db.scalars(
                select(Quotation)
                .where(Quotation.customer_id == customer_id, Quotation.organization_id == self.organization_id)
                .order_by(Quotation.created_at.desc())
            ).all()
        )
        return invoices, quotations

    def get_customer_payments(self, customer_id: UUID) -> list[tuple[InvoicePayment, str, str | None]]:
        recorder = aliased(User)
        rows = self.db.execute(
            select(InvoicePayment, Invoice.invoice_number, recorder.full_name)
            .join(Invoice, Invoice.id == InvoicePayment.invoice_id)
            .outerjoin(recorder, recorder.id == InvoicePayment.recorded_by)
            .where(
                InvoicePayment.organization_id == self.organization_id,
                Invoice.customer_id == customer_id,
            )
            .order_by(InvoicePayment.payment_date.desc(), InvoicePayment.created_at.desc())
        ).all()
        return [(payment, inv_number, rec_name) for payment, inv_number, rec_name in rows]

    def is_referenced_by_issued_documents(self, customer_id: UUID) -> bool:
        inv_exists = self.db.execute(
            select(Invoice.id)
            .where(
                Invoice.organization_id == self.organization_id,
                Invoice.customer_id == customer_id,
                Invoice.status != "Draft",
            )
            .limit(1)
        ).scalar_one_or_none()
        if inv_exists:
            return True
        quo_exists = self.db.execute(
            select(Quotation.id)
            .where(
                Quotation.organization_id == self.organization_id,
                Quotation.customer_id == customer_id,
            )
            .limit(1)
        ).scalar_one_or_none()
        return bool(quo_exists)

    def is_referenced_by_any_documents(self, customer_id: UUID) -> bool:
        inv_exists = self.db.execute(
            select(Invoice.id)
            .where(
                Invoice.organization_id == self.organization_id,
                Invoice.customer_id == customer_id,
            )
            .limit(1)
        ).scalar_one_or_none()
        if inv_exists:
            return True
        quo_exists = self.db.execute(
            select(Quotation.id)
            .where(
                Quotation.organization_id == self.organization_id,
                Quotation.customer_id == customer_id,
            )
            .limit(1)
        ).scalar_one_or_none()
        return bool(quo_exists)

    def count_active(self) -> int:
        return int(
            self.db.execute(
                select(func.count(Customer.id)).where(
                    Customer.organization_id == self.organization_id,
                    Customer.is_archived.is_(False),
                )
            ).scalar_one()
        )


class ProductRepository:
    def __init__(self, db: Session, organization_id: UUID):
        self.db = db
        self.organization_id = organization_id

    def list_products(
        self,
        *,
        search: str = "",
        category: str = "",
        item_type: str = "",
        include_archived: bool = False,
        status: str = "",
    ) -> list[Product]:
        stmt = select(Product).where(Product.organization_id == self.organization_id)
        normalized_status = status.strip().lower()
        if normalized_status == "archived":
            stmt = stmt.where(Product.is_archived.is_(True))
        elif normalized_status == "all":
            pass
        elif normalized_status == "active" or not include_archived:
            stmt = stmt.where(Product.is_archived.is_(False))

        if category:
            stmt = stmt.where(Product.category_name == category)
        if item_type and item_type.lower() in ("product", "service"):
            stmt = stmt.where(Product.item_type == item_type.lower())
        if search:
            pattern = f"%{search.lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Product.product_name).like(pattern),
                    func.lower(Product.product_code).like(pattern),
                    func.lower(func.coalesce(Product.hsn_sac, "")).like(pattern),
                    func.lower(func.coalesce(Product.description, "")).like(pattern),
                )
            )
        stmt = stmt.order_by(Product.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def list_categories(self) -> list[str]:
        cat_rows = self.db.execute(
            select(ProductCategory.name)
            .where(ProductCategory.organization_id == self.organization_id)
            .order_by(ProductCategory.name.asc())
        ).scalars().all()
        prod_rows = self.db.execute(
            select(Product.category_name)
            .where(Product.organization_id == self.organization_id, Product.category_name.is_not(None))
            .distinct()
        ).scalars().all()
        merged = sorted({c for c in [*cat_rows, *prod_rows] if c})
        return merged

    def list_category_details(self) -> list[tuple[ProductCategory, int]]:
        rows = self.db.execute(
            select(ProductCategory, func.count(Product.id))
            .outerjoin(
                Product,
                (Product.category_id == ProductCategory.id)
                & (Product.organization_id == self.organization_id)
                & (Product.is_archived.is_(False)),
            )
            .where(ProductCategory.organization_id == self.organization_id)
            .group_by(ProductCategory.id)
            .order_by(ProductCategory.name.asc())
        ).all()
        return [(cat, int(cnt)) for cat, cnt in rows]

    def get_category_by_id(self, category_id: UUID) -> ProductCategory | None:
        return self.db.execute(
            select(ProductCategory).where(
                ProductCategory.id == category_id,
                ProductCategory.organization_id == self.organization_id,
            )
        ).scalar_one_or_none()

    def get_category_by_name(self, name: str) -> ProductCategory | None:
        return self.db.execute(
            select(ProductCategory).where(
                ProductCategory.organization_id == self.organization_id,
                func.lower(ProductCategory.name) == name.strip().lower(),
            )
        ).scalar_one_or_none()

    def get_or_create_category(self, name: str, description: str = "") -> ProductCategory:
        clean = name.strip() or "General"
        cat = self.get_category_by_name(clean)
        if cat:
            return cat
        cat = ProductCategory(organization_id=self.organization_id, name=clean, description=description or None)
        self.db.add(cat)
        self.db.flush()
        return cat

    def sync_category_name_on_products(self, category_id: UUID, new_name: str) -> None:
        self.db.execute(
            update(Product)
            .where(Product.organization_id == self.organization_id, Product.category_id == category_id)
            .values(category_name=new_name)
        )

    def count_products_in_category(self, category_id: UUID) -> int:
        return int(
            self.db.execute(
                select(func.count(Product.id)).where(
                    Product.organization_id == self.organization_id,
                    Product.category_id == category_id,
                )
            ).scalar_one()
        )

    def reassign_category_products(self, from_category_id: UUID, to_category: ProductCategory) -> None:
        self.db.execute(
            update(Product)
            .where(Product.organization_id == self.organization_id, Product.category_id == from_category_id)
            .values(category_id=to_category.id, category_name=to_category.name)
        )

    def get_by_id(self, product_id: UUID) -> Product | None:
        return self.db.execute(
            select(Product).where(
                Product.id == product_id,
                Product.organization_id == self.organization_id,
            )
        ).scalar_one_or_none()

    def get_by_code(self, code: str) -> Product | None:
        return self.db.execute(
            select(Product).where(
                Product.organization_id == self.organization_id,
                Product.product_code == code.strip().upper(),
            )
        ).scalar_one_or_none()

    def is_referenced_by_documents(self, product_id: UUID) -> bool:
        inv_ref = self.db.execute(
            select(InvoiceItem.id).where(InvoiceItem.product_id == product_id).limit(1)
        ).scalar_one_or_none()
        if inv_ref:
            return True
        quo_ref = self.db.execute(
            select(QuotationItem.id).where(QuotationItem.product_id == product_id).limit(1)
        ).scalar_one_or_none()
        return bool(quo_ref)

    def count_active(self) -> int:
        return int(
            self.db.execute(
                select(func.count(Product.id)).where(
                    Product.organization_id == self.organization_id,
                    Product.is_archived.is_(False),
                )
            ).scalar_one()
        )
