from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.core.exceptions import ConflictError, ResourceNotFoundError, ValidationError
from backend.schemas.schemas import (
    ProductCreateRequest,
    ProductSizeStockUpdateRequest,
    StockBatchCreateRequest,
)
from backend.services.audit_service import record_audit_log
from backend.services.rule_engine import (
    check_duplicate_stock_batch,
    evaluate_low_stock_status,
    get_available_stock,
    get_size_stock_map,
    has_sized_batches,
    rank_vendors_for_product,
)
from backend.services.store_service import get_store_or_404
from database.models import Product, StockBatch
from database.repositories import inventory_repository, vendor_repository

# Conservative fallback percentage of selling price when label-only stock lacks a purchase cost.
ESTIMATED_COST_FALLBACK_RATIO = 0.75

_KEYWORD_PRODUCT_IMAGES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("t-shirt", "tshirt", "tee"), "/static/images/products/tshirt-02.jpg"),
    (("shirt",), "/static/images/products/shirt-01.jpg"),
    (("jean", "denim"), "/static/images/products/jeans-03.jpg"),
    (("kurti", "kurta"), "/static/images/products/kurti-04.jpg"),
    (("saree",), "/static/images/products/saree-05.jpg"),
    (("kid", "polo"), "/static/images/products/kids-06.jpg"),
    (("hoodie", "jacket", "winter"), "/static/images/products/jacket-07.jpg"),
    (("dupatta", "scarf"), "/static/images/products/dupatta-08.jpg"),
)

_CATEGORY_DEFAULT_IMAGES: dict[str, str] = {
    "MENSWEAR": "/static/images/products/shirt-01.jpg",
    "WOMENSWEAR": "/static/images/products/kurti-04.jpg",
    "ETHNIC_WEAR": "/static/images/products/saree-05.jpg",
    "KIDSWEAR": "/static/images/products/kids-06.jpg",
    "WINTER_WEAR": "/static/images/products/jacket-07.jpg",
    "ACCESSORIES": "/static/images/products/dupatta-08.jpg",
    "FABRICS": "/static/images/products/saree-05.jpg",
    "OTHERS": "/static/images/products/shirt-01.jpg",
}


def resolve_product_image_url(sku: str, name: str, category: str, raw_image_url: str = "") -> str:
    """Use the supplied image URL or automatically match a category/keyword apparel photo."""
    cleaned_url = (raw_image_url or "").strip()
    if cleaned_url:
        return cleaned_url

    search_text = f"{sku or ''} {name or ''}".lower()
    for keywords, image_path in _KEYWORD_PRODUCT_IMAGES:
        if any(keyword in search_text for keyword in keywords):
            return image_path
    return _CATEGORY_DEFAULT_IMAGES.get(category, "/static/images/products/shirt-01.jpg")


def parse_sizes_list(raw_sizes: str | list[str] | None) -> list[str]:
    """Normalize comma-separated or list apparel sizes while preserving first-seen order."""
    if not raw_sizes:
        return []
    tokens = raw_sizes if isinstance(raw_sizes, list) else str(raw_sizes).split(",")
    seen_lower: set[str] = set()
    cleaned_sizes: list[str] = []
    for token in tokens:
        cleaned = str(token).strip()
        if cleaned and cleaned.lower() not in seen_lower:
            seen_lower.add(cleaned.lower())
            cleaned_sizes.append(cleaned)
    return cleaned_sizes


def normalize_sizes(raw_sizes: str | list[str] | None) -> str:
    """Format apparel sizes as a canonical comma-separated string."""
    return ", ".join(parse_sizes_list(raw_sizes))


def create_product(
    db: Session, store_id: int, payload: ProductCreateRequest, admin_id: Optional[int] = None
) -> Product:
    """Register a new apparel SKU within a store."""
    get_store_or_404(db, store_id)
    cleaned_sku = payload.sku.strip()
    if inventory_repository.get_product_by_sku(db, store_id, cleaned_sku) is not None:
        raise ConflictError(f"SKU '{payload.sku}' already exists in store")

    product = Product(
        store_id=store_id,
        sku=cleaned_sku,
        name=payload.name.strip(),
        category=payload.category.value,
        selling_price=round(payload.selling_price, 2),
        gst_rate=payload.gst_rate,
        max_discount_pct=payload.max_discount_pct,
        low_stock_threshold=payload.low_stock_threshold,
        is_visible_on_ui=payload.is_visible_on_ui,
        image_url=resolve_product_image_url(
            cleaned_sku, payload.name, payload.category.value, payload.image_url
        ),
        available_sizes=normalize_sizes(payload.available_sizes),
    )
    inventory_repository.add_product(db, product)
    record_audit_log(db, store_id, admin_id, "CREATE_PRODUCT", "PRODUCT", product.id, f"Created SKU {product.sku}")
    db.commit()
    db.refresh(product)
    return product


def get_product_or_404(db: Session, store_id: int, product_id: int) -> Product:
    """Fetch a store product by ID or raise ResourceNotFoundError."""
    product = inventory_repository.get_product_in_store(db, store_id, product_id)
    if product is None:
        raise ResourceNotFoundError(f"Product {product_id} not found in store {store_id}")
    return product


def update_product_ui_visibility(
    db: Session, store_id: int, product_id: int, is_visible_on_ui: bool, admin_id: Optional[int] = None
) -> Product:
    """Toggle whether a product appears on the customer-facing storefront."""
    product = get_product_or_404(db, store_id, product_id)
    product.is_visible_on_ui = is_visible_on_ui
    record_audit_log(
        db,
        store_id,
        admin_id,
        "UPDATE_PRODUCT_UI_VISIBILITY",
        "PRODUCT",
        product.id,
        f"is_visible_on_ui={is_visible_on_ui}",
    )
    db.commit()
    db.refresh(product)
    return product


def update_product_sizes(
    db: Session, store_id: int, product_id: int, available_sizes: str | list[str], admin_id: Optional[int] = None
) -> Product:
    """Update the list of selectable apparel sizes for a product."""
    product = get_product_or_404(db, store_id, product_id)
    product.available_sizes = normalize_sizes(available_sizes)
    record_audit_log(
        db,
        store_id,
        admin_id,
        "UPDATE_PRODUCT_SIZES",
        "PRODUCT",
        product.id,
        f"available_sizes={product.available_sizes}",
    )
    db.commit()
    db.refresh(product)
    return product


def assign_missing_cost_price(
    db: Session, store_id: int, product_id: int, cost_price: float, admin_id: Optional[int] = None
) -> Product:
    """Backfill unknown purchase cost on a product and all costless active stock batches."""
    product = get_product_or_404(db, store_id, product_id)
    rounded_cost = round(cost_price, 2)
    product.is_cost_unknown = False
    product.estimated_cost_price = rounded_cost

    for batch in inventory_repository.list_costless_batches_for_product(db, product.id):
        batch.cost_price = rounded_cost

    record_audit_log(
        db, store_id, admin_id, "UPDATE_COST_PRICE", "PRODUCT", product.id, f"Assigned cost_price={cost_price:.2f}"
    )
    db.commit()
    db.refresh(product)
    return product


def add_stock_batch(
    db: Session,
    store_id: int,
    payload: StockBatchCreateRequest,
    admin_id: Optional[int] = None,
    skip_duplicate_guard: bool = False,
) -> StockBatch:
    """Receive an incoming vendor or label-only stock batch into FIFO inventory."""
    product = get_product_or_404(db, store_id, payload.product_id)
    _verify_optional_vendor(db, store_id, payload.vendor_id)

    clean_size = (payload.size or "").strip()
    if not skip_duplicate_guard:
        check_duplicate_stock_batch(db, store_id, product.id, payload.quantity, payload.vendor_id, size=clean_size)

    _ensure_size_registered_on_product(product, clean_size)
    resolved_cost = _resolve_batch_cost(product, payload.cost_price, payload.is_cost_unknown)
    batch = _build_stock_batch(store_id, product, payload, clean_size, resolved_cost)
    inventory_repository.add_stock_batch(db, batch)
    audit_details = (
        f"product={product.name}, size={clean_size or 'ALL'}, qty={payload.quantity}, "
        f"vendor_id={payload.vendor_id}, cost={resolved_cost}"
    )
    record_audit_log(db, store_id, admin_id, "ADD_STOCK_BATCH", "STOCK_BATCH", batch.id, audit_details)
    db.commit()
    db.refresh(batch)
    return batch


def deduct_fifo_stock(
    db: Session, product: Product, qty_needed: int, selected_size: str = ""
) -> tuple[list[tuple[StockBatch, int, float]], float, bool]:
    """Consume FIFO batches for a sale, scoping strictly to selected_size when sized tracking is active."""
    candidate_batches, clean_size = _select_fifo_candidate_batches(db, product.id, selected_size)
    remaining_needed = qty_needed
    allocations: list[tuple[StockBatch, int, float]] = []
    total_cost = 0.0
    used_estimated_cost = False

    for batch in candidate_batches:
        if remaining_needed <= 0:
            break
        take_qty = min(batch.remaining_qty, remaining_needed)
        batch.remaining_qty -= take_qty
        remaining_needed -= take_qty
        unit_cost, is_estimated = _resolve_batch_unit_cost(product, batch)
        used_estimated_cost = used_estimated_cost or is_estimated
        total_cost += unit_cost * take_qty
        allocations.append((batch, take_qty, unit_cost))

    if remaining_needed > 0:
        size_note = f" in size '{selected_size}'" if clean_size else ""
        raise ValidationError(f"Insufficient FIFO stock for '{product.name}'{size_note}")
    return allocations, round(total_cost, 2), used_estimated_cost


def update_product_size_stock(
    db: Session,
    store_id: int,
    product_id: int,
    payload: ProductSizeStockUpdateRequest,
    admin_id: Optional[int] = None,
) -> Product:
    """Update selectable sizes and reconcile exact inventory quantity per size."""
    product = get_product_or_404(db, store_id, product_id)
    _verify_optional_vendor(db, store_id, payload.vendor_id)

    merged_sizes = parse_sizes_list(payload.available_sizes)
    for raw_size in payload.size_quantities.keys():
        _append_size_if_missing(merged_sizes, raw_size)
    product.available_sizes = ", ".join(merged_sizes)

    if payload.size_quantities:
        _reconcile_per_size_quantities(db, store_id, product, payload)

    record_audit_log(
        db,
        store_id,
        admin_id,
        "UPDATE_SIZE_STOCK",
        "PRODUCT",
        product.id,
        f"sizes={product.available_sizes}; size_quantities={payload.size_quantities}",
    )
    db.commit()
    db.refresh(product)
    return product


def list_store_inventory(db: Session, store_id: int) -> list[dict[str, Any]]:
    """Return enriched store inventory including per-size stock, low-stock flags, and cheapest vendor."""
    get_store_or_404(db, store_id)
    products = inventory_repository.list_products_in_store(db, store_id)
    return [_serialize_inventory_product(db, product) for product in products]


def _build_stock_batch(
    store_id: int,
    product: Product,
    payload: StockBatchCreateRequest,
    clean_size: str,
    resolved_cost: Optional[float],
) -> StockBatch:
    return StockBatch(
        store_id=store_id,
        product_id=product.id,
        vendor_id=payload.vendor_id,
        size=clean_size,
        initial_qty=payload.quantity,
        remaining_qty=payload.quantity,
        cost_price=resolved_cost,
        gst_rate=payload.gst_rate if payload.gst_rate is not None else product.gst_rate,
        bill_reference=payload.bill_reference.strip(),
    )


def _select_fifo_candidate_batches(db: Session, product_id: int, selected_size: str) -> tuple[list[StockBatch], str]:
    active_batches = inventory_repository.list_active_batches_for_product(db, product_id)
    clean_size = (selected_size or "").strip().lower()
    if clean_size and has_sized_batches(db, product_id):
        matching = [batch for batch in active_batches if (batch.size or "").strip().lower() == clean_size]
        return matching, clean_size
    return active_batches, clean_size


def _resolve_batch_unit_cost(product: Product, batch: StockBatch) -> tuple[float, bool]:
    if batch.cost_price is not None:
        return float(batch.cost_price), False
    fallback = product.estimated_cost_price or round(product.selling_price * ESTIMATED_COST_FALLBACK_RATIO, 2)
    return float(fallback), True


def _verify_optional_vendor(db: Session, store_id: int, vendor_id: Optional[int]) -> None:
    if vendor_id is not None and vendor_repository.get_vendor_in_store(db, store_id, vendor_id) is None:
        raise ResourceNotFoundError("Vendor not found in this store")


def _append_size_if_missing(sizes: list[str], raw_size: str) -> bool:
    cleaned = raw_size.strip()
    if cleaned and cleaned.lower() not in {existing.lower() for existing in sizes}:
        sizes.append(cleaned)
        return True
    return False


def _ensure_size_registered_on_product(product: Product, clean_size: str) -> None:
    if not clean_size:
        return
    existing_sizes = parse_sizes_list(product.available_sizes or "")
    if _append_size_if_missing(existing_sizes, clean_size):
        product.available_sizes = ", ".join(existing_sizes)


def _resolve_batch_cost(product: Product, cost_price: Optional[float], is_cost_unknown: bool) -> Optional[float]:
    if is_cost_unknown or cost_price is None:
        product.is_cost_unknown = True
        if product.estimated_cost_price is None:
            product.estimated_cost_price = round(product.selling_price * ESTIMATED_COST_FALLBACK_RATIO, 2)
        return None
    resolved_cost = round(float(cost_price), 2)
    product.estimated_cost_price = resolved_cost
    return resolved_cost


def _reconcile_per_size_quantities(
    db: Session, store_id: int, product: Product, payload: ProductSizeStockUpdateRequest
) -> None:
    # Retire legacy un-sized active batches so per-size stock sums stay exact after switching to size tracking.
    for unsized_batch in inventory_repository.list_unsized_active_batches_for_product(db, product.id):
        unsized_batch.remaining_qty = 0

    resolved_cost = (
        round(float(payload.cost_price), 2)
        if payload.cost_price is not None
        else product.estimated_cost_price
    )
    if resolved_cost is not None:
        product.estimated_cost_price = resolved_cost

    for raw_size, raw_target in payload.size_quantities.items():
        size_label = raw_size.strip()
        if size_label:
            _apply_target_stock_for_size(
                db, store_id, product, size_label, max(0, int(raw_target)), payload.vendor_id, resolved_cost
            )


def _apply_target_stock_for_size(
    db: Session,
    store_id: int,
    product: Product,
    size_label: str,
    target_qty: int,
    vendor_id: Optional[int],
    cost_price: Optional[float],
) -> None:
    active_batches = inventory_repository.list_active_batches_for_product(db, product.id)
    matching_batches = [
        batch for batch in active_batches if (batch.size or "").strip().lower() == size_label.lower()
    ]
    current_qty = sum(batch.remaining_qty for batch in matching_batches)

    if target_qty > current_qty:
        _increase_size_stock(db, store_id, product, size_label, target_qty - current_qty, vendor_id, cost_price)
    elif target_qty < current_qty:
        _decrease_size_stock(matching_batches, current_qty - target_qty)


def _increase_size_stock(
    db: Session,
    store_id: int,
    product: Product,
    size_label: str,
    delta_qty: int,
    vendor_id: Optional[int],
    cost_price: Optional[float],
) -> None:
    inventory_repository.add_stock_batch(
        db,
        StockBatch(
            store_id=store_id,
            product_id=product.id,
            vendor_id=vendor_id,
            size=size_label,
            initial_qty=delta_qty,
            remaining_qty=delta_qty,
            cost_price=cost_price,
            gst_rate=product.gst_rate,
            bill_reference="SIZE-STOCK-SET",
        ),
    )


def _decrease_size_stock(matching_batches: list[StockBatch], qty_to_remove: int) -> None:
    remaining_reduction = qty_to_remove
    for batch in matching_batches:
        if remaining_reduction <= 0:
            break
        reduction = min(batch.remaining_qty, remaining_reduction)
        batch.remaining_qty -= reduction
        remaining_reduction -= reduction


def _serialize_inventory_product(db: Session, product: Product) -> dict[str, Any]:
    available_qty = get_available_stock(db, product.id)
    low_stock_info = evaluate_low_stock_status(product, available_qty)
    ranked_vendors = rank_vendors_for_product(db, product.id)
    sizes_list = parse_sizes_list(product.available_sizes or "")

    return {
        "id": product.id,
        "store_id": product.store_id,
        "sku": product.sku,
        "name": product.name,
        "category": product.category,
        "selling_price": product.selling_price,
        "gst_rate": product.gst_rate,
        "max_discount_pct": product.max_discount_pct,
        "low_stock_threshold": product.low_stock_threshold,
        "is_visible_on_ui": product.is_visible_on_ui,
        "image_url": resolve_product_image_url(
            product.sku, product.name, product.category, product.image_url or ""
        ),
        "available_sizes": sizes_list,
        "size_stock": get_size_stock_map(db, product.id, sizes_list),
        "has_size_tracking": has_sized_batches(db, product.id),
        "is_cost_unknown": product.is_cost_unknown,
        "estimated_cost_price": product.estimated_cost_price,
        "available_qty": available_qty,
        "is_low_stock": low_stock_info["is_low_stock"],
        "is_out_of_stock": low_stock_info["is_out_of_stock"],
        "lowest_price_vendor": ranked_vendors[0] if ranked_vendors else None,
        "vendor_count": len(ranked_vendors),
    }
