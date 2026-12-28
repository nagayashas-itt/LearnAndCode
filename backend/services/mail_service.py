import hashlib
import hmac
import secrets
import smtplib
from email.message import EmailMessage
from typing import Any

from backend.core.config import (
    MAIL_OTP_EXPIRE_MINUTES,
    SECRET_KEY,
    SMTP_FROM,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USE_TLS,
    SMTP_USER,
)


def generate_otp() -> str:
    """Generate a cryptographically random 6-digit verification code."""
    return str(secrets.randbelow(900000) + 100000)


def hash_otp(code: str, purpose: str, target_email: str) -> str:
    """Bind OTP hash to purpose, target email, and server secret."""
    # Binding purpose and target email prevents cross-flow replay of a valid 6-digit OTP.
    message = f"{purpose}:{target_email.strip().lower()}:{code.strip()}".encode("utf-8")
    return hmac.new(SECRET_KEY.encode("utf-8"), message, hashlib.sha256).hexdigest()


def send_verification_email(
    recipient_email: str,
    subject: str,
    code: str,
    purpose_label: str,
) -> dict[str, Any]:
    """Send a 6-digit verification email via SMTP when configured, or return local preview payload."""
    body = _format_verification_body(purpose_label, code)
    if SMTP_HOST:
        _send_smtp_message(recipient_email, subject, body)
        return {"delivery_mode": "SMTP", "recipient": recipient_email}

    print(f"[VyaparTrack Local Mail Outbox] To: {recipient_email} | Subject: {subject} | Code: {code}")
    return {
        "delivery_mode": "LOCAL_PREVIEW",
        "recipient": recipient_email,
        "dev_otp_code": code,
    }


def _format_verification_body(purpose_label: str, code: str) -> str:
    return (
        "VyaparTrack Security Verification\n\n"
        f"Action: {purpose_label}\n"
        f"Your 6-digit verification code is: {code}\n\n"
        f"This code expires in {MAIL_OTP_EXPIRE_MINUTES} minutes. "
        "If you did not request this, please ignore this email.\n"
    )


def _send_smtp_message(recipient_email: str, subject: str, body: str) -> None:
    email_message = EmailMessage()
    email_message["Subject"] = subject
    email_message["From"] = SMTP_FROM
    email_message["To"] = recipient_email
    email_message.set_content(body)

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as smtp_client:
        if SMTP_USE_TLS:
            smtp_client.starttls()
        if SMTP_USER and SMTP_PASSWORD:
            smtp_client.login(SMTP_USER, SMTP_PASSWORD)
        smtp_client.send_message(email_message)
