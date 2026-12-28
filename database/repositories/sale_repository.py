from datetime import date, datetime, time
from typing import Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session

from database.models import Sale, SaleBatchAllocation, SaleItem, StoreCustomer


def add_sale(db: Session, sale: Sale) -> Sale:
    """Stage a new Sale record and flush to assign its primary key without committing."""
    db.add(sale)
    db.flush()
    return sale


def add_sale_item(db: Session, sale_item: SaleItem) -> SaleItem:
    """Stage a SaleItem line and flush so batch allocations can reference its ID."""
    db.add(sale_item)
    db.flush()
    return sale_item


def add_sale_batch_allocation(db: Session, allocation: SaleBatchAllocation) -> SaleBatchAllocation:
    """Record the exact FIFO batch slice consumed by a sale item for return cost reversal."""
    db.add(allocation)
    db.flush()
    return allocation


def get_sale_in_store(db: Session, store_id: int, sale_id: int) -> Optional[Sale]:
    """Fetch any store sale (POS or ONLINE) scoped strictly to store_id."""
    return db.query(Sale).filter(Sale.id == sale_id, Sale.store_id == store_id).first()


def get_online_order_in_store(db: Session, store_id: int, sale_id: int) -> Optional[Sale]:
    """Fetch an ONLINE delivery order scoped to store_id."""
    return (
        db.query(Sale)
        .filter(Sale.id == sale_id, Sale.store_id == store_id, Sale.channel == "ONLINE")
        .first()
    )


def list_sales_filtered(
    db: Session,
    store_id: int,
    channel: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    limit: int = 200,
) -> list[Sale]:
    """List store sales newest-first with optional channel and inclusive date-range filters."""
    query = db.query(Sale).filter(Sale.store_id == store_id)
    if channel:
        query = query.filter(Sale.channel == channel.upper())
    if start_date is not None:
        query = query.filter(Sale.created_at >= datetime.combine(start_date, time.min))
    if end_date is not None:
        query = query.filter(Sale.created_at <= datetime.combine(end_date, time.max))
    return query.order_by(desc(Sale.id)).limit(limit).all()


def list_customer_online_orders(db: Session, store_id: int, customer_id: int) -> list[Sale]:
    """List ONLINE orders placed by a specific storefront customer newest-first."""
    return (
        db.query(Sale)
        .filter(Sale.store_id == store_id, Sale.channel == "ONLINE", Sale.customer_id == customer_id)
        .order_by(desc(Sale.id))
        .all()
    )


def list_sales_in_range(db: Session, store_id: int, start_at: datetime, end_at: datetime) -> list[Sale]:
    """Fetch all sales created inside a datetime window for daily summary reporting."""
    return (
        db.query(Sale)
        .filter(Sale.store_id == store_id, Sale.created_at >= start_at, Sale.created_at <= end_at)
        .all()
    )


def list_recent_sales_since(
    db: Session, store_id: int, since: datetime, exclude_sale_id: Optional[int] = None, limit: int = 5
) -> list[Sale]:
    """Fetch recent active sales inside the duplicate-guard window, excluding returned bills."""
    query = db.query(Sale).filter(
        Sale.store_id == store_id, Sale.created_at >= since, Sale.status != "RETURNED"
    )
    if exclude_sale_id is not None:
        query = query.filter(Sale.id != exclude_sale_id)
    return query.order_by(desc(Sale.id)).limit(limit).all()


def get_store_customer_by_phone_key(db: Session, store_id: int, phone_key: str) -> Optional[StoreCustomer]:
    """Look up a repeat buyer profile by canonical 10-digit phone key within a store."""
    return (
        db.query(StoreCustomer)
        .filter(StoreCustomer.store_id == store_id, StoreCustomer.phone_key == phone_key)
        .first()
    )


def list_store_customers(db: Session, store_id: int) -> list[StoreCustomer]:
    """List all mapped customer profiles for a store ordered by most recent activity."""
    return (
        db.query(StoreCustomer)
        .filter(StoreCustomer.store_id == store_id)
        .order_by(desc(StoreCustomer.updated_at), desc(StoreCustomer.id))
        .all()
    )


def list_sales_for_store_customer(db: Session, store_id: int, store_customer_id: int) -> list[Sale]:
    """List all bills associated with a single repeat StoreCustomer profile newest-first."""
    return (
        db.query(Sale)
        .filter(Sale.store_id == store_id, Sale.store_customer_id == store_customer_id)
        .order_by(desc(Sale.id))
        .all()
    )


def add_store_customer(db: Session, customer: StoreCustomer) -> StoreCustomer:
    """Stage a new StoreCustomer record and flush to assign its primary key."""
    db.add(customer)
    db.flush()
    return customer
