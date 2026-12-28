from abc import ABC, abstractmethod
from typing import Any


class INotificationService(ABC):
    """Abstraction for sending operational alerts and WhatsApp messages."""

    @abstractmethod
    def send(self, store_id: int, notification_type: str, recipient: str, message: str) -> dict[str, Any]:
        """Dispatch notification and return delivery metadata."""
