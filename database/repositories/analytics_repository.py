from sqlalchemy import desc
from sqlalchemy.orm import Session

from database.models import AuditLog, NotificationLog


def add_notification_log(db: Session, notification_log: NotificationLog) -> NotificationLog:
    """Stage an outbound notification log entry and flush to generate its ID."""
    db.add(notification_log)
    db.flush()
    return notification_log


def list_notification_logs(db: Session, store_id: int, limit: int = 50) -> list[NotificationLog]:
    """List recent WhatsApp alert logs for a store newest-first."""
    return (
        db.query(NotificationLog)
        .filter(NotificationLog.store_id == store_id)
        .order_by(desc(NotificationLog.id))
        .limit(limit)
        .all()
    )


def add_audit_log(db: Session, audit_entry: AuditLog) -> AuditLog:
    """Stage an immutable AuditLog entry within the caller's active transaction."""
    db.add(audit_entry)
    db.flush()
    return audit_entry


def list_audit_logs(db: Session, store_id: int, limit: int = 100) -> list[AuditLog]:
    """List recent operational audit trail records for a store newest-first."""
    return (
        db.query(AuditLog)
        .filter(AuditLog.store_id == store_id)
        .order_by(desc(AuditLog.id))
        .limit(limit)
        .all()
    )
