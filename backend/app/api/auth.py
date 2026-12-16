import hmac
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.mailer import send_password_reset
from app.core.rate_limit import (
    check_account_delay,
    clear_login_attempts,
    consume_login_attempt,
    record_failed_login,
    reset_account_delay,
)
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    digest_token,
    match_totp,
    hash_password,
    new_csrf_token,
    new_session_token,
    verify_password,
)
from app.db import get_db
from app.models import User, UserSession

router = APIRouter(prefix="/auth", tags=["authentication"])
logger = logging.getLogger("uvicorn.error")


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, pattern=r"^\d{6}$")


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    role: str
    setup_required: bool = False


class SetupComplete(BaseModel):
    new_password: str = Field(min_length=12, max_length=256)


def _user_response(user: User) -> UserResponse:
    return UserResponse(id=user.id, email=user.email, role=user.role, setup_required=user.setup_required)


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


def _start_session(db: Session, response: Response, user: User, lifetime: timedelta) -> None:
    session_token = new_session_token()
    csrf_token = new_csrf_token()
    expires = datetime.now(timezone.utc) + lifetime
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=digest_token(session_token),
            csrf_hash=digest_token(csrf_token),
            expires_at=expires,
        )
    )
    db.commit()
    _set_auth_cookies(response, session_token, csrf_token, expires)


class InviteAccept(BaseModel):
    token: str = Field(min_length=1, max_length=128)


@router.post("/invite/accept", response_model=UserResponse)
def accept_invitation(payload: InviteAccept, response: Response, db: Session = Depends(get_db)) -> UserResponse:
    # Single use: the conditional update consumes the link, so only one caller can win.
    user_id = db.scalar(
        update(User)
        .where(
            User.invite_hash == digest_token(payload.token),
            User.invite_expires_at > datetime.now(timezone.utc),
            User.is_active.is_(True),
            User.setup_required.is_(True),
        )
        .values(invite_hash=None, invite_expires_at=None)
        .returning(User.id)
    )
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This invitation is invalid, used or expired. Ask the admin for a new one.",
        )
    user = db.get(User, user_id)
    _start_session(db, response, user, timedelta(hours=1))
    return _user_response(user)


@router.post("/login", response_model=UserResponse)
def login(request: Request, payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> UserResponse:
    email = str(payload.email).strip().lower()
    consume_login_attempt(request, email)
    check_account_delay(email)
    user = db.scalar(select(User).where(User.email == email))

    password_ok = verify_password(user.password_hash if user else DUMMY_PASSWORD_HASH, payload.password)
    ok = user is not None and password_ok and user.is_active
    if ok and (user.role == "admin" or user.totp_secret):
        step = match_totp(user.totp_secret, payload.totp_code)
        # A code is accepted once: its time step must be newer than the last one used.
        ok = step is not None and db.execute(
            update(User)
            .where(User.id == user.id, or_(User.last_totp_step.is_(None), User.last_totp_step < step))
            .values(last_totp_step=step)
        ).rowcount == 1
    if not ok:
        record_failed_login(email)
        # One message for every cause, so it does not confirm an email or a password.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email, password or authenticator code."
        )

    _start_session(db, response, user, timedelta(hours=settings.session_ttl_hours))
    clear_login_attempts(request, email)
    reset_account_delay(email)
    return _user_response(user)


@router.get("/me", response_model=UserResponse)
def me(session: UserSession = Depends(get_current_session)) -> UserResponse:
    user = session.user
    return _user_response(user)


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


@router.post("/setup/complete", response_model=UserResponse)
def setup_complete(
    request: Request,
    payload: SetupComplete,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> UserResponse:
    require_csrf(request, session)
    user = session.user
    if not user.setup_required:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Account is already set up.")
    user.password_hash = hash_password(payload.new_password)
    user.setup_required = False
    # End any other session opened before the password was set.
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.id != session.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    db.commit()
    return _user_response(user)


class ForgotPassword(BaseModel):
    email: EmailStr


class ResetPassword(BaseModel):
    token: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=256)


def _mail_reset_link(email: str, token: str) -> None:
    try:
        send_password_reset(email, token)
    except Exception:
        logger.exception("Password reset email could not be sent.")


@router.post("/password/forgot", status_code=status.HTTP_204_NO_CONTENT)
def forgot_password(
    request: Request,
    payload: ForgotPassword,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> None:
    """Always 204: the answer does not reveal whether the account exists."""
    email = str(payload.email).strip().lower()
    consume_login_attempt(request, f"reset:{email}")
    user = db.scalar(
        select(User).where(User.email == email, User.is_active.is_(True), User.setup_required.is_(False))
    )
    if user is None:
        return
    token = new_session_token()
    user.reset_hash = digest_token(token)
    user.reset_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    db.commit()
    # Sent after the response, so response time does not differ for real accounts.
    background.add_task(_mail_reset_link, user.email, token)


@router.post("/password/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(payload: ResetPassword, db: Session = Depends(get_db)) -> None:
    new_hash = hash_password(payload.new_password)
    row = db.execute(
        update(User)
        .where(
            User.reset_hash == digest_token(payload.token),
            User.reset_expires_at > datetime.now(timezone.utc),
            User.is_active.is_(True),
        )
        .values(password_hash=new_hash, reset_hash=None, reset_expires_at=None)
        .returning(User.id, User.email)
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="This link is invalid, used or expired.")
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == row.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    db.commit()
    reset_account_delay(row.email)
