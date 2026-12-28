from datetime import timedelta
import hmac
from typing import Any

from sqlalchemy.orm import Session

from backend.core.config import MAIL_OTP_EXPIRE_MINUTES
from backend.core.exceptions import (
    AuthenticationError,
    ConflictError,
    ForbiddenOperationError,
    ResourceNotFoundError,
    ValidationError,
)
from backend.core.security import create_access_token, hash_password, verify_password
from database.models import EmailVerificationCode, User, utcnow
from database.repositories import store_repository, user_repository
from backend.schemas.schemas import (
    EmailChangeConfirmSchema,
    EmailChangeRequestSchema,
    PasswordChangeRequest,
    PasswordResetConfirmSchema,
    PasswordResetRequestSchema,
    ProfileUpdateRequest,
    RoleEnum,
    UserLoginRequest,
    UserRegisterRequest,
)
from backend.services.mail_service import generate_otp, hash_otp, send_verification_email


def serialize_user(user: User) -> dict[str, Any]:
    """Convert a User entity into an API-safe profile dictionary without credentials."""
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "store_id": user.store_id,
        "phone": user.phone or "",
        "business_title": user.business_title or "",
        "avatar_url": user.avatar_url or "",
    }


def register_customer_account(db: Session, payload: UserRegisterRequest) -> dict[str, Any]:
    """Register a public CUSTOMER account; staff roles must be provisioned by an Admin."""
    if payload.role != RoleEnum.CUSTOMER:
        raise ForbiddenOperationError(
            "Only customer self-registration is permitted; contact a store Admin to create staff accounts"
        )
    return _create_user_account(db, payload)


def provision_staff_account(db: Session, payload: UserRegisterRequest) -> dict[str, Any]:
    """Create an ADMIN, CASHIER, or CUSTOMER account on behalf of a store Admin."""
    return _create_user_account(db, payload)


def _create_user_account(db: Session, payload: UserRegisterRequest) -> dict[str, Any]:
    normalized_email = payload.email.strip().lower()
    if user_repository.get_user_by_email(db, normalized_email) is not None:
        raise ConflictError("Email is already registered")
    if payload.role == RoleEnum.CASHIER and payload.store_id is None:
        raise ValidationError("Cashier account must be assigned a store_id")
    if payload.store_id is not None and store_repository.get_store_by_id(db, payload.store_id) is None:
        raise ResourceNotFoundError(f"Store {payload.store_id} not found")

    user = User(
        name=payload.name.strip(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role=payload.role.value,
        store_id=None if payload.role == RoleEnum.CUSTOMER else payload.store_id,
    )
    user_repository.add_user(db, user)
    db.commit()
    db.refresh(user)
    return serialize_user(user)


def login_user_account(db: Session, payload: UserLoginRequest) -> dict[str, Any]:
    """Authenticate credentials and issue a signed JWT bearer token."""
    normalized_email = payload.email.strip().lower()
    user = user_repository.get_user_by_email(db, normalized_email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AuthenticationError("Invalid email or password")

    access_token = create_access_token(user.id, user.role, user.store_id)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": serialize_user(user),
    }


def update_user_profile(db: Session, user: User, payload: ProfileUpdateRequest) -> dict[str, Any]:
    """Apply validated profile updates for the currently authenticated user."""
    if payload.name is not None:
        cleaned_name = payload.name.strip()
        if len(cleaned_name) < 2:
            raise ValidationError("Name must be at least 2 characters")
        user.name = cleaned_name
    if payload.phone is not None:
        user.phone = payload.phone.strip()
    if payload.business_title is not None:
        user.business_title = payload.business_title.strip()
    if payload.avatar_url is not None:
        user.avatar_url = payload.avatar_url.strip()

    db.commit()
    db.refresh(user)
    return serialize_user(user)


def change_user_password(db: Session, user: User, payload: PasswordChangeRequest) -> dict[str, str]:
    """Verify current password and update the user's password hash."""
    if not verify_password(payload.current_password, user.password_hash):
        raise AuthenticationError("Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"message": "Password updated successfully"}


def request_password_reset(db: Session, payload: PasswordResetRequestSchema) -> dict[str, Any]:
    """Issue and dispatch a password-reset OTP to the registered account email."""
    normalized_email = payload.email.strip().lower()
    user = _require_user_by_email(db, normalized_email, "No account found with that email")

    delivery_info = _issue_verification_code(
        db=db,
        user_id=user.id,
        purpose="RESET_PASSWORD",
        target_email=normalized_email,
        subject="VyaparTrack — Password Reset Verification Code",
        purpose_label="Reset Account Password",
    )
    return {
        "message": f"Verification code sent to {normalized_email}",
        "expires_in_minutes": MAIL_OTP_EXPIRE_MINUTES,
        **delivery_info,
    }


def confirm_password_reset(db: Session, payload: PasswordResetConfirmSchema) -> dict[str, str]:
    """Validate the OTP code and persist the new password."""
    normalized_email = payload.email.strip().lower()
    user = _require_user_by_email(db, normalized_email, "No account found with that email")

    _verify_and_consume_otp(
        db=db,
        user_id=user.id,
        purpose="RESET_PASSWORD",
        target_email=normalized_email,
        code=payload.code,
    )
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"message": "Password reset successfully. You can now sign in with your new password."}


def request_email_change(db: Session, payload: EmailChangeRequestSchema) -> dict[str, Any]:
    """Authenticate current credentials and send a verification OTP to the proposed new email."""
    current_email = payload.current_email.strip().lower()
    new_email = payload.new_email.strip().lower()
    _validate_new_email_format(current_email, new_email)

    user = user_repository.get_user_by_email(db, current_email)
    if user is None or not verify_password(payload.current_password, user.password_hash):
        raise AuthenticationError("Invalid current email or password")

    if user_repository.get_user_by_email(db, new_email) is not None:
        raise ConflictError("New email is already registered to another account")

    delivery_info = _issue_verification_code(
        db=db,
        user_id=user.id,
        purpose="CHANGE_EMAIL",
        target_email=new_email,
        subject="VyaparTrack — Verify Your New Email Address",
        purpose_label="Change Account Email",
    )
    return {
        "message": f"Verification code sent to {new_email}",
        "expires_in_minutes": MAIL_OTP_EXPIRE_MINUTES,
        **delivery_info,
    }


def confirm_email_change(db: Session, payload: EmailChangeConfirmSchema) -> dict[str, Any]:
    """Verify the email-change OTP, update the email address, and issue a refreshed JWT."""
    current_email = payload.current_email.strip().lower()
    new_email = payload.new_email.strip().lower()
    user = _require_user_by_email(db, current_email, "Account not found")

    if user_repository.get_user_by_email_excluding_id(db, new_email, user.id) is not None:
        raise ConflictError("New email is already registered to another account")

    _verify_and_consume_otp(
        db=db,
        user_id=user.id,
        purpose="CHANGE_EMAIL",
        target_email=new_email,
        code=payload.code,
    )
    user.email = new_email
    db.commit()
    db.refresh(user)

    access_token = create_access_token(user.id, user.role, user.store_id)
    return {
        "message": f"Email updated and verified as {new_email}",
        "access_token": access_token,
        "token_type": "bearer",
        "user": serialize_user(user),
    }


def _require_user_by_email(db: Session, email: str, not_found_message: str) -> User:
    user = user_repository.get_user_by_email(db, email)
    if user is None:
        raise ResourceNotFoundError(not_found_message)
    return user


def _validate_new_email_format(current_email: str, new_email: str) -> None:
    if "@" not in new_email or "." not in new_email.split("@")[-1]:
        raise ValidationError("Enter a valid new email address")
    if new_email == current_email:
        raise ValidationError("New email must be different from current email")


def _issue_verification_code(
    db: Session,
    user_id: int,
    purpose: str,
    target_email: str,
    subject: str,
    purpose_label: str,
) -> dict[str, Any]:
    # Invalidate prior unused OTPs for the same user and purpose so only the newest code stays valid.
    user_repository.invalidate_active_verification_codes(db, user_id, purpose)
    otp_code = generate_otp()
    verification_record = EmailVerificationCode(
        user_id=user_id,
        purpose=purpose,
        target_email=target_email,
        code_hash=hash_otp(otp_code, purpose, target_email),
        expires_at=utcnow() + timedelta(minutes=MAIL_OTP_EXPIRE_MINUTES),
    )
    user_repository.add_verification_code(db, verification_record)
    db.commit()

    return send_verification_email(
        recipient_email=target_email,
        subject=subject,
        code=otp_code,
        purpose_label=purpose_label,
    )


def _verify_and_consume_otp(
    db: Session,
    user_id: int,
    purpose: str,
    target_email: str,
    code: str,
) -> None:
    record = user_repository.get_latest_active_verification_code(db, user_id, purpose, target_email)
    if record is None:
        raise ValidationError("No active verification code found. Please request a new code.")
    if record.expires_at < utcnow():
        record.used = True
        db.commit()
        raise ValidationError("Verification code has expired. Please request a new code.")

    expected_hash = hash_otp(code, purpose, target_email)
    if not hmac.compare_digest(record.code_hash, expected_hash):
        raise ValidationError("Invalid verification code")
    record.used = True
