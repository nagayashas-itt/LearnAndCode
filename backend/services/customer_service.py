from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.core.exceptions import ValidationError
from backend.services.store_service import get_store_or_404
from database.models import StoreCustomer, utcnow
from database.repositories import sale_repository

MIN_PHONE_DIGITS = 10


def normalize_customer_phone(raw_phone: str) -> tuple[str, str]:
    """Validate a compulsory phone number and return (10-digit canonical key, display phone)."""
    digits = "".join(char for char in (raw_phone or "") if char.isdigit())
    if len(digits) < MIN_PHONE_DIGITS:
        raise ValidationError("Customer phone number is compulsory (enter at least 10 digits)")
    # Key on the trailing 10 digits so '+91 98765-43210' and '9876543210' map to one profile.
    canonical_phone_key = digits[-MIN_PHONE_DIGITS:]
    display_phone = (raw_phone or "").strip() or digits
    return canonical_phone_key, display_phone


def resolve_or_upsert_store_customer(
    db: Session,
    store_id: int,
    raw_phone: str,
    customer_name: str,
    delivery_address: str = "",
) -> StoreCustomer:
    """Reuse a single StoreCustomer record per normalized phone number across repeat purchases."""
    phone_key, display_phone = normalize_customer_phone(raw_phone)
    cleaned_name = (customer_name or "").strip()
    cleaned_address = (delivery_address or "").strip()

    customer = sale_repository.get_store_customer_by_phone_key(db, store_id, phone_key)
    if customer is None:
        return sale_repository.add_store_customer(
            db,
            StoreCustomer(
                store_id=store_id,
                phone_key=phone_key,
                phone=display_phone,
                name=cleaned_name or "Walk-in Customer",
                last_delivery_address=cleaned_address,
                updated_at=utcnow(),
            ),
        )

    _update_existing_customer_profile(customer, display_phone, cleaned_name, cleaned_address)
    db.flush()
    return customer


def _update_existing_customer_profile(
    customer: StoreCustomer, display_phone: str, cleaned_name: str, cleaned_address: str
) -> None:
    customer.phone = display_phone
    if cleaned_name and cleaned_name.lower() != "walk-in customer":
        customer.name = cleaned_name
    if cleaned_address:
        customer.last_delivery_address = cleaned_address
    customer.updated_at = utcnow()


def lookup_store_customer_by_phone(db: Session, store_id: int, raw_phone: str) -> Optional[dict[str, Any]]:
    """Find an existing customer profile and lifetime stats by phone number within a store."""
    digits = "".join(char for char in (raw_phone or "") if char.isdigit())
    if len(digits) < MIN_PHONE_DIGITS:
        return None
    phone_key = digits[-MIN_PHONE_DIGITS:]
    customer = sale_repository.get_store_customer_by_phone_key(db, store_id, phone_key)
    return _build_customer_summary(db, customer) if customer else None


def list_store_customers(db: Session, store_id: int, search_query: str = "") -> list[dict[str, Any]]:
    """List store customers with purchase totals, optionally filtered by name or phone."""
    get_store_or_404(db, store_id)
    customers = sale_repository.list_store_customers(db, store_id)
    summaries = [_build_customer_summary(db, customer) for customer in customers]

    normalized_query = (search_query or "").strip().lower()
    if not normalized_query:
        return summaries

    return [
        customer_row
        for customer_row in summaries
        if normalized_query in customer_row["name"].lower()
        or normalized_query in customer_row["phone"].lower()
        or normalized_query in customer_row["phone_key"]
    ]


def _build_customer_summary(db: Session, customer: StoreCustomer) -> dict[str, Any]:
    sales = sale_repository.list_sales_for_store_customer(db, customer.store_id, customer.id)
    active_sales = [sale for sale in sales if sale.status not in {"CANCELLED", "RETURNED"}]
    last_purchase_at = sales[0].created_at.isoformat() if sales else customer.updated_at.isoformat()

    return {
        "id": customer.id,
        "store_id": customer.store_id,
        "phone_key": customer.phone_key,
        "phone": customer.phone,
        "name": customer.name,
        "last_delivery_address": customer.last_delivery_address,
        "total_orders": len(sales),
        "active_orders": len(active_sales),
        "total_spent": round(sum(sale.total_amount for sale in active_sales), 2),
        "last_purchase_at": last_purchase_at,
    }
