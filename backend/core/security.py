from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.core.config import ACCESS_TOKEN_EXPIRE_MINUTES, JWT_ALGORITHM, SECRET_KEY
from backend.core.exceptions import AuthenticationError, ForbiddenOperationError
from database.models import User
from database.repositories import user_repository
from database.sqlalchemy_engine import get_db

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password with a newly generated bcrypt salt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(user_id: int, role: str, store_id: Optional[int]) -> str:
    """Issue a signed JWT carrying identity, role, and optional store binding."""
    issued_at = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "store_id": store_id,
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    """Decode and validate a JWT access token."""
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError as jwt_error:
        raise AuthenticationError("Invalid or expired authentication token") from jwt_error


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the authenticated User from the HTTP Bearer token."""
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Authentication required")
    payload = decode_token(credentials.credentials)
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as subject_error:
        raise AuthenticationError("Invalid authentication token subject") from subject_error

    user = user_repository.get_user_by_id(db, user_id)
    if user is None:
        raise AuthenticationError("User not found")
    return user


def require_roles(*allowed_roles: str):
    """Build a FastAPI dependency that restricts endpoint access to specified roles."""

    def _verify_role(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise ForbiddenOperationError(f"Role '{user.role}' is not permitted for this operation")
        return user

    return _verify_role


def assert_store_access(user: User, store_id: int) -> None:
    """Enforce multi-store isolation by restricting cashiers to their assigned store."""
    if user.role == "CASHIER" and user.store_id != store_id:
        raise ForbiddenOperationError("Cashier cannot access or bill inventory from another store")
