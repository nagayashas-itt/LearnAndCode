from dataclasses import dataclass
from datetime import date
from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.core.exceptions import ForbiddenOperationError, ResourceNotFoundError, ValidationError
from backend.schemas.schemas import OnlineOrderStatusEnum, SaleItemRequest, SaleReturnRequest
from backend.services.audit_service import record_audit_log
from backend.services.customer_service import resolve_or_upsert_store_customer
from backend.services.inventory_service import deduct_fifo_stock, get_product_or_404, parse_sizes_list
from backend.services.notification_service import WhatsAppNotificationService
from backend.services.rule_engine import (
    check_duplicate_sale,
    evaluate_low_stock_status,
    get_available_stock,
    rank_vendors_for_product,
    validate_cashier_discount,
    validate_return_item,
    validate_store_stock,
    validate_ui_visibility,
)
from backend.services.store_service import get_store_or_404
from database.models import Product, Sale, SaleBatchAllocation, SaleItem, StoreCustomer, User
from database.repositories import inventory_repository, sale_repository

ALLOWED_ONLINE_TRANSITIONS: dict[str, set[str]] = {
    "PLACED": {"PACKED", "CANCELLED"},
    "PACKED": {"OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"},
    "OUT_FOR_DELIVERY": {"DELIVERED", "CANCELLED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}


def split_gst_inclusive(inclusive_total: float, gst_rate: float) -> tuple[float, float]:
    """Extract (taxable_amount, gst_amount) from a GST-inclusive total so taxable + gst == inclusive_total."""
    total = round(float(inclusive_total), 2)
    if gst_rate <= 0:
        return total, 0.0
    taxable_amount = round(total / (1.0 + gst_rate / 100.0), 2)
    # Derive GST by subtraction so taxable + GST always equals the rounded billed total without penny drift.
    gst_amount = round(total - taxable_amount, 2)
    return taxable_amount, gst_amount


def list_store_sales(
    db: Session,
    store_id: int,
    channel: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Return store sales filtered optionally by channel and date window."""
    sales = sale_repository.list_sales_filtered(
        db=db,
        store_id=store_id,
        channel=channel,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )
    return [serialize_sale(sale) for sale in sales]


def list_customer_online_orders(db: Session, store_id: int, customer_id: int) -> list[dict[str, Any]]:
    """Return online orders placed by an authenticated storefront customer."""
    orders = sale_repository.list_customer_online_orders(db, store_id, customer_id)
    return [serialize_sale(order) for order in orders]


def get_online_order_details(db: Session, store_id: int, sale_id: int, current_user: User) -> dict[str, Any]:
    """Fetch a single online order after verifying ownership or authorized store staff role."""
    order = sale_repository.get_online_order_in_store(db, store_id, sale_id)
    if order is None:
        raise ResourceNotFoundError(f"Online order #{sale_id} not found")
    _assert_order_visibility(order, store_id, current_user)
    return serialize_sale(order)


def _assert_order_visibility(order: Sale, store_id: int, current_user: User) -> None:
    if current_user.role == "ADMIN":
        return
    if current_user.role == "CASHIER" and current_user.store_id == store_id:
        return
    if order.customer_id == current_user.id:
        return
    raise ForbiddenOperationError("You do not have permission to view this order")


@dataclass(frozen=True)
class SaleOrderSpec:
    """Value object bundling order details across POS and online checkout channels."""

    store_id: int
    items: list[SaleItemRequest]
    payment_method: str
    customer_name: str
    customer_phone: str = ""
    delivery_address: str = ""
    actor_id: Optional[int] = None


def create_pos_sale(db: Session, order: SaleOrderSpec) -> dict[str, Any]:
    """Create an immediate in-store POS sale (status=DELIVERED)."""
    return _create_sale_order(db, order, channel="POS", cashier_id=order.actor_id)


def create_online_order(db: Session, order: SaleOrderSpec) -> dict[str, Any]:
    """Create a storefront online delivery order (status=PLACED) for UI-visible items."""
    for line_request in order.items:
        product = get_product_or_404(db, order.store_id, line_request.product_id)
        validate_ui_visibility(product)
    return _create_sale_order(db, order, channel="ONLINE", customer_id=order.actor_id)


def _create_sale_order(
    db: Session,
    order: SaleOrderSpec,
    *,
    channel: str,
    cashier_id: Optional[int] = None,
    customer_id: Optional[int] = None,
) -> dict[str, Any]:
    get_store_or_404(db, order.store_id)
    customer_profile = resolve_or_upsert_store_customer(
        db, order.store_id, order.customer_phone, order.customer_name, order.delivery_address
    )
    sale = _create_initial_sale_record(
        db, order, customer_profile, channel, cashier_id=cashier_id, customer_id=customer_id
    )
    touched_products, total_discount, any_estimated_cost = _process_order_line_items(
        db, order.store_id, sale, order.items
    )
    _finalize_new_sale(db, order.store_id, sale, order.items, total_discount, any_estimated_cost)

    _record_sale_creation_audit(db, order.store_id, order.actor_id, channel, sale)
    alerts = _trigger_low_stock_whatsapp_alerts(db, order.store_id, touched_products)
    _notify_online_order_placed(db, order.store_id, sale)

    db.commit()
    db.refresh(sale)
    return serialize_sale(sale, alerts)


def process_sale_return(
    db: Session,
    store_id: int,
    sale_id: int,
    payload: SaleReturnRequest,
    actor_id: Optional[int] = None,
) -> dict[str, Any]:
    """Process full or partial item returns atomically, restoring FIFO batch quantities and recalculating totals."""
    sale = sale_repository.get_sale_in_store(db, store_id, sale_id)
    if sale is None:
        raise ResourceNotFoundError(f"Sale #{sale_id} not found")
    if sale.status in {"CANCELLED", "RETURNED"}:
        raise ValidationError(f"Sale #{sale_id} is already {sale.status}")

    returned_summary = _process_return_lines(db, sale, payload)
    _recalculate_sale_totals(sale)
    all_items_returned = all((sale_item.qty - sale_item.returned_qty) == 0 for sale_item in sale.items)
    if all_items_returned:
        sale.status = "RETURNED"

    audit_details = f"reason={payload.reason}; {', '.join(returned_summary)}; full_return={all_items_returned}"
    record_audit_log(db, store_id, actor_id, "PROCESS_RETURN", "SALE", sale.id, audit_details)
    db.commit()
    db.refresh(sale)
    return serialize_sale(sale)


def update_online_order_status(
    db: Session,
    store_id: int,
    sale_id: int,
    new_status: OnlineOrderStatusEnum,
    actor_id: Optional[int] = None,
) -> dict[str, Any]:
    """Transition an ONLINE delivery order along the fulfillment state machine."""
    sale = sale_repository.get_online_order_in_store(db, store_id, sale_id)
    if sale is None:
        raise ResourceNotFoundError(f"Online order #{sale_id} not found")

    allowed_next_states = ALLOWED_ONLINE_TRANSITIONS.get(sale.status, set())
    if new_status.value not in allowed_next_states:
        raise ValidationError(f"Cannot transition online order from {sale.status} to {new_status.value}")

    if new_status == OnlineOrderStatusEnum.CANCELLED:
        _cancel_online_order_items(db, sale)

    sale.status = new_status.value
    record_audit_log(db, store_id, actor_id, "UPDATE_ONLINE_ORDER_STATUS", "SALE", sale.id, f"status={sale.status}")
    alerts = _notify_online_status_update(db, store_id, sale)

    db.commit()
    db.refresh(sale)
    return serialize_sale(sale, alerts)


def serialize_sale(sale: Sale, alerts: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    """Serialize a Sale with CGST/SGST tax split and active line items."""
    cgst = round(sale.gst_amount / 2.0, 2)
    sgst = round(sale.gst_amount - cgst, 2)
    return {
        "id": sale.id,
        "store_id": sale.store_id,
        "customer_id": sale.customer_id,
        "store_customer_id": sale.store_customer_id,
        "channel": sale.channel,
        "status": sale.status,
        "payment_method": sale.payment_method,
        "customer_name": sale.customer_name,
        "customer_phone": sale.customer_phone,
        "delivery_address": sale.delivery_address,
        "subtotal": sale.subtotal,
        "discount_amount": sale.discount_amount,
        "gst_amount": sale.gst_amount,
        "cgst": cgst,
        "sgst": sgst,
        "total_amount": sale.total_amount,
        "total_cost": sale.total_cost,
        "gross_profit": sale.gross_profit,
        "has_estimated_cost": sale.has_estimated_cost,
        "created_at": sale.created_at.isoformat(),
        "items": [_serialize_sale_item(sale_item) for sale_item in sale.items],
        "alerts": alerts or [],
    }


def _create_initial_sale_record(
    db: Session,
    order: SaleOrderSpec,
    customer_profile: StoreCustomer,
    channel: str,
    *,
    cashier_id: Optional[int],
    customer_id: Optional[int],
) -> Sale:
    sale = Sale(
        store_id=order.store_id,
        cashier_id=cashier_id,
        customer_id=customer_id,
        store_customer_id=customer_profile.id,
        channel=channel,
        status="DELIVERED" if channel == "POS" else "PLACED",
        payment_method=order.payment_method,
        delivery_address=order.delivery_address.strip(),
        customer_name=customer_profile.name,
        customer_phone=customer_profile.phone,
    )
    return sale_repository.add_sale(db, sale)


def _finalize_new_sale(
    db: Session,
    store_id: int,
    sale: Sale,
    items_req: list[SaleItemRequest],
    total_discount: float,
    any_estimated_cost: bool,
) -> None:
    db.flush()
    db.refresh(sale)
    sale.discount_amount = round(total_discount, 2)
    sale.has_estimated_cost = any_estimated_cost
    _recalculate_sale_totals(sale)
    if items_req:
        check_duplicate_sale(
            db, store_id, sale.total_amount, items_req[0].product_id, items_req[0].qty, exclude_sale_id=sale.id
        )


def _record_sale_creation_audit(
    db: Session, store_id: int, actor_id: Optional[int], channel: str, sale: Sale
) -> None:
    details = f"status={sale.status}, total={sale.total_amount:.2f}, profit={sale.gross_profit:.2f}"
    record_audit_log(db, store_id, actor_id, f"CREATE_{channel}_SALE", "SALE", sale.id, details)


def _process_return_lines(db: Session, sale: Sale, payload: SaleReturnRequest) -> list[str]:
    items_by_id = {sale_item.id: sale_item for sale_item in sale.items}
    returned_summary: list[str] = []
    for return_request in payload.items:
        sale_item = items_by_id.get(return_request.sale_item_id)
        if sale_item is None:
            raise ResourceNotFoundError(f"Sale item {return_request.sale_item_id} not in sale")
        validate_return_item(sale_item, return_request.qty_to_return)
        _apply_item_return(db, sale_item, return_request.qty_to_return)
        returned_summary.append(f"item={sale_item.id}:qty={return_request.qty_to_return}")
    return returned_summary


def _serialize_sale_item(sale_item: SaleItem) -> dict[str, Any]:
    return {
        "id": sale_item.id,
        "product_id": sale_item.product_id,
        "product_name": sale_item.product.name if sale_item.product else str(sale_item.product_id),
        "qty": sale_item.qty,
        "returned_qty": sale_item.returned_qty,
        "active_qty": sale_item.qty - sale_item.returned_qty,
        "selected_size": sale_item.selected_size or "",
        "unit_price": sale_item.unit_price,
        "discount_pct": sale_item.discount_pct,
        "gst_rate": sale_item.gst_rate,
        "gst_amount": sale_item.gst_amount,
        "line_total": sale_item.line_total,
        "cost_amount": sale_item.cost_amount,
        "gross_profit": sale_item.gross_profit,
    }


def _process_order_line_items(
    db: Session,
    store_id: int,
    sale: Sale,
    items_req: list[SaleItemRequest],
) -> tuple[list[Product], float, bool]:
    touched_products: list[Product] = []
    discount_total = 0.0
    any_estimated_cost = False

    for line_request in items_req:
        product, chosen_size = _validate_line_item(db, store_id, line_request)
        allocations, line_cost, used_estimated_cost = deduct_fifo_stock(db, product, line_request.qty, chosen_size)
        any_estimated_cost = any_estimated_cost or used_estimated_cost
        discount_total += _create_sale_item_with_allocations(
            db, sale, product, line_request, chosen_size, allocations, line_cost
        )
        touched_products.append(product)

    return touched_products, discount_total, any_estimated_cost


def _create_sale_item_with_allocations(
    db: Session,
    sale: Sale,
    product: Product,
    line_request: SaleItemRequest,
    chosen_size: str,
    allocations: list[tuple[Any, int, float]],
    line_cost: float,
) -> float:
    gross_line = product.selling_price * line_request.qty
    discount_amount = round(gross_line * (line_request.discount_pct / 100.0), 2)
    line_total = round(gross_line - discount_amount, 2)
    taxable_amount, gst_amount = split_gst_inclusive(line_total, product.gst_rate)

    sale_item = SaleItem(
        sale_id=sale.id,
        product_id=product.id,
        qty=line_request.qty,
        returned_qty=0,
        selected_size=chosen_size,
        unit_price=product.selling_price,
        discount_pct=line_request.discount_pct,
        gst_rate=product.gst_rate,
        gst_amount=gst_amount,
        line_total=line_total,
        cost_amount=line_cost,
        gross_profit=round(taxable_amount - line_cost, 2),
    )
    sale_repository.add_sale_item(db, sale_item)
    _record_batch_allocations(db, sale_item.id, allocations)
    return discount_amount


def _record_batch_allocations(db: Session, sale_item_id: int, allocations: list[tuple[Any, int, float]]) -> None:
    for batch, deducted_qty, unit_cost in allocations:
        sale_repository.add_sale_batch_allocation(
            db,
            SaleBatchAllocation(
                sale_item_id=sale_item_id,
                batch_id=batch.id,
                qty_deducted=deducted_qty,
                qty_returned=0,
                unit_cost=unit_cost,
            ),
        )


def _validate_line_item(
    db: Session,
    store_id: int,
    line_request: SaleItemRequest,
) -> tuple[Product, str]:
    product = get_product_or_404(db, store_id, line_request.product_id)
    validate_cashier_discount(product, line_request.discount_pct)

    chosen_size = line_request.selected_size.strip()
    available_sizes = parse_sizes_list(product.available_sizes or "")
    if chosen_size and available_sizes and chosen_size.lower() not in {size.lower() for size in available_sizes}:
        raise ValidationError(
            f"Size '{chosen_size}' is currently unavailable for '{product.name}' "
            f"(Available: {', '.join(available_sizes)})"
        )

    available_qty = get_available_stock(db, product.id, size=chosen_size)
    stock_label = f"{product.name} (Size {chosen_size})" if chosen_size else product.name
    validate_store_stock(available_qty, line_request.qty, stock_label)
    return product, chosen_size


def _recalculate_sale_totals(sale: Sale) -> None:
    active_items = [item for item in sale.items if (item.qty - item.returned_qty) > 0]
    sale.subtotal = round(sum(item.line_total - item.gst_amount for item in active_items), 2)
    sale.gst_amount = round(sum(item.gst_amount for item in active_items), 2)
    sale.total_amount = round(sum(item.line_total for item in active_items), 2)
    sale.total_cost = round(sum(item.cost_amount for item in active_items), 2)
    sale.gross_profit = round(sale.subtotal - sale.total_cost, 2)


def _restore_allocations_for_return(db: Session, sale_item: SaleItem, qty_to_return: int) -> float:
    """Restore returned units to original FIFO batches in LIFO order and return the restored cost."""
    # Iterating allocations in reverse restores newer batches first so the oldest stock remains at the front of FIFO.
    remaining_restore = qty_to_return
    restored_cost = 0.0
    for allocation in reversed(sale_item.allocations):
        if remaining_restore <= 0:
            break
        returnable_from_alloc = allocation.qty_deducted - allocation.qty_returned
        if returnable_from_alloc <= 0:
            continue
        put_back_qty = min(returnable_from_alloc, remaining_restore)
        allocation.qty_returned += put_back_qty
        remaining_restore -= put_back_qty
        restored_cost += put_back_qty * allocation.unit_cost
        batch = inventory_repository.get_stock_batch_by_id(db, allocation.batch_id)
        if batch is not None:
            batch.remaining_qty += put_back_qty
    return round(restored_cost, 2)


def _apply_item_return(db: Session, sale_item: SaleItem, qty_to_return: int) -> None:
    """Restore returned batch cost and recompute net GST, revenue, and gross profit on remaining active units."""
    restored_cost = _restore_allocations_for_return(db, sale_item, qty_to_return)
    sale_item.returned_qty += qty_to_return

    active_qty = sale_item.qty - sale_item.returned_qty
    unit_inclusive = round(sale_item.unit_price * (1.0 - sale_item.discount_pct / 100.0), 4)
    new_line_total = round(unit_inclusive * active_qty, 2)
    new_taxable, new_gst = split_gst_inclusive(new_line_total, sale_item.gst_rate)

    sale_item.gst_amount = new_gst
    sale_item.line_total = new_line_total
    sale_item.cost_amount = round(max(0.0, sale_item.cost_amount - restored_cost), 2)
    sale_item.gross_profit = round(new_taxable - sale_item.cost_amount, 2)


def _cancel_online_order_items(db: Session, sale: Sale) -> None:
    for sale_item in sale.items:
        qty_left = sale_item.qty - sale_item.returned_qty
        if qty_left <= 0:
            continue
        _restore_allocations_for_return(db, sale_item, qty_left)
        sale_item.returned_qty += qty_left
        sale_item.gst_amount = 0.0
        sale_item.line_total = 0.0
        sale_item.cost_amount = 0.0
        sale_item.gross_profit = 0.0
    _recalculate_sale_totals(sale)


def _trigger_low_stock_whatsapp_alerts(
    db: Session, store_id: int, checked_products: list[Product]
) -> list[dict[str, Any]]:
    """Send a low-stock WhatsApp alert pointing to the cheapest vendor for any depleted SKU."""
    notifier = WhatsAppNotificationService(db)
    alerts: list[dict[str, Any]] = []
    for product in checked_products:
        available_qty = get_available_stock(db, product.id)
        if not evaluate_low_stock_status(product, available_qty)["is_low_stock"]:
            continue
        ranked_vendors = rank_vendors_for_product(db, product.id)
        cheapest_vendor = ranked_vendors[0] if ranked_vendors else None
        vendor_note = (
            f"Lowest-price vendor: {cheapest_vendor['vendor_name']} @ Rs.{cheapest_vendor['latest_cost_price']:.2f}"
            if cheapest_vendor
            else "No linked vendor yet"
        )
        phone = cheapest_vendor["whatsapp_number"] if cheapest_vendor else ""
        message = (
            f"[VyaparTrack Low-Stock Alert] Store #{store_id}: '{product.name}' only {available_qty} left. "
            f"{vendor_note}"
        )
        alerts.append(notifier.send(store_id, "LOW_STOCK_ALERT", phone, message))
    return alerts


def _notify_online_order_placed(db: Session, store_id: int, sale: Sale) -> None:
    if sale.channel != "ONLINE" or not sale.customer_phone:
        return
    notifier = WhatsAppNotificationService(db)
    notifier.send(
        store_id,
        "ONLINE_ORDER_PLACED",
        sale.customer_phone,
        f"Hi {sale.customer_name}, your VyaparTrack order #{sale.id} (Rs.{sale.total_amount:.2f}) has been PLACED!",
    )


def _notify_online_status_update(db: Session, store_id: int, sale: Sale) -> list[dict[str, Any]]:
    if not sale.customer_phone:
        return []
    notifier = WhatsAppNotificationService(db)
    return [
        notifier.send(
            store_id,
            "ONLINE_ORDER_STATUS",
            sale.customer_phone,
            f"Hi {sale.customer_name}, your VyaparTrack order #{sale.id} status is now: {sale.status}.",
        )
    ]
