from typing import Optional

from sqlalchemy.orm import Session

from database.models import EmailVerificationCode, User


def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
    """Fetch a user account by primary key."""
    return db.get(User, user_id)


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    """Look up a user account by normalized lowercase email."""
    return db.query(User).filter(User.email == email).first()


def get_user_by_email_excluding_id(db: Session, email: str, excluded_user_id: int) -> Optional[User]:
    """Check whether an email address is already owned by another user account."""
    return db.query(User).filter(User.email == email, User.id != excluded_user_id).first()


def add_user(db: Session, user: User) -> User:
    """Stage a new User account and flush to assign its ID."""
    db.add(user)
    db.flush()
    return user


def invalidate_active_verification_codes(db: Session, user_id: int, purpose: str) -> None:
    """Mark any prior unused OTPs for the same user and purpose as used before issuing a new one."""
    db.query(EmailVerificationCode).filter(
        EmailVerificationCode.user_id == user_id,
        EmailVerificationCode.purpose == purpose,
        EmailVerificationCode.used.is_(False),
    ).update({"used": True})


def add_verification_code(db: Session, record: EmailVerificationCode) -> EmailVerificationCode:
    """Stage an EmailVerificationCode OTP record and flush."""
    db.add(record)
    db.flush()
    return record


def get_latest_active_verification_code(
    db: Session, user_id: int, purpose: str, target_email: str
) -> Optional[EmailVerificationCode]:
    """Fetch the newest unused OTP matching the user, purpose, and target email."""
    return (
        db.query(EmailVerificationCode)
        .filter(
            EmailVerificationCode.user_id == user_id,
            EmailVerificationCode.purpose == purpose,
            EmailVerificationCode.target_email == target_email,
            EmailVerificationCode.used.is_(False),
        )
        .order_by(EmailVerificationCode.id.desc())
        .first()
    )
