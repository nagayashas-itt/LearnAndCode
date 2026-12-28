from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from database.sqlalchemy_engine import get_db
from backend.core.security import assert_store_access, require_roles
from database.models import User
from backend.schemas.schemas import StoreCreateRequest, StoreUISettingsRequest, StoreUpdateRequest
from backend.services import store_service

router = APIRouter(prefix="/stores", tags=["Multi-Store & UI Control"])


@router.get("")
def list_stores(db: Session = Depends(get_db)):
    return store_service.list_stores(db)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_new_store(
    payload: StoreCreateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    store = store_service.create_store(db, payload, admin_id=admin.id)
    return {"id": store.id, "name": store.name, "city": store.city}


@router.patch("/{store_id}")
def update_store(
    store_id: int,
    payload: StoreUpdateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    assert_store_access(admin, store_id)
    store = store_service.update_store_profile(db, store_id, payload, admin_id=admin.id)
    return {
        "id": store.id,
        "name": store.name,
        "city": store.city,
        "address": store.address,
        "phone": store.phone,
    }


@router.patch("/{store_id}/ui-settings")
def update_ui_settings(
    store_id: int,
    payload: StoreUISettingsRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    assert_store_access(admin, store_id)
    store = store_service.update_store_ui_settings(db, store_id, payload, admin_id=admin.id)
    return {
        "id": store.id,
        "ui_enabled": store.ui_enabled,
        "ui_theme_color": store.ui_theme_color,
        "ui_banner_text": store.ui_banner_text,
        "ui_layout": store.ui_layout,
        "ui_show_bulk_estimator": store.ui_show_bulk_estimator,
        "ui_allow_online_delivery": store.ui_allow_online_delivery,
    }


@router.get("/{store_id}")
def get_store(store_id: int, db: Session = Depends(get_db)):
    store = store_service.get_store_or_404(db, store_id)
    return store_service.serialize_store(store)
