from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from database.sqlalchemy_engine import get_db
from backend.core.security import assert_store_access, require_roles
from database.models import User
from backend.schemas.schemas import OnlineOrderStatusUpdateRequest, POSSaleCreateRequest, SaleReturnRequest
from backend.services import pos_service

router = APIRouter(prefix="/stores/{store_id}/sales", tags=["Cashier POS, Returns & Online Orders"])


@router.get("")
def list_sales(
    store_id: int,
    channel: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "CASHIER")),
):
    assert_store_access(current_user, store_id)
    return pos_service.list_store_sales(
        db=db,
        store_id=store_id,
        channel=channel,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@router.post("/pos", status_code=status.HTTP_201_CREATED)
def create_pos_sale(
    store_id: int,
    payload: POSSaleCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "CASHIER")),
):
    assert_store_access(current_user, store_id)
    return pos_service.create_pos_sale(
        db=db,
        order=pos_service.SaleOrderSpec(
            store_id=store_id,
            items=payload.items,
            payment_method=payload.payment_method.value,
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
            actor_id=current_user.id,
        ),
    )


@router.post("/{sale_id}/return")
def return_sale_items(
    store_id: int,
    sale_id: int,
    payload: SaleReturnRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "CASHIER")),
):
    assert_store_access(current_user, store_id)
    return pos_service.process_sale_return(db, store_id, sale_id, payload, actor_id=current_user.id)


@router.patch("/{sale_id}/status")
def change_online_order_status(
    store_id: int,
    sale_id: int,
    payload: OnlineOrderStatusUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "CASHIER")),
):
    assert_store_access(current_user, store_id)
    return pos_service.update_online_order_status(db, store_id, sale_id, payload.status, actor_id=current_user.id)
