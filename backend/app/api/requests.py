from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.api.auth import get_current_session, require_csrf
from app.core import secret_store
from app.db import get_db
from app.models import TokenRequest, User, UserSession

router = APIRouter(tags=["token requests"])


def require_employee(session: UserSession = Depends(get_current_session)) -> UserSession:
    if session.user.role != "employee" or session.user.setup_required:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee access required.")
    return session


class Colleague(BaseModel):
    id: int
    email: str


class NewRequest(BaseModel):
    owner_id: int
    reason: str = Field(min_length=1, max_length=200)


class SendSecret(BaseModel):
    token: str = Field(min_length=1, max_length=4096)


class OpenedSecret(BaseModel):
    token: str


class RequestView(BaseModel):
    id: int
    requester_email: str
    owner_email: str
    reason: str
    status: str
    created_at: datetime
    expires_at: datetime | None


class RequestList(BaseModel):
    incoming: list[RequestView]
    outgoing: list[RequestView]


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _view(item: TokenRequest) -> RequestView:
    state = item.status
    if state == "sent" and item.expires_at and _utc(item.expires_at) <= datetime.now(timezone.utc):
        state = "expired"
    return RequestView(
        id=item.id,
        requester_email=item.requester.email,
        owner_email=item.owner.email,
        reason=item.reason,
        status=state,
        created_at=_utc(item.created_at),
        expires_at=_utc(item.expires_at) if item.expires_at else None,
    )


def _transition(db: Session, *where, **values) -> None:
    """Conditional update, so two concurrent calls cannot both succeed."""
    result = db.execute(update(TokenRequest).where(*where).values(**values))
    if result.rowcount != 1:
        db.rollback()
        # Same answer for "not yours" and "wrong state": do not reveal other requests.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not available.")


@router.get("/colleagues", response_model=list[Colleague])
def colleagues(
    session: UserSession = Depends(require_employee), db: Session = Depends(get_db)
) -> list[Colleague]:
    users = db.scalars(
        select(User)
        .where(
            User.role == "employee",
            User.is_active.is_(True),
            User.setup_required.is_(False),
            User.id != session.user_id,
        )
        .order_by(User.email)
    )
    return [Colleague(id=u.id, email=u.email) for u in users]


@router.get("/requests", response_model=RequestList)
def list_requests(
    session: UserSession = Depends(require_employee), db: Session = Depends(get_db)
) -> RequestList:
    me = session.user_id
    items = db.scalars(
        select(TokenRequest)
        .where(or_(TokenRequest.owner_id == me, TokenRequest.requester_id == me))
        .order_by(TokenRequest.id.desc())
        .limit(100)
    ).all()
    return RequestList(
        incoming=[_view(i) for i in items if i.owner_id == me],
        outgoing=[_view(i) for i in items if i.requester_id == me],
    )


@router.post("/requests", response_model=RequestView, status_code=status.HTTP_201_CREATED)
def create_request(
    request: Request,
    payload: NewRequest,
    session: UserSession = Depends(require_employee),
    db: Session = Depends(get_db),
) -> RequestView:
    require_csrf(request, session)
    owner = db.get(User, payload.owner_id)
    if (
        owner is None
        or owner.id == session.user_id
        or owner.role != "employee"
        or not owner.is_active
        or owner.setup_required
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose another active employee.")
    item = TokenRequest(requester_id=session.user_id, owner_id=owner.id, reason=payload.reason)
    db.add(item)
    db.commit()
    return _view(item)


@router.post("/requests/{request_id}/send", status_code=status.HTTP_204_NO_CONTENT)
def send_secret(
    request_id: int,
    request: Request,
    payload: SendSecret,
    session: UserSession = Depends(require_employee),
    db: Session = Depends(get_db),
) -> None:
    require_csrf(request, session)
    _transition(
        db,
        TokenRequest.id == request_id,
        TokenRequest.owner_id == session.user_id,
        TokenRequest.status == "pending",
        status="sent",
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=secret_store.SECRET_TTL_SECONDS),
    )
    secret_store.put_secret(request_id, payload.token)
    db.commit()


@router.post("/requests/{request_id}/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_secret(
    request_id: int,
    request: Request,
    session: UserSession = Depends(require_employee),
    db: Session = Depends(get_db),
) -> None:
    require_csrf(request, session)
    _transition(
        db,
        TokenRequest.id == request_id,
        TokenRequest.owner_id == session.user_id,
        TokenRequest.status == "sent",
        status="revoked",
    )
    secret_store.delete_secrets([request_id])
    db.commit()


@router.post("/requests/{request_id}/open", response_model=OpenedSecret)
def open_secret(
    request_id: int,
    request: Request,
    response: Response,
    session: UserSession = Depends(require_employee),
    db: Session = Depends(get_db),
) -> OpenedSecret:
    require_csrf(request, session)
    _transition(
        db,
        TokenRequest.id == request_id,
        TokenRequest.requester_id == session.user_id,
        TokenRequest.status == "sent",
        status="opened",
    )
    value = secret_store.take_secret(request_id)
    if value is None:
        db.execute(update(TokenRequest).where(TokenRequest.id == request_id).values(status="expired"))
        db.commit()
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="This token has expired.")
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return OpenedSecret(token=value)
