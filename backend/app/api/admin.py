from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.auth import get_current_session, require_csrf
from app.db import get_db
from app.models import User, UserSession

router = APIRouter(prefix="/admin/users", tags=["administration"])


def require_admin(session: UserSession = Depends(get_current_session)) -> UserSession:
    if session.user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )
    return session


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
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
