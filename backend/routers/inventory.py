from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from database.sqlalchemy_engine import get_db
from backend.core.security import assert_store_access, require_roles
from database.models import User
from backend.schemas.schemas import (
    ProductCostUpdateRequest,
    ProductCreateRequest,
    ProductSizesUpdateRequest,
    ProductSizeStockUpdateRequest,
    ProductUIVisibilityRequest,
    StockBatchCreateRequest,
    VendorCreateRequest,
    VendorProductMappingRequest,
    VendorUpdateRequest,
)
from backend.services import customer_service, inventory_service, vendor_service
from backend.services.rule_engine import get_available_stock, get_size_stock_map

router = APIRouter(prefix="/stores/{store_id}", tags=["Inventory & Multi-Vendor"])


@router.get("/vendors")
def list_vendors(
    store_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "CASHIER")),
):
    assert_store_access(current_user, store_id)
    return vendor_service.list_store_vendors(db, store_id)


@router.post("/vendors", status_code=status.HTTP_201_CREATED)
def add_vendor(
    store_id: int,
    payload: VendorCreateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    vendor = vendor_service.create_vendor(db, store_id, payload, admin_id=admin.id)
    return {"id": vendor.id, "name": vendor.name, "whatsapp_number": vendor.whatsapp_number}


@router.patch("/vendors/{vendor_id}")
def edit_vendor(
    store_id: int,
    vendor_id: int,
    payload: VendorUpdateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    vendor = vendor_service.update_vendor(db, store_id, vendor_id, payload, admin_id=admin.id)
    return {
        "id": vendor.id,
        "name": vendor.name,
        "phone": vendor.phone,
        "whatsapp_number": vendor.whatsapp_number,
        "address": vendor.address,
    }


@router.post("/vendor-mappings", status_code=status.HTTP_201_CREATED)
def map_vendor_to_product(
    store_id: int,
    payload: VendorProductMappingRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    mapping = vendor_service.upsert_vendor_product_mapping(db, store_id, payload, admin_id=admin.id)
    return {
        "id": mapping.id,
        "vendor_id": mapping.vendor_id,
        "product_id": mapping.product_id,
        "supply_price": mapping.supply_price,
        "notes": mapping.notes,
    }


@router.delete("/vendor-mappings/{vendor_id}/{product_id}")
def unmap_vendor_from_product(
    store_id: int,
    vendor_id: int,
    product_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    vendor_service.delete_vendor_product_mapping(db, store_id, vendor_id, product_id, admin_id=admin.id)
    return {"message": "Vendor unmapped from product"}


@router.get("/inventory")
def get_inventory(
    store_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "CASHIER")),
):
    assert_store_access(current_user, store_id)
    return inventory_service.list_store_inventory(db, store_id)


@router.get("/customers")
def get_store_customers(
    store_id: int,
    search_query: str = Query(default="", alias="q"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "CASHIER")),
):
    assert_store_access(current_user, store_id)
    return customer_service.list_store_customers(db, store_id, search_query)


@router.get("/customers/lookup")
def lookup_customer(
    store_id: int,
    phone: str = Query(..., min_length=4),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "CASHIER")),
):
    assert_store_access(current_user, store_id)
    matched_customer = customer_service.lookup_store_customer_by_phone(db, store_id, phone)
    return {"found": matched_customer is not None, "customer": matched_customer}


@router.post("/products", status_code=status.HTTP_201_CREATED)
def add_product(
    store_id: int,
    payload: ProductCreateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    product = inventory_service.create_product(db, store_id, payload, admin_id=admin.id)
    return {
        "id": product.id,
        "sku": product.sku,
        "name": product.name,
        "category": product.category,
        "selling_price": product.selling_price,
        "gst_rate": product.gst_rate,
        "max_discount_pct": product.max_discount_pct,
        "is_visible_on_ui": product.is_visible_on_ui,
        "image_url": product.image_url or "",
        "available_sizes": inventory_service.parse_sizes_list(product.available_sizes or ""),
    }


@router.patch("/products/{product_id}/ui-visibility")
def set_product_ui_visibility(
    store_id: int,
    product_id: int,
    payload: ProductUIVisibilityRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    product = inventory_service.update_product_ui_visibility(
        db, store_id, product_id, payload.is_visible_on_ui, admin_id=admin.id
    )
    return {"id": product.id, "name": product.name, "is_visible_on_ui": product.is_visible_on_ui}


@router.patch("/products/{product_id}/sizes")
def set_product_sizes(
    store_id: int,
    product_id: int,
    payload: ProductSizesUpdateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    product = inventory_service.update_product_sizes(
        db, store_id, product_id, payload.available_sizes, admin_id=admin.id
    )
    return {
        "id": product.id,
        "name": product.name,
        "available_sizes": inventory_service.parse_sizes_list(product.available_sizes or ""),
    }


@router.put("/products/{product_id}/size-stock")
def set_product_size_stock(
    store_id: int,
    product_id: int,
    payload: ProductSizeStockUpdateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    product = inventory_service.update_product_size_stock(db, store_id, product_id, payload, admin_id=admin.id)
    sizes_list = inventory_service.parse_sizes_list(product.available_sizes or "")
    return {
        "id": product.id,
        "name": product.name,
        "available_sizes": sizes_list,
        "available_qty": get_available_stock(db, product.id),
        "size_stock": get_size_stock_map(db, product.id, sizes_list),
    }


@router.patch("/products/{product_id}/cost-price")
def update_missing_cost(
    store_id: int,
    product_id: int,
    payload: ProductCostUpdateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    product = inventory_service.assign_missing_cost_price(
        db, store_id, product_id, payload.cost_price, admin_id=admin.id
    )
    return {
        "id": product.id,
        "name": product.name,
        "is_cost_unknown": product.is_cost_unknown,
        "estimated_cost_price": product.estimated_cost_price,
    }


@router.post("/batches", status_code=status.HTTP_201_CREATED)
def add_batch(
    store_id: int,
    payload: StockBatchCreateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    batch = inventory_service.add_stock_batch(db, store_id, payload, admin_id=admin.id)
    return {
        "id": batch.id,
        "product_id": batch.product_id,
        "vendor_id": batch.vendor_id,
        "size": batch.size or "",
        "initial_qty": batch.initial_qty,
        "remaining_qty": batch.remaining_qty,
        "cost_price": batch.cost_price,
    }


@router.get("/products/{product_id}/vendors")
def compare_product_vendors(
    store_id: int,
    product_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_roles("ADMIN")),
):
    return vendor_service.compare_product_vendors(db, store_id, product_id)
