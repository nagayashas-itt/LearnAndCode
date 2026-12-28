from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from database.sqlalchemy_engine import get_db
from backend.core.security import assert_store_access, require_roles
from database.models import User
from backend.services import analytics_service, audit_service, notification_service

router = APIRouter(prefix="/stores/{store_id}", tags=["Daily Logistics & Audit"])


@router.get("/analytics/daily-summary")
def daily_summary(
    store_id: int,
    target_date: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    assert_store_access(admin, store_id)
    return analytics_service.get_daily_logistics_summary(db, store_id, target_date)


@router.post("/analytics/whatsapp-reorder")
def whatsapp_reorder(
    store_id: int,
    product_id: int = Query(...),
    reorder_qty: int = Query(default=20, gt=0),
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    assert_store_access(admin, store_id)
    return analytics_service.generate_vendor_whatsapp_order(db, store_id, product_id, reorder_qty)


@router.get("/notifications")
def list_notifications(
    store_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    assert_store_access(admin, store_id)
    return notification_service.list_store_notifications(db, store_id)


@router.get("/audit-logs")
def list_audit_logs(
    store_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("ADMIN")),
):
    assert_store_access(admin, store_id)
    return audit_service.list_store_audit_logs(db, store_id)
