from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.core.exceptions import ResourceNotFoundError, ValidationError
from database.models import Store
from database.repositories import store_repository
from backend.schemas.schemas import StoreCreateRequest, StoreUISettingsRequest, StoreUpdateRequest
from backend.services.audit_service import record_audit_log


def serialize_store(store: Store) -> dict[str, Any]:
    """Serialize a Store entity including its storefront customization configuration."""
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
    }


def list_stores(db: Session) -> list[dict[str, Any]]:
    """Return all registered stores ordered by creation ID."""
    return [serialize_store(store) for store in store_repository.list_all_stores(db)]


def get_store_or_404(db: Session, store_id: int) -> Store:
    """Fetch a Store by ID or raise ResourceNotFoundError."""
    store = store_repository.get_store_by_id(db, store_id)
    if store is None:
        raise ResourceNotFoundError(f"Store {store_id} not found")
    return store


def create_store(db: Session, payload: StoreCreateRequest, admin_id: Optional[int] = None) -> Store:
    """Create a new clothing store branch and record an audit trail entry."""
    store = Store(
        name=payload.name.strip(),
        city=payload.city.strip(),
        address=payload.address.strip(),
        phone=payload.phone.strip(),
    )
    store_repository.add_store(db, store)
    record_audit_log(db, store.id, admin_id, "CREATE_STORE", "STORE", store.id, f"Created store {store.name}")
    db.commit()
    db.refresh(store)
    return store


def update_store_profile(
    db: Session, store_id: int, payload: StoreUpdateRequest, admin_id: Optional[int] = None
) -> Store:
    """Update basic store profile attributes such as name, branch city, address, and phone."""
    store = get_store_or_404(db, store_id)
    updates = payload.model_dump(exclude_none=True)
    for field_name, raw_value in updates.items():
        cleaned_value = str(raw_value).strip()
        if field_name in ("name", "city") and len(cleaned_value) < 2:
            raise ValidationError(f"Store {field_name} must be at least 2 characters")
        setattr(store, field_name, cleaned_value)
    record_audit_log(db, store.id, admin_id, "UPDATE_STORE_PROFILE", "STORE", store.id, str(updates))
    db.commit()
    db.refresh(store)
    return store


def update_store_ui_settings(
    db: Session, store_id: int, payload: StoreUISettingsRequest, admin_id: Optional[int] = None
) -> Store:
    """Update customer storefront toggles, layout mode, theme color, and banner copy."""
    store = get_store_or_404(db, store_id)
    updates = payload.model_dump(exclude_none=True)
    for field_name, value in updates.items():
        setattr(store, field_name, value)
    record_audit_log(db, store.id, admin_id, "UPDATE_UI_SETTINGS", "STORE", store.id, str(updates))
    db.commit()
    db.refresh(store)
    return store
