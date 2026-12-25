"""Authentication endpoints: register, login, refresh, logout, and current session profile."""

from typing import Optional
from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import limiter
from app.models.entities import User
from app.schemas.dto import LoginRequest, LogoutRequest, RefreshRequest, RegisterRequest
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201)
@limiter.limit(settings.RATE_LIMIT_AUTH)
def register(request: Request, payload: RegisterRequest, db: Session = Depends(get_db)):
    return auth_service.register_user(db, payload)


@router.post("/login")
@limiter.limit(settings.RATE_LIMIT_AUTH)
def login(request: Request, payload: LoginRequest, db: Session = Depends(get_db)):
    return auth_service.login_user(db, payload)


@router.post("/refresh")
@limiter.limit(settings.RATE_LIMIT_AUTH)
def refresh(request: Request, payload: RefreshRequest, db: Session = Depends(get_db)):
    return auth_service.refresh_tokens(db, payload.refreshToken)


@router.post("/logout")
def logout(payload: Optional[LogoutRequest] = Body(default=None), db: Session = Depends(get_db)):
    return auth_service.logout_user(db, payload.refreshToken if payload else None)


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return auth_service.get_me(db, user)
