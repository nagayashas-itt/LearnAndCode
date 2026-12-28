from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from database.models import Store, StorefrontVisit


def list_all_stores(db: Session) -> list[Store]:
    """List all clothing store branches in creation order."""
    return db.query(Store).order_by(Store.id.asc()).all()


def get_store_by_id(db: Session, store_id: int) -> Optional[Store]:
    """Fetch a store branch by primary key."""
    return db.get(Store, store_id)


def add_store(db: Session, store: Store) -> Store:
    """Stage a new Store branch and flush so its ID is available for audit logging."""
    db.add(store)
    db.flush()
    return store


def add_storefront_visit(db: Session, visit: StorefrontVisit) -> StorefrontVisit:
    """Stage a storefront page-visit or bulk-estimate telemetry event."""
    db.add(visit)
    db.flush()
    return visit


def list_visits_in_range(
    db: Session, store_id: int, start_at: datetime, end_at: datetime
) -> list[StorefrontVisit]:
    """Fetch storefront traffic and bulk-intent events within a datetime window."""
    return (
        db.query(StorefrontVisit)
        .filter(
            StorefrontVisit.store_id == store_id,
            StorefrontVisit.created_at >= start_at,
            StorefrontVisit.created_at <= end_at,
        )
        .all()
    )
