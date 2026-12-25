"""Customer (with multiple addresses), Product/Service, and Category catalog service."""

from datetime import datetime, timezone
from decimal import Decimal
import uuid
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.deps import OrgContext
from app.models.entities import Customer, CustomerAddress, Product, ProductCategory
from app.repositories.base import write_audit_log
from app.repositories.catalog_repo import CustomerRepository, ProductRepository
from app.schemas.dto import (
    CustomerAddressInput,
    CustomerCreateRequest,
    CustomerUpdateRequest,
    ProductCategoryCreateRequest,
    ProductCategoryUpdateRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
)
from app.services.tax_service import q2
from app.services.validation_service import (
    resolve_state_and_code,
    validate_gst_rate,
    validate_gstin,
    validate_hsn_sac,
    validate_pan,
    validate_pincode,
)


def _serialize_address(a: CustomerAddress) -> dict:
    return {
        "id": str(a.id),
        "customerId": str(a.customer_id),
        "addressType": a.address_type,
        "label": a.label or a.address_type,
        "line1": a.line1,
        "city": a.city or "",
        "state": a.state or "",
        "stateCode": a.state_code or "",
        "pincode": a.pincode or "",
        "contactPerson": a.contact_person or "",
        "phone": a.phone or "",
        "isDefault": bool(a.is_default),
    }


def _serialize_customer(c: Customer) -> dict:
    addrs = sorted(
        list(c.addresses or []),
        key=lambda a: (not a.is_default, a.address_type),
    )
    return {
        "id": str(c.id),
        "organizationId": str(c.organization_id),
        "customerName": c.customer_name,
        "businessName": c.business_name or c.customer_name,
        "customerType": c.customer_type or "Business",
        "gstRegistrationType": c.gst_registration_type or "Unregistered",
        "phone": c.phone,
        "alternatePhone": c.alternate_phone or "",
        "email": c.email or "",
        "alternateEmail": c.alternate_email or "",
        "gstin": c.gstin or "",
        "pan": c.pan or "",
        "billingAddress": c.billing_address or "",
        "shippingAddress": c.shipping_address or "",
        "state": c.state,
        "stateCode": c.state_code or "24",
        "pincode": c.pincode or "",
        "notes": c.notes or "",
        "status": "Archived" if c.is_archived else "Active",
        "isArchived": bool(c.is_archived),
        "addresses": [_serialize_address(a) for a in addrs],
        "createdAt": c.created_at.isoformat(),
        "updatedAt": c.updated_at.isoformat(),
    }


def _serialize_product(p: Product) -> dict:
    return {
        "id": str(p.id),
        "organizationId": str(p.organization_id),
        "itemType": p.item_type or "product",
        "productName": p.product_name,
        "productCode": p.product_code,
        "description": p.description or "",
        "hsnSac": p.hsn_sac or "",
        "unit": p.unit,
        "price": float(p.price),
        "purchasePrice": float(p.purchase_price) if p.purchase_price is not None else None,
        "gstRate": float(p.gst_rate),
        "categoryId": str(p.category_id) if p.category_id else None,
        "category": p.category_name or "General",
        "taxInclusive": bool(p.tax_inclusive),
        "status": "Archived" if p.is_archived else "Active",
        "isArchived": bool(p.is_archived),
        "createdAt": p.created_at.isoformat(),
        "updatedAt": p.updated_at.isoformat(),
    }


def _build_customer_addresses(
    customer: Customer,
    addr_inputs: list[CustomerAddressInput] | None,
    *,
    fallback_billing: str,
    fallback_shipping: str,
    default_state: str,
    default_state_code: str,
    default_pincode: str,
    default_contact: str,
    default_phone: str,
) -> list[CustomerAddress]:
    built: list[CustomerAddress] = []
    if addr_inputs is not None:
        for item in addr_inputs:
            line1 = (item.line1 or "").strip()
            if not line1:
                continue
            addr_state, addr_code = resolve_state_and_code(item.state or default_state, item.stateCode)
            addr_pin = validate_pincode(item.pincode)
            built.append(
                CustomerAddress(
                    customer_id=customer.id,
                    address_type=item.addressType,
                    label=(item.label or item.addressType).strip(),
                    line1=line1,
                    city=(item.city or "").strip() or None,
                    state=addr_state,
                    state_code=addr_code,
                    pincode=addr_pin or None,
                    contact_person=(item.contactPerson or "").strip() or None,
                    phone=(item.phone or "").strip() or None,
                    is_default=bool(item.isDefault),
                )
            )
    else:
        if fallback_billing:
            built.append(
                CustomerAddress(
                    customer_id=customer.id,
                    address_type="Billing",
                    label="Primary Billing",
                    line1=fallback_billing,
                    state=default_state,
                    state_code=default_state_code,
                    pincode=default_pincode or None,
                    contact_person=default_contact or None,
                    phone=default_phone or None,
                    is_default=True,
                )
            )
        if fallback_shipping and fallback_shipping != fallback_billing:
            built.append(
                CustomerAddress(
                    customer_id=customer.id,
                    address_type="Shipping",
                    label="Primary Shipping",
                    line1=fallback_shipping,
                    state=default_state,
                    state_code=default_state_code,
                    pincode=default_pincode or None,
                    contact_person=default_contact or None,
                    phone=default_phone or None,
                    is_default=True,
                )
            )
    return built


def _sync_primary_address_fields(cust: Customer, addresses: list[CustomerAddress]) -> None:
    if not addresses:
        return
    billing_list = [a for a in addresses if a.address_type == "Billing"]
    shipping_list = [a for a in addresses if a.address_type == "Shipping"]
    primary_billing = next((a for a in billing_list if a.is_default), billing_list[0] if billing_list else None)
    primary_shipping = next((a for a in shipping_list if a.is_default), shipping_list[0] if shipping_list else None)

    if primary_billing:
        parts = [p for p in [primary_billing.line1, primary_billing.city, primary_billing.state, primary_billing.pincode] if p]
        cust.billing_address = ", ".join(parts) if primary_billing.city else primary_billing.line1
    if primary_shipping:
        parts = [p for p in [primary_shipping.line1, primary_shipping.city, primary_shipping.state, primary_shipping.pincode] if p]
        cust.shipping_address = ", ".join(parts) if primary_shipping.city else primary_shipping.line1
    elif primary_billing and not cust.shipping_address:
        cust.shipping_address = cust.billing_address


def list_customers(
    db: Session,
    ctx: OrgContext,
    *,
    search: str = "",
    include_archived: bool = False,
    status: str = "",
    customer_type: str = "",
) -> dict:
    repo = CustomerRepository(db, ctx.organization_id)
    rows = repo.list_customers(
        search=search,
        include_archived=include_archived,
        status=status,
        customer_type=customer_type,
    )
    return {"items": [_serialize_customer(c) for c in rows]}


def get_customer(db: Session, ctx: OrgContext, cust_id: uuid.UUID) -> dict:
    repo = CustomerRepository(db, ctx.organization_id)
    cust = repo.get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")
    return _serialize_customer(cust)


def create_customer(db: Session, ctx: OrgContext, payload: CustomerCreateRequest) -> dict:
    cust_name = payload.customerName.strip()
    phone = payload.phone.strip()
    if not cust_name or not phone:
        raise HTTPException(status_code=400, detail="customerName and phone are required.")

    clean_state, state_code = resolve_state_and_code(payload.state, payload.stateCode)
    clean_gstin = validate_gstin(payload.gstin, expected_state=clean_state, expected_state_code=state_code)
    clean_pan = validate_pan(payload.pan, gstin=clean_gstin)
    if not clean_pan and clean_gstin:
        clean_pan = clean_gstin[2:12]
    clean_pin = validate_pincode(payload.pincode)

    gst_reg = payload.gstRegistrationType
    if clean_gstin and gst_reg == "Unregistered":
        gst_reg = "Regular"

    billing = (payload.billingAddress or "").strip()
    shipping = (payload.shippingAddress or billing).strip()

    cust = Customer(
        organization_id=ctx.organization_id,
        customer_name=cust_name,
        business_name=(payload.businessName or cust_name).strip(),
        customer_type=payload.customerType,
        gst_registration_type=gst_reg,
        phone=phone,
        alternate_phone=(payload.alternatePhone or "").strip() or None,
        email=(payload.email or "").strip(),
        alternate_email=(payload.alternateEmail or "").strip() or None,
        gstin=clean_gstin,
        pan=clean_pan or None,
        billing_address=billing,
        shipping_address=shipping,
        state=clean_state,
        state_code=state_code,
        pincode=clean_pin,
        notes=(payload.notes or "").strip() or None,
        is_archived=False,
    )
    db.add(cust)
    db.flush()

    built_addresses = _build_customer_addresses(
        cust,
        payload.addresses,
        fallback_billing=billing,
        fallback_shipping=shipping,
        default_state=clean_state,
        default_state_code=state_code,
        default_pincode=clean_pin,
        default_contact=cust_name,
        default_phone=phone,
    )
    for addr in built_addresses:
        db.add(addr)
    if payload.addresses is not None and built_addresses:
        _sync_primary_address_fields(cust, built_addresses)

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="customer.created",
        entity_type="customer",
        entity_id=cust.id,
        metadata={"name": cust_name, "customerType": cust.customer_type},
    )
    db.commit()
    repo = CustomerRepository(db, ctx.organization_id)
    return _serialize_customer(repo.get_by_id(cust.id))


def update_customer(db: Session, ctx: OrgContext, cust_id: uuid.UUID, payload: CustomerUpdateRequest) -> dict:
    repo = CustomerRepository(db, ctx.organization_id)
    cust = repo.get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")

    if payload.customerName is not None:
        clean_name = payload.customerName.strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="customerName cannot be empty.")
        cust.customer_name = clean_name
    if payload.businessName is not None:
        cust.business_name = payload.businessName.strip()
    if payload.customerType is not None:
        cust.customer_type = payload.customerType
    if payload.gstRegistrationType is not None:
        cust.gst_registration_type = payload.gstRegistrationType
    if payload.phone is not None:
        clean_phone = payload.phone.strip()
        if not clean_phone:
            raise HTTPException(status_code=400, detail="phone cannot be empty.")
        cust.phone = clean_phone
    if payload.alternatePhone is not None:
        cust.alternate_phone = payload.alternatePhone.strip() or None
    if payload.email is not None:
        cust.email = payload.email.strip()
    if payload.alternateEmail is not None:
        cust.alternate_email = payload.alternateEmail.strip() or None

    if payload.state is not None or payload.stateCode is not None:
        clean_state, state_code = resolve_state_and_code(
            payload.state if payload.state is not None else cust.state,
            payload.stateCode,
        )
        cust.state = clean_state
        cust.state_code = state_code

    effective_gstin = cust.gstin or ""
    if payload.gstin is not None:
        effective_gstin = validate_gstin(
            payload.gstin,
            expected_state=cust.state,
            expected_state_code=cust.state_code,
        )
        cust.gstin = effective_gstin
        if effective_gstin and cust.gst_registration_type == "Unregistered" and payload.gstRegistrationType is None:
            cust.gst_registration_type = "Regular"

    if payload.pan is not None:
        cust.pan = validate_pan(payload.pan, gstin=effective_gstin) or None
    elif payload.gstin is not None and effective_gstin and not (cust.pan or "").strip():
        cust.pan = effective_gstin[2:12]
    elif payload.gstin is not None and effective_gstin and (cust.pan or "").strip():
        validate_pan(cust.pan, gstin=effective_gstin)

    if payload.pincode is not None:
        cust.pincode = validate_pincode(payload.pincode)
    if payload.billingAddress is not None:
        cust.billing_address = payload.billingAddress.strip()
    if payload.shippingAddress is not None:
        cust.shipping_address = payload.shippingAddress.strip()
    if payload.notes is not None:
        cust.notes = payload.notes.strip() or None
    if payload.isArchived is not None:
        cust.is_archived = bool(payload.isArchived)

    if payload.addresses is not None:
        built_addresses = _build_customer_addresses(
            cust,
            payload.addresses,
            fallback_billing=cust.billing_address or "",
            fallback_shipping=cust.shipping_address or "",
            default_state=cust.state,
            default_state_code=cust.state_code,
            default_pincode=cust.pincode or "",
            default_contact=cust.customer_name,
            default_phone=cust.phone,
        )
        repo.replace_addresses(cust.id, built_addresses)
        _sync_primary_address_fields(cust, built_addresses)

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="customer.updated",
        entity_type="customer",
        entity_id=cust.id,
        metadata={},
    )
    db.commit()
    return _serialize_customer(repo.get_by_id(cust.id))


def archive_or_delete_customer(
    db: Session,
    ctx: OrgContext,
    cust_id: uuid.UUID,
    *,
    permanent: bool = False,
) -> dict:
    repo = CustomerRepository(db, ctx.organization_id)
    cust = repo.get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")

    if permanent:
        if repo.is_referenced_by_issued_documents(cust.id) or repo.is_referenced_by_any_documents(cust.id):
            raise HTTPException(
                status_code=409,
                detail="Customer is referenced by existing invoices or quotations and cannot be permanently deleted. Archive the customer instead.",
            )
        db.delete(cust)
        write_audit_log(
            db,
            organization_id=ctx.organization_id,
            user_id=ctx.user.id,
            action="customer.deleted",
            entity_type="customer",
            entity_id=cust_id,
            metadata={"name": cust.customer_name},
        )
        db.commit()
        return {"deleted": True, "id": str(cust_id)}

    cust.is_archived = True
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="customer.archived",
        entity_type="customer",
        entity_id=cust.id,
        metadata={},
    )
    db.commit()
    return {"archived": True, "id": str(cust.id)}


# Backward-compatible alias
def archive_customer(db: Session, ctx: OrgContext, cust_id: uuid.UUID) -> dict:
    return archive_or_delete_customer(db, ctx, cust_id, permanent=False)


def add_customer_address(
    db: Session,
    ctx: OrgContext,
    cust_id: uuid.UUID,
    payload: CustomerAddressInput,
) -> dict:
    repo = CustomerRepository(db, ctx.organization_id)
    cust = repo.get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")

    line1 = payload.line1.strip()
    if not line1:
        raise HTTPException(status_code=400, detail="Address line1 is required.")
    addr_state, addr_code = resolve_state_and_code(payload.state or cust.state, payload.stateCode)
    addr_pin = validate_pincode(payload.pincode)

    if payload.isDefault:
        for existing in cust.addresses:
            if existing.address_type == payload.addressType:
                existing.is_default = False

    addr = CustomerAddress(
        customer_id=cust.id,
        address_type=payload.addressType,
        label=(payload.label or payload.addressType).strip(),
        line1=line1,
        city=(payload.city or "").strip() or None,
        state=addr_state,
        state_code=addr_code,
        pincode=addr_pin or None,
        contact_person=(payload.contactPerson or "").strip() or None,
        phone=(payload.phone or "").strip() or None,
        is_default=bool(payload.isDefault),
    )
    db.add(addr)
    db.flush()
    _sync_primary_address_fields(cust, repo.list_addresses(cust.id))
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="customer.address_added",
        entity_type="customer",
        entity_id=cust.id,
        metadata={"addressType": addr.address_type},
    )
    db.commit()
    db.refresh(addr)
    return _serialize_address(addr)


def update_customer_address(
    db: Session,
    ctx: OrgContext,
    cust_id: uuid.UUID,
    addr_id: uuid.UUID,
    payload: CustomerAddressInput,
) -> dict:
    repo = CustomerRepository(db, ctx.organization_id)
    cust = repo.get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")
    addr = repo.get_address_by_id(cust.id, addr_id)
    if not addr:
        raise HTTPException(status_code=404, detail="Customer address not found")

    line1 = payload.line1.strip()
    if not line1:
        raise HTTPException(status_code=400, detail="Address line1 is required.")
    addr_state, addr_code = resolve_state_and_code(payload.state or cust.state, payload.stateCode)
    addr_pin = validate_pincode(payload.pincode)

    if payload.isDefault:
        for existing in cust.addresses:
            if existing.id != addr.id and existing.address_type == payload.addressType:
                existing.is_default = False

    addr.address_type = payload.addressType
    addr.label = (payload.label or payload.addressType).strip()
    addr.line1 = line1
    addr.city = (payload.city or "").strip() or None
    addr.state = addr_state
    addr.state_code = addr_code
    addr.pincode = addr_pin or None
    addr.contact_person = (payload.contactPerson or "").strip() or None
    addr.phone = (payload.phone or "").strip() or None
    addr.is_default = bool(payload.isDefault)

    _sync_primary_address_fields(cust, repo.list_addresses(cust.id))
    db.commit()
    db.refresh(addr)
    return _serialize_address(addr)


def delete_customer_address(
    db: Session,
    ctx: OrgContext,
    cust_id: uuid.UUID,
    addr_id: uuid.UUID,
) -> dict:
    repo = CustomerRepository(db, ctx.organization_id)
    cust = repo.get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")
    addr = repo.get_address_by_id(cust.id, addr_id)
    if not addr:
        raise HTTPException(status_code=404, detail="Customer address not found")
    db.delete(addr)
    db.flush()
    _sync_primary_address_fields(cust, repo.list_addresses(cust.id))
    db.commit()
    return {"deleted": True, "id": str(addr_id)}


def get_customer_documents(db: Session, ctx: OrgContext, cust_id: uuid.UUID) -> dict:
    from app.services.billing_service import compute_invoice_payment_metrics

    repo = CustomerRepository(db, ctx.organization_id)
    cust = repo.get_by_id(cust_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")
    invoices, quotations = repo.get_customer_documents(cust_id)
    payments = repo.get_customer_payments(cust_id)
    today_iso = datetime.now(timezone.utc).date().isoformat()
    inv_num_by_id = {inv.id: inv.invoice_number for inv in invoices}

    serialized_invoices = []
    total_invoiced = Decimal("0.00")
    total_paid = Decimal("0.00")
    outstanding_balance = Decimal("0.00")
    overdue_balance = Decimal("0.00")
    issued_count = 0
    paid_count = 0
    partial_count = 0
    outstanding_count = 0
    overdue_count = 0
    draft_count = 0
    cancelled_count = 0
    dates: list[str] = []

    for inv in invoices:
        metrics = compute_invoice_payment_metrics(inv, today_iso)
        if inv.issue_date:
            dates.append(str(inv.issue_date)[:10])
        if inv.status == "Draft":
            draft_count += 1
        elif inv.status == "Cancelled":
            cancelled_count += 1
        else:
            issued_count += 1
            gt = q2(inv.grand_total)
            ap = q2(inv.amount_paid)
            out_amt = q2(metrics["outstandingBalance"])
            total_invoiced += gt
            total_paid += ap
            outstanding_balance += out_amt
            if metrics["paymentStatus"] == "Paid":
                paid_count += 1
            elif metrics["paymentStatus"] == "Partially Paid":
                partial_count += 1
            if out_amt > Decimal("0.00"):
                outstanding_count += 1
            if metrics["isOverdue"]:
                overdue_count += 1
                overdue_balance += out_amt

        serialized_invoices.append(
            {
                "id": str(inv.id),
                "documentNumber": inv.invoice_number,
                "issueDate": inv.issue_date,
                "dueDate": inv.due_date,
                "grandTotal": float(q2(inv.grand_total)),
                "amountPaid": float(q2(inv.amount_paid)),
                "status": inv.status,
                "isGst": bool(inv.is_gst),
                "sourceQuotationId": str(inv.source_quotation_id) if inv.source_quotation_id else None,
                **metrics,
            }
        )

    serialized_quotations = []
    converted_quo_count = 0
    for q in quotations:
        if q.issue_date:
            dates.append(str(q.issue_date)[:10])
        is_converted = bool(q.converted_invoice_id or q.status == "Converted to Invoice")
        if is_converted:
            converted_quo_count += 1
        is_q_expired = bool(
            q.status == "Expired"
            or (
                q.status in ("Draft", "Sent")
                and q.valid_until
                and str(q.valid_until).strip()[:10] < today_iso
            )
        )
        serialized_quotations.append(
            {
                "id": str(q.id),
                "documentNumber": q.quotation_number,
                "issueDate": q.issue_date,
                "validUntil": q.valid_until,
                "grandTotal": float(q2(q.grand_total)),
                "status": q.status,
                "convertedInvoiceId": str(q.converted_invoice_id) if q.converted_invoice_id else None,
                "convertedInvoiceNumber": inv_num_by_id.get(q.converted_invoice_id) if q.converted_invoice_id else None,
                "isExpired": is_q_expired,
            }
        )

    serialized_payments = []
    for p, inv_num, rec_name in payments:
        if p.status == "Posted" and p.payment_date:
            dates.append(str(p.payment_date)[:10])
        serialized_payments.append(
            {
                "id": str(p.id),
                "invoiceId": str(p.invoice_id),
                "invoiceNumber": inv_num,
                "paymentDate": p.payment_date,
                "amount": float(q2(p.amount)),
                "paymentMethod": p.payment_method,
                "referenceNumber": p.reference_number or "",
                "notes": p.notes or "",
                "status": p.status,
                "recordedByName": rec_name or "System",
                "reversedAt": p.reversed_at.isoformat() if p.reversed_at else None,
                "reversalReason": p.reversal_reason or "",
                "createdAt": p.created_at.isoformat(),
            }
        )

    return {
        "customer": _serialize_customer(cust),
        "summary": {
            "totalInvoicedAmount": float(q2(total_invoiced)),
            "totalPaidAmount": float(q2(total_paid)),
            "outstandingBalance": float(q2(outstanding_balance)),
            "overdueBalance": float(q2(overdue_balance)),
            "invoiceCount": len(invoices),
            "issuedInvoiceCount": issued_count,
            "paidInvoiceCount": paid_count,
            "partiallyPaidInvoiceCount": partial_count,
            "outstandingInvoiceCount": outstanding_count,
            "overdueInvoiceCount": overdue_count,
            "draftInvoiceCount": draft_count,
            "cancelledInvoiceCount": cancelled_count,
            "quotationCount": len(quotations),
            "convertedQuotationCount": converted_quo_count,
            "paymentCount": sum(1 for p, _, _ in payments if p.status == "Posted"),
            "lastTransactionDate": max(dates) if dates else None,
        },
        "invoices": serialized_invoices,
        "quotations": serialized_quotations,
        "payments": serialized_payments,
    }


def list_products(
    db: Session,
    ctx: OrgContext,
    *,
    search: str = "",
    category: str = "",
    item_type: str = "",
    include_archived: bool = False,
    status: str = "",
) -> dict:
    repo = ProductRepository(db, ctx.organization_id)
    rows = repo.list_products(
        search=search,
        category=category,
        item_type=item_type,
        include_archived=include_archived,
        status=status,
    )
    categories = repo.list_categories()
    return {
        "categories": categories,
        "items": [_serialize_product(p) for p in rows],
    }


def create_product(db: Session, ctx: OrgContext, payload: ProductCreateRequest) -> dict:
    repo = ProductRepository(db, ctx.organization_id)
    code = payload.productCode.strip().upper()
    name = payload.productName.strip()
    if not name or not code:
        raise HTTPException(status_code=400, detail="productName, productCode, and price are required.")

    if repo.get_by_code(code):
        raise HTTPException(status_code=409, detail="A product with this code already exists.")

    clean_hsn = validate_hsn_sac(payload.hsnSac)
    valid_gst_rate = validate_gst_rate(payload.gstRate)

    cat_name = (payload.category or "General").strip() or "General"
    cat = repo.get_or_create_category(cat_name)

    prod = Product(
        organization_id=ctx.organization_id,
        category_id=cat.id,
        category_name=cat.name,
        item_type=payload.itemType,
        product_name=name,
        product_code=code,
        description=(payload.description or "").strip(),
        hsn_sac=clean_hsn,
        unit=(payload.unit or "Nos").strip(),
        price=payload.price,
        purchase_price=payload.purchasePrice,
        gst_rate=valid_gst_rate,
        tax_inclusive=payload.taxInclusive,
        is_archived=False,
    )
    db.add(prod)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A product with this code already exists.")

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="product.created",
        entity_type="product",
        entity_id=prod.id,
        metadata={"name": name, "itemType": prod.item_type},
    )
    db.commit()
    db.refresh(prod)
    return _serialize_product(prod)


def update_product(db: Session, ctx: OrgContext, prod_id: uuid.UUID, payload: ProductUpdateRequest) -> dict:
    repo = ProductRepository(db, ctx.organization_id)
    prod = repo.get_by_id(prod_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")

    if payload.productCode is not None:
        new_code = payload.productCode.strip().upper()
        if not new_code:
            raise HTTPException(status_code=400, detail="productCode cannot be empty.")
        existing = repo.get_by_code(new_code)
        if existing and existing.id != prod.id:
            raise HTTPException(status_code=409, detail="A product with this code already exists.")
        prod.product_code = new_code

    if payload.productName is not None:
        clean_name = payload.productName.strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="productName cannot be empty.")
        prod.product_name = clean_name
    if payload.itemType is not None:
        prod.item_type = payload.itemType
    if payload.description is not None:
        prod.description = payload.description.strip()
    if payload.hsnSac is not None:
        prod.hsn_sac = validate_hsn_sac(payload.hsnSac)
    if payload.unit is not None:
        prod.unit = payload.unit.strip() or "Nos"
    if payload.price is not None:
        prod.price = payload.price
    if payload.purchasePrice is not None:
        prod.purchase_price = payload.purchasePrice
    if payload.gstRate is not None:
        prod.gst_rate = validate_gst_rate(payload.gstRate)
    if payload.category is not None:
        cat_name = payload.category.strip() or "General"
        cat = repo.get_or_create_category(cat_name)
        prod.category_id = cat.id
        prod.category_name = cat.name
    if payload.taxInclusive is not None:
        prod.tax_inclusive = bool(payload.taxInclusive)
    if payload.isArchived is not None:
        prod.is_archived = bool(payload.isArchived)

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="product.updated",
        entity_type="product",
        entity_id=prod.id,
        metadata={},
    )
    db.commit()
    db.refresh(prod)
    return _serialize_product(prod)


def archive_or_delete_product(
    db: Session,
    ctx: OrgContext,
    prod_id: uuid.UUID,
    *,
    permanent: bool = False,
) -> dict:
    repo = ProductRepository(db, ctx.organization_id)
    prod = repo.get_by_id(prod_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")

    if permanent:
        if repo.is_referenced_by_documents(prod.id):
            raise HTTPException(
                status_code=409,
                detail="Product is referenced by existing invoices or quotations and cannot be permanently deleted. Archive it instead.",
            )
        db.delete(prod)
        write_audit_log(
            db,
            organization_id=ctx.organization_id,
            user_id=ctx.user.id,
            action="product.deleted",
            entity_type="product",
            entity_id=prod_id,
            metadata={"name": prod.product_name},
        )
        db.commit()
        return {"deleted": True, "id": str(prod_id)}

    prod.is_archived = True
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="product.archived",
        entity_type="product",
        entity_id=prod.id,
        metadata={},
    )
    db.commit()
    return {"archived": True, "id": str(prod.id)}


# Product Category Management
def list_product_categories(db: Session, ctx: OrgContext) -> dict:
    repo = ProductRepository(db, ctx.organization_id)
    # Ensure any distinct product.category_name strings have corresponding ProductCategory rows
    cat_names_in_products = repo.list_categories()
    existing_rows = repo.list_category_details()
    existing_lower = {c.name.lower() for c, _ in existing_rows}
    created_any = False
    for name in cat_names_in_products:
        if name.lower() not in existing_lower:
            repo.get_or_create_category(name)
            created_any = True
    if created_any:
        db.commit()
        existing_rows = repo.list_category_details()

    return {
        "items": [
            {
                "id": str(cat.id),
                "name": cat.name,
                "description": cat.description or "",
                "productCount": count,
                "createdAt": cat.created_at.isoformat() if cat.created_at else None,
            }
            for cat, count in existing_rows
        ]
    }


def create_product_category(
    db: Session,
    ctx: OrgContext,
    payload: ProductCategoryCreateRequest,
) -> dict:
    repo = ProductRepository(db, ctx.organization_id)
    clean_name = payload.name.strip()
    if len(clean_name) < 2:
        raise HTTPException(status_code=400, detail="Category name must be at least 2 characters.")
    if repo.get_category_by_name(clean_name):
        raise HTTPException(status_code=409, detail="A product category with this name already exists.")

    cat = ProductCategory(
        organization_id=ctx.organization_id,
        name=clean_name,
        description=(payload.description or "").strip() or None,
    )
    db.add(cat)
    db.flush()
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="category.created",
        entity_type="product_category",
        entity_id=cat.id,
        metadata={"name": clean_name},
    )
    db.commit()
    db.refresh(cat)
    return {
        "id": str(cat.id),
        "name": cat.name,
        "description": cat.description or "",
        "productCount": 0,
        "createdAt": cat.created_at.isoformat() if cat.created_at else None,
    }


def update_product_category(
    db: Session,
    ctx: OrgContext,
    category_id: uuid.UUID,
    payload: ProductCategoryUpdateRequest,
) -> dict:
    repo = ProductRepository(db, ctx.organization_id)
    cat = repo.get_category_by_id(category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Product category not found.")

    if payload.name is not None:
        clean_name = payload.name.strip()
        if len(clean_name) < 2:
            raise HTTPException(status_code=400, detail="Category name must be at least 2 characters.")
        conflict = repo.get_category_by_name(clean_name)
        if conflict and conflict.id != cat.id:
            raise HTTPException(status_code=409, detail="Another category with this name already exists.")
        cat.name = clean_name
        repo.sync_category_name_on_products(cat.id, clean_name)

    if payload.description is not None:
        cat.description = payload.description.strip() or None

    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="category.updated",
        entity_type="product_category",
        entity_id=cat.id,
        metadata={"name": cat.name},
    )
    db.commit()
    db.refresh(cat)
    return {
        "id": str(cat.id),
        "name": cat.name,
        "description": cat.description or "",
        "productCount": repo.count_products_in_category(cat.id),
        "createdAt": cat.created_at.isoformat() if cat.created_at else None,
    }


def delete_product_category(
    db: Session,
    ctx: OrgContext,
    category_id: uuid.UUID,
) -> dict:
    repo = ProductRepository(db, ctx.organization_id)
    cat = repo.get_category_by_id(category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Product category not found.")
    if cat.name.lower() == "general" and repo.count_products_in_category(cat.id) > 0:
        raise HTTPException(status_code=409, detail="Cannot delete the default 'General' category while products use it.")

    used_count = repo.count_products_in_category(cat.id)
    if used_count > 0:
        general = repo.get_or_create_category("General")
        repo.reassign_category_products(cat.id, general)

    db.delete(cat)
    write_audit_log(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user.id,
        action="category.deleted",
        entity_type="product_category",
        entity_id=category_id,
        metadata={"name": cat.name, "reassignedCount": used_count},
    )
    db.commit()
    return {"deleted": True, "id": str(category_id), "reassignedTo": "General" if used_count > 0 else None}
