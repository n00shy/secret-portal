from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.core.config import settings
from app.db import Base, get_db
from app.main import app
from app.models import User


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    with TestingSessionLocal() as db:
        db.add(
            User(
                email="employee@example.test",
                password_hash=hash_password("Correct-Horse-Battery-42"),
                role="employee",
                is_active=True,
            )
        )
        db.commit()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr("app.api.auth.consume_login_attempt", lambda request, email: None)
    monkeypatch.setattr("app.api.auth.clear_login_attempts", lambda request, email: None)
    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_login_me_and_logout_requires_csrf(client):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "employee@example.test", "password": "Correct-Horse-Battery-42"},
    )
    assert login.status_code == 200
    assert login.json()["role"] == "employee"
    assert "httponly" in login.headers.get("set-cookie", "").lower()

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "employee@example.test"

    denied = client.post("/api/v1/auth/logout")
    assert denied.status_code == 403

    csrf_token = client.cookies.get(settings.csrf_cookie_name)
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert logout.status_code == 204

    after_logout = client.get("/api/v1/auth/me")
    assert after_logout.status_code == 401


def test_invalid_password_is_rejected(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "employee@example.test", "password": "not-the-password"},
    )
    assert response.status_code == 401

def test_login_returns_rate_limit_response_before_password_check(client, monkeypatch):
    from fastapi import HTTPException

    def reject(_request, _email):
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": "120"},
        )

    monkeypatch.setattr("app.api.auth.consume_login_attempt", reject)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "employee@example.test", "password": "Correct-Horse-Battery-42"},
    )
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "120"
