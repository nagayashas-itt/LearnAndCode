from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.core.exceptions import ForbiddenOperationError
from database.models import Product, Store, StorefrontVisit
from database.repositories import inventory_repository, store_repository
from backend.schemas.schemas import BulkEstimateRequest, OnlineOrderCreateRequest
from backend.services.inventory_service import get_product_or_404, parse_sizes_list
from backend.services.pos_service import SaleOrderSpec, create_online_order, split_gst_inclusive
from backend.services.rule_engine import (
    get_available_stock,
    get_size_stock_map,
    has_sized_batches,
    validate_ui_visibility,
)
from backend.services.store_service import get_store_or_404


def get_public_storefront_catalog(db: Session, store_id: int) -> dict[str, Any]:
    """Return storefront configuration and Admin-enabled apparel products for public viewing."""
    store = _require_enabled_storefront(db, store_id)
    return _build_storefront_catalog(db, store, preview_mode=False)


def browse_public_storefront_catalog(db: Session, store_id: int) -> dict[str, Any]:
    """Return the public storefront catalog and log a PAGE_VISIT analytics event."""
    store = _require_enabled_storefront(db, store_id)
    store_repository.add_storefront_visit(db, StorefrontVisit(store_id=store_id, event_type="PAGE_VISIT"))
    db.commit()
    return _build_storefront_catalog(db, store, preview_mode=False)


def preview_storefront_catalog(db: Session, store_id: int) -> dict[str, Any]:
    """Allow an authenticated store Admin to preview the storefront even while disabled."""
    store = get_store_or_404(db, store_id)
    return _build_storefront_catalog(db, store, preview_mode=True)


def _require_enabled_storefront(db: Session, store_id: int) -> Store:
    store = get_store_or_404(db, store_id)
    if not store.ui_enabled:
        raise ForbiddenOperationError("Customer UI storefront is currently disabled by the store Admin")
    return store


def _build_storefront_catalog(db: Session, store: Store, preview_mode: bool) -> dict[str, Any]:
    visible_products = inventory_repository.list_visible_products_in_store(db, store.id)
    catalog_items = [_serialize_storefront_product(db, product) for product in visible_products]
    return {
        "store": _serialize_storefront_metadata(store, preview_mode),
        "products": catalog_items,
    }


def estimate_bulk_order(db: Session, store_id: int, payload: BulkEstimateRequest) -> dict[str, Any]:
    """Compute a live wholesale quote and record customer estimate or inquiry activity."""
    _, product, summary = _compute_bulk_estimate(db, store_id, payload)
    event_type = "BULK_INQUIRY" if payload.is_inquiry else "BULK_ESTIMATE"
    store_repository.add_storefront_visit(
        db,
        StorefrontVisit(
            store_id=store_id,
            product_id=product.id,
            event_type=event_type,
            requested_qty=payload.requested_qty,
            estimated_total=summary["estimated_total"],
            customer_contact=payload.customer_contact.strip(),
        ),
    )
    db.commit()
    return summary


def place_online_delivery_order(
    db: Session, store_id: int, payload: OnlineOrderCreateRequest, customer_id: Optional[int] = None
) -> dict[str, Any]:
    """Validate online delivery availability and place a tracked ONLINE order."""
    store = get_store_or_404(db, store_id)
    if not store.ui_enabled or not store.ui_allow_online_delivery:
        raise ForbiddenOperationError("Online delivery ordering is currently disabled for this store")
    return create_online_order(
        db=db,
        order=SaleOrderSpec(
            store_id=store_id,
            items=payload.items,
            payment_method=payload.payment_method.value,
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
            delivery_address=payload.delivery_address,
            actor_id=customer_id,
        ),
    )


def _serialize_storefront_metadata(store: Store, preview: bool) -> dict[str, Any]:
    return {
        "id": store.id,
        "name": store.name,
        "city": store.city,
        "address": store.address,
        "phone": store.phone,
        "ui_enabled": store.ui_enabled,
        "ui_theme_color": store.ui_theme_color,
        "ui_banner_text": store.ui_banner_text,
        "ui_layout": store.ui_layout,
        "ui_show_bulk_estimator": store.ui_show_bulk_estimator,
        "ui_allow_online_delivery": store.ui_allow_online_delivery,
        "preview_mode": preview,
    }


def _serialize_storefront_product(db: Session, product: Product) -> dict[str, Any]:
    available_qty = get_available_stock(db, product.id)
    sizes_list = parse_sizes_list(product.available_sizes or "")
    return {
        "id": product.id,
        "sku": product.sku,
        "name": product.name,
        "category": product.category,
        "selling_price": product.selling_price,
        "gst_rate": product.gst_rate,
        "image_url": product.image_url or "",
        "available_sizes": sizes_list,
        "size_stock": get_size_stock_map(db, product.id, sizes_list),
        "has_size_tracking": has_sized_batches(db, product.id),
        "available_qty": available_qty,
        "in_stock": available_qty > 0,
    }


def _compute_bulk_estimate(
    db: Session, store_id: int, payload: BulkEstimateRequest
) -> tuple[Store, Product, dict[str, Any]]:
    store = get_store_or_404(db, store_id)
    if not store.ui_enabled:
        raise ForbiddenOperationError("Storefront UI is disabled")

    product = get_product_or_404(db, store_id, payload.product_id)
    validate_ui_visibility(product)
    selected_size = (payload.selected_size or "").strip()
    available_qty = get_available_stock(db, product.id, size=selected_size)

    estimated_total = round(product.selling_price * payload.requested_qty, 2)
    taxable_amount, gst_amount = split_gst_inclusive(estimated_total, product.gst_rate)

    summary = {
        "product_id": product.id,
        "product_name": product.name,
        "selected_size": selected_size,
        "requested_qty": payload.requested_qty,
        "available_qty": available_qty,
        "in_stock": available_qty >= payload.requested_qty,
        "unit_price": product.selling_price,
        "gst_rate": product.gst_rate,
        "taxable_amount": taxable_amount,
        "gst_amount": gst_amount,
        "estimated_total": estimated_total,
        "delivery_supported": store.ui_allow_online_delivery,
    }
    return store, product, summary
