from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.core.exceptions import ResourceNotFoundError
from backend.services.inventory_service import get_product_or_404
from backend.services.notification_service import WhatsAppNotificationService, build_whatsapp_link
from backend.services.rule_engine import evaluate_low_stock_status, get_available_stock, rank_vendors_for_product
from backend.services.store_service import get_store_or_404
from database.models import Product, Sale, StorefrontVisit
from database.repositories import inventory_repository, sale_repository, store_repository

MIN_REORDER_BATCH_QTY = 10
SLOW_MOVING_STOCK_THRESHOLD = 30
ACTIVE_ONLINE_ORDER_STATUSES = {"PLACED", "PACKED", "OUT_FOR_DELIVERY"}


def get_daily_logistics_summary(
    db: Session, store_id: int, target_date: Optional[date] = None
) -> dict[str, Any]:
    """Build daily sales, gross profit, online delivery counts, low-stock alerts, and business insights."""
    get_store_or_404(db, store_id)
    target_day = target_date or date.today()
    day_start = datetime(target_day.year, target_day.month, target_day.day, 0, 0, 0)
    day_end = datetime(target_day.year, target_day.month, target_day.day, 23, 59, 59)

    sales = sale_repository.list_sales_in_range(db, store_id, day_start, day_end)
    valid_sales = [sale for sale in sales if sale.status not in {"CANCELLED", "RETURNED"}]
    visits = store_repository.list_visits_in_range(db, store_id, day_start, day_end)
    incoming_batches = inventory_repository.list_batches_received_in_range(db, store_id, day_start, day_end)
    products = inventory_repository.list_products_in_store(db, store_id)

    low_stock_items, missing_cost_items = _collect_inventory_exceptions(db, products)
    insights = _build_business_insights(db, products, valid_sales, low_stock_items, missing_cost_items)

    return {
        "store_id": store_id,
        "date": target_day.isoformat(),
        **_summarize_daily_sales(valid_sales),
        **_summarize_storefront_visits(visits),
        "incoming_batches_today": len(incoming_batches),
        "low_stock_items": low_stock_items,
        "missing_cost_items": missing_cost_items,
        "business_insights": insights,
    }


def generate_vendor_whatsapp_order(
    db: Session, store_id: int, product_id: int, reorder_qty: int
) -> dict[str, Any]:
    """Select the lowest-cost vendor for a product and log a WhatsApp reorder message."""
    product = get_product_or_404(db, store_id, product_id)
    ranked_vendors = rank_vendors_for_product(db, product.id)
    if not ranked_vendors:
        raise ResourceNotFoundError(f"No vendor or supply quote found for '{product.name}'")

    cheapest_vendor = ranked_vendors[0]
    message = (
        f"Hello {cheapest_vendor['vendor_name']}, please supply {reorder_qty} units of '{product.name}' "
        f"(SKU: {product.sku}) for Store #{store_id} at ~Rs.{cheapest_vendor['latest_cost_price']:.2f}/unit."
    )
    notifier = WhatsAppNotificationService(db)
    delivery_result = notifier.send(
        store_id, "VENDOR_RESTOCK_ORDER", cheapest_vendor["whatsapp_number"], message
    )
    db.commit()
    delivery_result["vendor"] = cheapest_vendor
    return delivery_result


def _summarize_daily_sales(valid_sales: list[Sale]) -> dict[str, Any]:
    return {
        "total_sales_count": len(valid_sales),
        "pos_sales_count": sum(1 for sale in valid_sales if sale.channel == "POS"),
        "online_orders_count": sum(1 for sale in valid_sales if sale.channel == "ONLINE"),
        "pending_online_deliveries": sum(
            1 for sale in valid_sales if sale.channel == "ONLINE" and sale.status in ACTIVE_ONLINE_ORDER_STATUSES
        ),
        "total_taxable_revenue": round(sum(sale.subtotal for sale in valid_sales), 2),
        "total_gst_collected": round(sum(sale.gst_amount for sale in valid_sales), 2),
        "total_billed_amount": round(sum(sale.total_amount for sale in valid_sales), 2),
        "total_cogs": round(sum(sale.total_cost for sale in valid_sales), 2),
        "gross_profit": round(sum(sale.gross_profit for sale in valid_sales), 2),
    }


def _summarize_storefront_visits(visits: list[StorefrontVisit]) -> dict[str, int]:
    return {
        "website_visitors": sum(1 for visit in visits if visit.event_type == "PAGE_VISIT"),
        "bulk_order_intents": sum(
            1 for visit in visits if visit.event_type in {"BULK_ESTIMATE", "BULK_INQUIRY"}
        ),
    }


def _collect_inventory_exceptions(
    db: Session, products: list[Product]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    low_stock_items: list[dict[str, Any]] = []
    missing_cost_items: list[dict[str, Any]] = []

    for product in products:
        available_qty = get_available_stock(db, product.id)
        low_status = evaluate_low_stock_status(product, available_qty)
        if low_status["is_low_stock"]:
            low_stock_items.append(_build_low_stock_alert_item(db, product, available_qty))
        if product.is_cost_unknown:
            missing_cost_items.append(_build_missing_cost_item(product))

    return low_stock_items, missing_cost_items


def _build_low_stock_alert_item(db: Session, product: Product, available_qty: int) -> dict[str, Any]:
    ranked_vendors = rank_vendors_for_product(db, product.id)
    cheapest_vendor = ranked_vendors[0] if ranked_vendors else None
    reorder_qty = max(product.low_stock_threshold * 2 - available_qty, MIN_REORDER_BATCH_QTY)

    whatsapp_link = ""
    if cheapest_vendor is not None:
        message = (
            f"Hi {cheapest_vendor['vendor_name']}, please supply {reorder_qty} units of '{product.name}' "
            f"(last cost Rs.{cheapest_vendor['latest_cost_price']:.2f})."
        )
        whatsapp_link = build_whatsapp_link(cheapest_vendor["whatsapp_number"], message)

    return {
        "product_id": product.id,
        "product_name": product.name,
        "available_qty": available_qty,
        "threshold": product.low_stock_threshold,
        "lowest_price_vendor": cheapest_vendor,
        "whatsapp_reorder_link": whatsapp_link,
    }


def _build_missing_cost_item(product: Product) -> dict[str, Any]:
    return {
        "product_id": product.id,
        "product_name": product.name,
        "selling_price": product.selling_price,
        "estimated_cost_price": product.estimated_cost_price,
    }


def _build_business_insights(
    db: Session,
    products: list[Product],
    valid_sales: list[Sale],
    low_stock_items: list[dict[str, Any]],
    missing_cost_items: list[dict[str, Any]],
) -> list[str]:
    insights = [
        insight
        for insight in (
            _find_top_profit_insight(valid_sales),
            _find_restock_priority_insight(low_stock_items),
            _find_missing_cost_insight(missing_cost_items),
            _find_slow_moving_insight(db, products, valid_sales),
        )
        if insight is not None
    ]
    return insights or ["Operations look healthy across inventory, vendor pricing, and daily sales."]


def _find_top_profit_insight(valid_sales: list[Sale]) -> Optional[str]:
    profit_by_product: dict[str, float] = {}
    for sale in valid_sales:
        for sale_item in sale.items:
            if (sale_item.qty - sale_item.returned_qty) <= 0:
                continue
            product_name = sale_item.product.name if sale_item.product else str(sale_item.product_id)
            profit_by_product[product_name] = profit_by_product.get(product_name, 0.0) + sale_item.gross_profit
    if not profit_by_product:
        return None
    top_name, top_profit = max(profit_by_product.items(), key=lambda entry: entry[1])
    return f"Top gross-profit earner today: '{top_name}' (Rs.{top_profit:.2f})."


def _find_restock_priority_insight(low_stock_items: list[dict[str, Any]]) -> Optional[str]:
    if not low_stock_items:
        return None
    priority_item = low_stock_items[0]
    cheapest_vendor = priority_item["lowest_price_vendor"]
    if cheapest_vendor is not None:
        return (
            f"Restock priority: '{priority_item['product_name']}' ({priority_item['available_qty']} left) — "
            f"lowest cost vendor is {cheapest_vendor['vendor_name']} at Rs.{cheapest_vendor['latest_cost_price']:.2f}."
        )
    return f"{len(low_stock_items)} product(s) are low on stock and need vendor linking."


def _find_missing_cost_insight(missing_cost_items: list[dict[str, Any]]) -> Optional[str]:
    if not missing_cost_items:
        return None
    return (
        f"{len(missing_cost_items)} label-only product(s) lack recorded purchase cost prices—"
        "update them for exact profit."
    )


def _find_slow_moving_insight(db: Session, products: list[Product], valid_sales: list[Sale]) -> Optional[str]:
    sold_product_ids = {
        sale_item.product_id
        for sale in valid_sales
        for sale_item in sale.items
        if (sale_item.qty - sale_item.returned_qty) > 0
    }
    for product in products:
        if product.id not in sold_product_ids and get_available_stock(db, product.id) >= SLOW_MOVING_STOCK_THRESHOLD:
            return f"Slow-moving check: '{product.name}' has high stock sitting idle today."
    return None
