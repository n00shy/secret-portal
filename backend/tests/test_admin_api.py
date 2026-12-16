from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.security import digest_token, hash_password
from app.db import Base, get_db
from app.main import app
from app.models import User, UserSession


@pytest.fixture
def admin_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    with testing_session() as db:
        admin = User(
            email="admin@example.test",
            password_hash=hash_password("Correct-Horse-Battery-42"),
            role="admin",
            is_active=True,
        )
        employee = User(
            email="employee@example.test",
            password_hash=hash_password("Correct-Horse-Battery-42"),
            role="employee",
            is_active=True,
        )
        db.add_all([admin, employee])
        db.flush()
        db.add_all(
            [
                UserSession(
                    user_id=admin.id,
                    token_hash=digest_token("admin-session-token"),
                    csrf_hash=digest_token("admin-csrf-token"),
                    expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                ),
                UserSession(
                    user_id=employee.id,
                    token_hash=digest_token("employee-session-token"),
                    csrf_hash=digest_token("employee-csrf-token"),
                    expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
                ),
            ]
        )
        db.commit()
        employee_id = employee.id

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(settings, "cookie_secure", False)
    with TestClient(app) as client:
        client.cookies.set(settings.session_cookie_name, "admin-session-token")
        client.cookies.set(settings.csrf_cookie_name, "admin-csrf-token")
        yield client, testing_session, employee_id

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_admin_disables_employee_and_revokes_all_sessions(admin_client):
    client, testing_session, employee_id = admin_client

    response = client.post(
        f"/api/v1/admin/users/{employee_id}/disable",
        headers={"X-CSRF-Token": "admin-csrf-token"},
    )
    assert response.status_code == 204

    with testing_session() as db:
        employee = db.get(User, employee_id)
        sessions = db.scalars(
            select(UserSession).where(UserSession.user_id == employee_id)
        ).all()
        assert employee.is_active is False
        assert sessions
        assert all(session.revoked_at is not None for session in sessions)


def test_admin_disable_requires_csrf(admin_client):
    client, _, employee_id = admin_client
    response = client.post(f"/api/v1/admin/users/{employee_id}/disable")
    assert response.status_code == 403


def test_admin_cannot_disable_own_account(admin_client):
    client, testing_session, _ = admin_client
    with testing_session() as db:
        admin = db.scalar(select(User).where(User.email == "admin@example.test"))
        admin_id = admin.id

    response = client.post(
        f"/api/v1/admin/users/{admin_id}/disable",
        headers={"X-CSRF-Token": "admin-csrf-token"},
    )
    assert response.status_code == 400
