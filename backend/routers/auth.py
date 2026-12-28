from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from database.sqlalchemy_engine import get_db
from backend.core.security import get_current_user, require_roles
from database.models import User
from backend.schemas.schemas import (
    EmailChangeConfirmSchema,
    EmailChangeRequestSchema,
    PasswordChangeRequest,
    PasswordResetConfirmSchema,
    PasswordResetRequestSchema,
    ProfileUpdateRequest,
    UserLoginRequest,
    UserRegisterRequest,
)
from backend.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_user(payload: UserRegisterRequest, db: Session = Depends(get_db)):
    return auth_service.register_customer_account(db, payload)


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_staff_or_user(
    payload: UserRegisterRequest,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_roles("ADMIN")),
):
    return auth_service.provision_staff_account(db, payload)


@router.post("/login")
def login_user(payload: UserLoginRequest, db: Session = Depends(get_db)):
    return auth_service.login_user_account(db, payload)


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return auth_service.serialize_user(current_user)


@router.patch("/me")
def update_my_profile(
    payload: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return auth_service.update_user_profile(db, current_user, payload)


@router.post("/change-password")
def change_password(
    payload: PasswordChangeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return auth_service.change_user_password(db, current_user, payload)


@router.post("/password-reset/request")
def request_password_reset(payload: PasswordResetRequestSchema, db: Session = Depends(get_db)):
    return auth_service.request_password_reset(db, payload)


@router.post("/password-reset/confirm")
def confirm_password_reset(payload: PasswordResetConfirmSchema, db: Session = Depends(get_db)):
    return auth_service.confirm_password_reset(db, payload)


@router.post("/email-change/request")
def request_email_change(payload: EmailChangeRequestSchema, db: Session = Depends(get_db)):
    return auth_service.request_email_change(db, payload)


@router.post("/email-change/confirm")
def confirm_email_change(payload: EmailChangeConfirmSchema, db: Session = Depends(get_db)):
    return auth_service.confirm_email_change(db, payload)
