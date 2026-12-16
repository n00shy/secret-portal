import secrets
import smtplib
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.api.auth import get_current_session, require_csrf
from app.core.mailer import send_invitation
from app.core.secret_store import delete_secrets
from app.core.security import digest_token, hash_password
from app.db import get_db
from app.models import TokenRequest, User, UserSession

router = APIRouter(prefix="/admin/users", tags=["administration"])


def require_admin(session: UserSession = Depends(get_current_session)) -> UserSession:
    if session.user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )
    return session


class NewEmployee(BaseModel):
    email: EmailStr


class UserSummary(BaseModel):
    id: int
    email: str
    role: str
    is_active: bool
    setup_required: bool


def _summary(user: User) -> dict:
    return {field: getattr(user, field) for field in UserSummary.model_fields}


@router.get("", response_model=list[UserSummary])
def list_users(
    session: UserSession = Depends(require_admin), db: Session = Depends(get_db)
) -> list[dict]:
    return [_summary(u) for u in db.scalars(select(User).order_by(User.email))]


def _invite(db: Session, user: User) -> None:
    """Issue a fresh link (replacing any older one) and commit only if the mail was sent."""
    token = secrets.token_urlsafe(32)
    user.invite_hash = digest_token(token)
    user.invite_expires_at = datetime.now(timezone.utc) + timedelta(hours=24)
    db.flush()
    try:
        send_invitation(user.email, token)
    except (OSError, RuntimeError, smtplib.SMTPException) as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="The invitation email could not be sent."
        ) from exc
    db.commit()


@router.post("", response_model=UserSummary, status_code=status.HTTP_201_CREATED)
def create_employee(
    request: Request,
    payload: NewEmployee,
    session: UserSession = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    require_csrf(request, session)
    email = str(payload.email).strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This email already exists.")
    # Random password nobody knows: the employee chooses one through the invitation.
    user = User(email=email, password_hash=hash_password(secrets.token_urlsafe(32)), role="employee", setup_required=True)
    db.add(user)
    _invite(db, user)
    return _summary(user)


@router.post("/{user_id}/invite", status_code=status.HTTP_204_NO_CONTENT)
def resend_invitation(
    user_id: int,
    request: Request,
    session: UserSession = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    require_csrf(request, session)
    user = db.get(User, user_id)
    if user is None or user.role != "employee" or not user.is_active or not user.setup_required:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending invitation for this user.")
    # Sessions opened with an earlier link stop working.
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    _invite(db, user)


@router.post("/{user_id}/disable", status_code=status.HTTP_204_NO_CONTENT)
def disable_employee(
    user_id: int,
    request: Request,
    session: UserSession = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    require_csrf(request, session)

    if user_id == session.user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot disable your own account.",
        )

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.role != "employee":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This endpoint can only disable employee accounts.",
        )
    if not user.is_active:
        return

    now = datetime.now(timezone.utc)
    user.is_active = False
    involved = or_(TokenRequest.owner_id == user.id, TokenRequest.requester_id == user.id)
    open_ids = list(
        db.scalars(select(TokenRequest.id).where(involved, TokenRequest.status.in_(["pending", "sent"])))
    )
    if open_ids:
        db.execute(update(TokenRequest).where(TokenRequest.id.in_(open_ids)).values(status="revoked"))
        delete_secrets(open_ids)
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
