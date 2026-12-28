from datetime import datetime
from typing import Optional

from sqlalchemy import asc, desc
from sqlalchemy.orm import Session

from database.models import Product, StockBatch


def list_products_in_store(db: Session, store_id: int) -> list[Product]:
    """List all apparel products belonging to a store in creation order."""
    return db.query(Product).filter(Product.store_id == store_id).order_by(Product.id.asc()).all()


def list_visible_products_in_store(db: Session, store_id: int) -> list[Product]:
    """List only Admin-enabled products allowed on the customer storefront."""
    return (
        db.query(Product)
        .filter(Product.store_id == store_id, Product.is_visible_on_ui.is_(True))
        .order_by(Product.id.asc())
        .all()
    )


def get_product_in_store(db: Session, store_id: int, product_id: int) -> Optional[Product]:
    """Fetch a product ensuring it belongs to the specified store."""
    return db.query(Product).filter(Product.id == product_id, Product.store_id == store_id).first()


def get_product_by_sku(db: Session, store_id: int, sku_code: str) -> Optional[Product]:
    """Look up a product by SKU within a store to enforce per-store SKU uniqueness."""
    return db.query(Product).filter(Product.store_id == store_id, Product.sku == sku_code).first()


def add_product(db: Session, product: Product) -> Product:
    """Stage a new Product and flush to generate its ID within the open transaction."""
    db.add(product)
    db.flush()
    return product


def get_stock_batch_by_id(db: Session, batch_id: int) -> Optional[StockBatch]:
    """Fetch a stock batch directly by primary key (used when restoring returns)."""
    return db.get(StockBatch, batch_id)


def add_stock_batch(db: Session, batch: StockBatch) -> StockBatch:
    """Stage a new StockBatch and flush to obtain its ID for audit logging."""
    db.add(batch)
    db.flush()
    return batch


def has_sized_batches(db: Session, product_id: int) -> bool:
    """Return True if any batch for this product carries an explicit size label."""
    return (
        db.query(StockBatch.id)
        .filter(StockBatch.product_id == product_id, StockBatch.size != "")
        .first()
        is not None
    )


def list_active_batches_for_product(db: Session, product_id: int) -> list[StockBatch]:
    """List in-stock batches oldest-first so FIFO costing consumes the earliest inventory."""
    return (
        db.query(StockBatch)
        .filter(StockBatch.product_id == product_id, StockBatch.remaining_qty > 0)
        .order_by(asc(StockBatch.received_at), asc(StockBatch.id))
        .all()
    )


def list_all_batches_for_product(db: Session, product_id: int) -> list[StockBatch]:
    """List complete batch history for a product in chronological FIFO order."""
    return (
        db.query(StockBatch)
        .filter(StockBatch.product_id == product_id)
        .order_by(asc(StockBatch.received_at), asc(StockBatch.id))
        .all()
    )


def list_unsized_active_batches_for_product(db: Session, product_id: int) -> list[StockBatch]:
    """Find legacy active batches without size labels so they can be retired on size-stock switch."""
    return (
        db.query(StockBatch)
        .filter(StockBatch.product_id == product_id, StockBatch.size == "", StockBatch.remaining_qty > 0)
        .all()
    )


def list_costless_batches_for_product(db: Session, product_id: int) -> list[StockBatch]:
    """List label-only batches missing a purchase cost so Admin cost updates can backfill them."""
    return (
        db.query(StockBatch)
        .filter(StockBatch.product_id == product_id, StockBatch.cost_price.is_(None))
        .all()
    )


def list_priced_vendor_batches_for_product(db: Session, product_id: int) -> list[StockBatch]:
    """List vendor-linked batches with known costs newest-first to determine latest supplier price."""
    return (
        db.query(StockBatch)
        .filter(
            StockBatch.product_id == product_id,
            StockBatch.vendor_id.isnot(None),
            StockBatch.cost_price.isnot(None),
        )
        .order_by(desc(StockBatch.received_at), desc(StockBatch.id))
        .all()
    )


def list_vendor_batches_in_store(db: Session, store_id: int) -> list[StockBatch]:
    """List all vendor-supplied batches in a store newest-first for vendor product association."""
    return (
        db.query(StockBatch)
        .filter(StockBatch.store_id == store_id, StockBatch.vendor_id.isnot(None))
        .order_by(desc(StockBatch.id))
        .all()
    )


def find_matching_recent_batch(
    db: Session,
    store_id: int,
    product_id: int,
    quantity: int,
    vendor_id: Optional[int],
    size: str,
    since: datetime,
) -> Optional[StockBatch]:
    """Detect an identical batch logged recently inside the duplicate-submission guard window."""
    return (
        db.query(StockBatch)
        .filter(
            StockBatch.store_id == store_id,
            StockBatch.product_id == product_id,
            StockBatch.initial_qty == quantity,
            StockBatch.vendor_id == vendor_id,
            StockBatch.size == size,
            StockBatch.received_at >= since,
        )
        .first()
    )


def list_batches_received_in_range(
    db: Session, store_id: int, start_at: datetime, end_at: datetime
) -> list[StockBatch]:
    """List stock batches received within a datetime window for daily logistics totals."""
    return (
        db.query(StockBatch)
        .filter(
            StockBatch.store_id == store_id,
            StockBatch.received_at >= start_at,
            StockBatch.received_at <= end_at,
        )
        .all()
    )
