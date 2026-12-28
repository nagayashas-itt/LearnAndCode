from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from backend.services.interfaces import INotificationService
from database.models import NotificationLog
from database.repositories import analytics_repository


def build_whatsapp_link(phone: str, message: str) -> str:
    """Construct a wa.me deep link from a recipient phone number and prefilled message."""
    digits = "".join(char for char in (phone or "") if char.isdigit())
    encoded_message = quote(message)
    if digits:
        return f"https://wa.me/{digits}?text={encoded_message}"
    return f"https://wa.me/?text={encoded_message}"


def list_store_notifications(db: Session, store_id: int, limit: int = 50) -> list[dict[str, Any]]:
    """Return recent persisted notification logs for a store."""
    logs = analytics_repository.list_notification_logs(db, store_id, limit=limit)
    return [
        {
            "id": entry.id,
            "notification_type": entry.notification_type,
            "channel": entry.channel,
            "recipient": entry.recipient,
            "message": entry.message,
            "wa_link": entry.wa_link,
            "created_at": entry.created_at.isoformat(),
        }
        for entry in logs
    ]


class WhatsAppNotificationService(INotificationService):
    """WhatsApp notification channel generating wa.me links and persisting delivery logs."""

    def __init__(self, db: Session):
        self.db = db

    def send(self, store_id: int, notification_type: str, recipient: str, message: str) -> dict[str, Any]:
        """Persist the WhatsApp notification log and return its clickable wa.me link metadata."""
        wa_link = build_whatsapp_link(recipient, message)
        notification_log = NotificationLog(
            store_id=store_id,
            notification_type=notification_type,
            channel="WHATSAPP",
            recipient=recipient,
            message=message,
            wa_link=wa_link,
        )
        analytics_repository.add_notification_log(self.db, notification_log)
        return {
            "id": notification_log.id,
            "channel": "WHATSAPP",
            "notification_type": notification_type,
            "recipient": recipient,
            "message": message,
            "wa_link": wa_link,
        }
