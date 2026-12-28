import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("VYAPARTRACK_SECRET_KEY", "vyapartrack-dev-secret-change-in-production-2026")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 12

DEFAULT_LOW_STOCK_THRESHOLD = 10
DUPLICATE_WINDOW_SECONDS = 120

SMTP_HOST = os.getenv("VYAPARTRACK_SMTP_HOST", "")
SMTP_PORT = int(os.getenv("VYAPARTRACK_SMTP_PORT", "587"))
SMTP_USER = os.getenv("VYAPARTRACK_SMTP_USER", "")
SMTP_PASSWORD = os.getenv("VYAPARTRACK_SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("VYAPARTRACK_SMTP_FROM", SMTP_USER or "no-reply@vyapartrack.local")
SMTP_USE_TLS = os.getenv("VYAPARTRACK_SMTP_TLS", "true").lower() in {"1", "true", "yes"}
MAIL_OTP_EXPIRE_MINUTES = 10
