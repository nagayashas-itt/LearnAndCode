from typing import Optional

from fastapi import APIRouter, Depends, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from database.sqlalchemy_engine import get_db
from backend.core.exceptions import AuthenticationError, ForbiddenOperationError
from backend.core.security import bearer_scheme, decode_token, get_current_user
from database.models import User
from backend.schemas.schemas import BulkEstimateRequest, OnlineOrderCreateRequest
from backend.services import pos_service, storefront_service

router = APIRouter(prefix="/storefront/{store_id}", tags=["Customer Storefront & Online Delivery"])


def _verify_optional_admin_preview(
    preview: bool = False,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> bool:
    if not preview:
        return False
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Admin authentication required for preview mode")
    payload = decode_token(credentials.credentials)
    if payload.get("role") != "ADMIN":
        raise ForbiddenOperationError("Only Admin can preview disabled storefront")
    return True


@router.get("")
def view_storefront(
    store_id: int,
    preview: bool = False,
    log_visit: bool = True,
    verified_preview: bool = Depends(_verify_optional_admin_preview),
    db: Session = Depends(get_db),
):
    if verified_preview:
        return storefront_service.preview_storefront_catalog(db, store_id)
    if log_visit:
        return storefront_service.browse_public_storefront_catalog(db, store_id)
    return storefront_service.get_public_storefront_catalog(db, store_id)


@router.post("/bulk-estimate")
def bulk_estimate(
    store_id: int,
    payload: BulkEstimateRequest,
    db: Session = Depends(get_db),
):
    return storefront_service.estimate_bulk_order(db, store_id, payload)


@router.post("/orders", status_code=status.HTTP_201_CREATED)
def create_online_order(
    store_id: int,
    payload: OnlineOrderCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return storefront_service.place_online_delivery_order(db, store_id, payload, customer_id=current_user.id)


@router.get("/my-orders")
def list_my_online_orders(
    store_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return pos_service.list_customer_online_orders(db, store_id, current_user.id)


@router.get("/orders/{sale_id}")
def track_online_order(
    store_id: int,
    sale_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return pos_service.get_online_order_details(db, store_id, sale_id, current_user)
