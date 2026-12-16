import hmac
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import clear_login_attempts, consume_login_attempt
from app.core.security import (
    digest_token,
    new_csrf_token,
    new_session_token,
    verify_password,
    verify_totp,
)
from app.db import get_db
from app.models import User, UserSession

router = APIRouter(prefix="/auth", tags=["authentication"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, pattern=r"^\d{6}$")


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    role: str


def _utc(value: datetime) -> datetime:
    # SQLite may return naive datetimes even when timezone=True is declared.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _set_auth_cookies(response: Response, session_token: str, csrf_token: str, expires: datetime) -> None:
    max_age = max(0, int((expires - datetime.now(timezone.utc)).total_seconds()))
    common = {
        "max_age": max_age,
        "expires": expires,
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_samesite,
        "path": "/",
    }
    response.set_cookie(
        settings.session_cookie_name,
        session_token,
        httponly=True,
        **common,
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf_token,
        httponly=False,
        **common,
    )


def _clear_auth_cookies(response: Response) -> None:
    for name in (settings.session_cookie_name, settings.csrf_cookie_name):
        response.delete_cookie(
            name,
            path="/",
            secure=settings.cookie_secure,
            httponly=(name == settings.session_cookie_name),
            samesite=settings.cookie_samesite,
        )


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
) -> UserSession:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")

    session = db.scalar(
        select(UserSession).where(UserSession.token_hash == digest_token(token))
    )
    now = datetime.now(timezone.utc)
    if (
        session is None
        or session.revoked_at is not None
        or _utc(session.expires_at) <= now
        or not session.user.is_active
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session is invalid or expired.")
    return session


def require_csrf(request: Request, session: UserSession) -> None:
    cookie_token = request.cookies.get(settings.csrf_cookie_name, "")
    header_token = request.headers.get("X-CSRF-Token", "")
    if (
        not cookie_token
        or not header_token
        or not hmac.compare_digest(cookie_token, header_token)
        or not hmac.compare_digest(digest_token(header_token), session.csrf_hash)
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed.")


@router.post("/login", response_model=UserResponse)
def login(request: Request, payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> UserResponse:
    email = str(payload.email).strip().lower()
    consume_login_attempt(request, email)
    user = db.scalar(select(User).where(User.email == email))

    if user is None or not verify_password(user.password_hash, payload.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    if user.role == "admin" or user.totp_secret:
        if not verify_totp(user.totp_secret, payload.totp_code):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="A valid authenticator code is required.")

    session_token = new_session_token()
    csrf_token = new_csrf_token()
    expires = datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=digest_token(session_token),
            csrf_hash=digest_token(csrf_token),
            expires_at=expires,
        )
    )
    db.commit()
    clear_login_attempts(request, email)
    _set_auth_cookies(response, session_token, csrf_token, expires)
    return UserResponse(id=user.id, email=user.email, role=user.role)


@router.get("/me", response_model=UserResponse)
def me(session: UserSession = Depends(get_current_session)) -> UserResponse:
    user = session.user
    return UserResponse(id=user.id, email=user.email, role=user.role)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> Response:
    require_csrf(request, session)
    session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    _clear_auth_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
