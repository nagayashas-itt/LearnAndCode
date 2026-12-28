from typing import Optional

from sqlalchemy.orm import Session

from database.models import AuditLog
from database.repositories import analytics_repository


def record_audit_log(
    db: Session,
    store_id: int,
    user_id: Optional[int],
    action: str,
    entity_type: str,
    entity_id: object,
    details: str,
) -> AuditLog:
    """Persist an immutable audit trail entry for an operational change."""
    entry = AuditLog(
        store_id=store_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=details,
    )
    return analytics_repository.add_audit_log(db, entry)


def list_store_audit_logs(db: Session, store_id: int, limit: int = 100) -> list[dict]:
    """Return recent audit log entries for a store serialized for the dashboard."""
    logs = analytics_repository.list_audit_logs(db, store_id, limit=limit)
    return [
        {
            "id": entry.id,
            "user_id": entry.user_id,
            "action": entry.action,
            "entity_type": entry.entity_type,
            "entity_id": entry.entity_id,
            "details": entry.details,
            "created_at": entry.created_at.isoformat(),
        }
        for entry in logs
    ]
