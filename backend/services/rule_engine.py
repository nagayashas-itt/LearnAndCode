from datetime import timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.core.config import DUPLICATE_WINDOW_SECONDS
from backend.core.exceptions import ConflictError, ResourceNotFoundError, ValidationError
from database.models import Product, SaleItem, StockBatch, VendorProduct, utcnow
from database.repositories import inventory_repository, sale_repository, vendor_repository

WEEKLY_DEMAND_ALERT_RATIO = 0.20


def has_sized_batches(db: Session, product_id: int) -> bool:
    """Return True when the product tracks stock in size-specific batches."""
    return inventory_repository.has_sized_batches(db, product_id)


def get_available_stock(db: Session, product_id: int, size: str = "") -> int:
    """Sum remaining active batch stock for a product, filtered by size when sized tracking applies."""
    active_batches = inventory_repository.list_active_batches_for_product(db, product_id)
    normalized_size = size.strip().lower()
    if normalized_size and has_sized_batches(db, product_id):
        return sum(
            batch.remaining_qty
            for batch in active_batches
            if (batch.size or "").strip().lower() == normalized_size
        )
    return sum(batch.remaining_qty for batch in active_batches)


def get_size_stock_map(db: Session, product_id: int, configured_sizes: list[str]) -> dict[str, int]:
    """Build {size_label: available_qty} for configured apparel sizes and any stocked extra sizes."""
    active_batches = inventory_repository.list_active_batches_for_product(db, product_id)
    uses_sized_batches = has_sized_batches(db, product_id)
    total_qty = sum(batch.remaining_qty for batch in active_batches)
    size_quantities: dict[str, int] = {}

    if not uses_sized_batches:
        for size_label in configured_sizes:
            cleaned_size = size_label.strip()
            if cleaned_size:
                size_quantities[cleaned_size] = total_qty
        return size_quantities

    for size_label in configured_sizes:
        cleaned_size = size_label.strip()
        if cleaned_size:
            size_quantities[cleaned_size] = sum(
                batch.remaining_qty
                for batch in active_batches
                if (batch.size or "").strip().lower() == cleaned_size.lower()
            )

    seen_lower = {size_key.lower() for size_key in size_quantities}
    for batch in active_batches:
        batch_size = (batch.size or "").strip()
        if batch_size and batch_size.lower() not in seen_lower:
            size_quantities[batch_size] = size_quantities.get(batch_size, 0) + batch.remaining_qty
            seen_lower.add(batch_size.lower())

    return size_quantities


def validate_cashier_discount(product: Product, requested_discount_pct: float) -> None:
    """Reject any sale line item whose discount exceeds the Admin-configured ceiling."""
    if requested_discount_pct > product.max_discount_pct:
        raise ValidationError(
            f"Discount {requested_discount_pct:.2f}% for '{product.name}' exceeds "
            f"Admin limit of {product.max_discount_pct:.2f}%"
        )


def validate_store_stock(available_qty: int, requested_qty: int, product_name: str) -> None:
    """Ensure requested sale quantity does not exceed live store stock."""
    if requested_qty > available_qty:
        raise ValidationError(
            f"Insufficient stock for '{product_name}': available={available_qty}, requested={requested_qty}"
        )


def validate_ui_visibility(product: Product) -> None:
    """Block customer storefront access to products hidden by the store Admin."""
    if not product.is_visible_on_ui:
        raise ResourceNotFoundError(
            f"Product '{product.name}' is not enabled for customer storefront display"
        )


def check_duplicate_stock_batch(
    db: Session,
    store_id: int,
    product_id: int,
    quantity: int,
    vendor_id: Optional[int],
    size: str = "",
) -> None:
    """Guard against accidental duplicate stock batch submissions inside the safety window."""
    cutoff = utcnow() - timedelta(seconds=DUPLICATE_WINDOW_SECONDS)
    duplicate = inventory_repository.find_matching_recent_batch(
        db=db,
        store_id=store_id,
        product_id=product_id,
        quantity=quantity,
        vendor_id=vendor_id,
        size=size,
        since=cutoff,
    )
    if duplicate is not None:
        raise ConflictError("Duplicate stock batch entry detected within duplicate guard window")


def check_duplicate_sale(
    db: Session,
    store_id: int,
    total_amount: float,
    first_product_id: int,
    first_qty: int,
    exclude_sale_id: Optional[int] = None,
) -> None:
    """Guard against accidental duplicate sale submissions with matching amount and leading item."""
    cutoff = utcnow() - timedelta(seconds=DUPLICATE_WINDOW_SECONDS)
    recent_sales = sale_repository.list_recent_sales_since(
        db=db,
        store_id=store_id,
        since=cutoff,
        exclude_sale_id=exclude_sale_id,
    )
    for sale in recent_sales:
        if abs(sale.total_amount - total_amount) < 0.01 and sale.items:
            leading_item = sale.items[0]
            if leading_item.product_id == first_product_id and leading_item.qty == first_qty:
                raise ConflictError("Duplicate sale transaction detected within duplicate guard window")


def validate_return_item(sale_item: SaleItem, qty_to_return: int) -> None:
    """Ensure returned quantity does not exceed remaining returnable units on the sale line."""
    returnable_qty = sale_item.qty - sale_item.returned_qty
    if qty_to_return > returnable_qty:
        raise ValidationError(
            f"Cannot return {qty_to_return} units; only {returnable_qty} unit(s) remain returnable"
        )


def rank_vendors_for_product(db: Session, product_id: int) -> list[dict[str, Any]]:
    """Rank all vendors supplying or mapped to a product from lowest to highest latest cost."""
    priced_batches = inventory_repository.list_priced_vendor_batches_for_product(db, product_id)
    latest_batch_by_vendor: dict[int, StockBatch] = {}
    for batch in priced_batches:
        if batch.vendor_id not in latest_batch_by_vendor:
            latest_batch_by_vendor[batch.vendor_id] = batch

    mappings = vendor_repository.list_vendor_mappings_for_product(db, product_id)
    mapping_by_vendor: dict[int, VendorProduct] = {mapping.vendor_id: mapping for mapping in mappings}

    candidate_vendor_ids = set(latest_batch_by_vendor.keys()) | set(mapping_by_vendor.keys())
    ranked: list[dict[str, Any]] = []

    for vendor_id in candidate_vendor_ids:
        entry = _build_vendor_ranking_entry(
            db=db,
            vendor_id=vendor_id,
            latest_batch=latest_batch_by_vendor.get(vendor_id),
            mapping=mapping_by_vendor.get(vendor_id),
            all_batches=priced_batches,
        )
        if entry is not None:
            ranked.append(entry)

    ranked.sort(key=lambda row: row["latest_cost_price"])
    for index, vendor_row in enumerate(ranked):
        vendor_row["is_lowest_price"] = index == 0
    return ranked


def _build_vendor_ranking_entry(
    db: Session,
    vendor_id: int,
    latest_batch: Optional[StockBatch],
    mapping: Optional[VendorProduct],
    all_batches: list[StockBatch],
) -> Optional[dict[str, Any]]:
    vendor = vendor_repository.get_vendor_by_id(db, vendor_id)
    if vendor is None:
        return None

    vendor_batches = [batch for batch in all_batches if batch.vendor_id == vendor_id]
    remaining_qty = sum(batch.remaining_qty for batch in vendor_batches)
    batches_count = len(vendor_batches)

    latest_price, last_activity_at = _resolve_latest_vendor_price(latest_batch, mapping)
    avg_cost = (
        round(sum(float(batch.cost_price) for batch in vendor_batches) / batches_count, 2)
        if batches_count > 0
        else round(latest_price, 2)
    )
    return {
        "vendor_id": vendor.id,
        "vendor_name": vendor.name,
        "whatsapp_number": vendor.whatsapp_number or vendor.phone,
        "latest_cost_price": round(latest_price, 2),
        "avg_cost_price": avg_cost,
        "batches_supplied": batches_count,
        "is_mapped": mapping is not None,
        "remaining_qty": remaining_qty,
        "last_supplied_at": last_activity_at.isoformat(),
    }


def _resolve_latest_vendor_price(
    latest_batch: Optional[StockBatch], mapping: Optional[VendorProduct]
) -> tuple[float, Any]:
    """Choose the fresher unit price between an explicit supplier quote and the latest batch invoice."""
    if mapping and latest_batch:
        if mapping.updated_at >= latest_batch.received_at:
            return float(mapping.supply_price), mapping.updated_at
        return float(latest_batch.cost_price), latest_batch.received_at
    if mapping:
        return float(mapping.supply_price), mapping.updated_at
    return float(latest_batch.cost_price), latest_batch.received_at


def evaluate_low_stock_status(
    product: Product, available_qty: int, avg_weekly_demand: float = 0.0
) -> dict[str, Any]:
    """Evaluate out-of-stock, fixed threshold, and 20%-of-weekly-demand low-stock triggers."""
    demand_floor = avg_weekly_demand * WEEKLY_DEMAND_ALERT_RATIO if avg_weekly_demand > 0 else 0.0
    is_out_of_stock = available_qty == 0
    is_below_threshold = available_qty < product.low_stock_threshold
    is_below_demand_floor = avg_weekly_demand > 0 and available_qty < demand_floor
    return {
        "is_low_stock": is_out_of_stock or is_below_threshold or is_below_demand_floor,
        "is_out_of_stock": is_out_of_stock,
        "available_qty": available_qty,
        "threshold": product.low_stock_threshold,
    }
