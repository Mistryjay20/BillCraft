"""Customer (with multiple addresses), Product/Service, and Category catalog endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import OrgContext, parse_uuid, require_org_role
from app.schemas.dto import (
    CustomerAddressInput,
    CustomerCreateRequest,
    CustomerUpdateRequest,
    ProductCategoryCreateRequest,
    ProductCategoryUpdateRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
)
from app.services import catalog_service

router = APIRouter(tags=["catalog"])


@router.get("/customers")
def list_customers(
    search: str = Query(default=""),
    includeArchived: bool = Query(default=False),
    status: str = Query(default=""),
    customerType: str = Query(default=""),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return catalog_service.list_customers(
        db,
        ctx,
        search=search,
        include_archived=includeArchived,
        status=status,
        customer_type=customerType,
    )


@router.post("/customers", status_code=201)
def create_customer(
    payload: CustomerCreateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.create_customer(db, ctx, payload)


@router.get("/customers/{cust_id}")
def get_customer(
    cust_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return catalog_service.get_customer(db, ctx, parse_uuid(cust_id, "customerId"))


@router.put("/customers/{cust_id}")
def update_customer(
    cust_id: str,
    payload: CustomerUpdateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.update_customer(db, ctx, parse_uuid(cust_id, "customerId"), payload)


@router.delete("/customers/{cust_id}")
def archive_or_delete_customer(
    cust_id: str,
    permanent: bool = Query(default=False),
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.archive_or_delete_customer(
        db,
        ctx,
        parse_uuid(cust_id, "customerId"),
        permanent=permanent,
    )


@router.get("/customers/{cust_id}/documents")
def get_customer_documents(
    cust_id: str,
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return catalog_service.get_customer_documents(db, ctx, parse_uuid(cust_id, "customerId"))


@router.post("/customers/{cust_id}/addresses", status_code=201)
def add_customer_address(
    cust_id: str,
    payload: CustomerAddressInput,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.add_customer_address(db, ctx, parse_uuid(cust_id, "customerId"), payload)


@router.put("/customers/{cust_id}/addresses/{addr_id}")
def update_customer_address(
    cust_id: str,
    addr_id: str,
    payload: CustomerAddressInput,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.update_customer_address(
        db,
        ctx,
        parse_uuid(cust_id, "customerId"),
        parse_uuid(addr_id, "addressId"),
        payload,
    )


@router.delete("/customers/{cust_id}/addresses/{addr_id}")
def delete_customer_address(
    cust_id: str,
    addr_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.delete_customer_address(
        db,
        ctx,
        parse_uuid(cust_id, "customerId"),
        parse_uuid(addr_id, "addressId"),
    )


@router.get("/categories")
def list_categories(
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return catalog_service.list_product_categories(db, ctx)


@router.post("/categories", status_code=201)
def create_category(
    payload: ProductCategoryCreateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.create_product_category(db, ctx, payload)


@router.put("/categories/{cat_id}")
def update_category(
    cat_id: str,
    payload: ProductCategoryUpdateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.update_product_category(db, ctx, parse_uuid(cat_id, "categoryId"), payload)


@router.delete("/categories/{cat_id}")
def delete_category(
    cat_id: str,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin"])),
    db: Session = Depends(get_db),
):
    return catalog_service.delete_product_category(db, ctx, parse_uuid(cat_id, "categoryId"))


@router.get("/products/categories")
def list_product_categories_alias(
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return catalog_service.list_product_categories(db, ctx)


@router.get("/products")
def list_products(
    search: str = Query(default=""),
    category: str = Query(default=""),
    itemType: str = Query(default=""),
    includeArchived: bool = Query(default=False),
    status: str = Query(default=""),
    ctx: OrgContext = Depends(require_org_role()),
    db: Session = Depends(get_db),
):
    return catalog_service.list_products(
        db,
        ctx,
        search=search,
        category=category,
        item_type=itemType,
        include_archived=includeArchived,
        status=status,
    )


@router.post("/products", status_code=201)
def create_product(
    payload: ProductCreateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.create_product(db, ctx, payload)


@router.put("/products/{prod_id}")
def update_product(
    prod_id: str,
    payload: ProductUpdateRequest,
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.update_product(db, ctx, parse_uuid(prod_id, "productId"), payload)


@router.delete("/products/{prod_id}")
def archive_or_delete_product(
    prod_id: str,
    permanent: bool = Query(default=False),
    ctx: OrgContext = Depends(require_org_role(["Owner", "Admin", "Staff"])),
    db: Session = Depends(get_db),
):
    return catalog_service.archive_or_delete_product(
        db,
        ctx,
        parse_uuid(prod_id, "productId"),
        permanent=permanent,
    )
