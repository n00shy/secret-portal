import contextlib
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import secret_store
from app.core.config import settings
from app.core.security import encrypt_totp_secret, hash_password
from app.db import Base, get_db
from app.main import app
from app.models import User

PASSWORD = "Correct-Horse-Battery-42"
NEW_PASSWORD = "Another-Long-Password-7"


class FakeRedis(dict):
    def set(self, key, value, ex):
        assert ex == 86400
        self[key] = value

    def getdel(self, key):
        return self.pop(key, None)

    def delete(self, *keys):
        for key in keys:
            self.pop(key, None)


@pytest.fixture
def portal(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    def override_get_db():
        with session() as db:
            yield db

    store = FakeRedis()
    monkeypatch.setattr(secret_store, "_redis", lambda: contextlib.nullcontext(store))
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "totp_encryption_key", SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr(settings, "secret_encryption_key", SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr("app.api.auth.consume_login_attempt", lambda request, email: None)
    monkeypatch.setattr("app.api.auth.clear_login_attempts", lambda request, email: None)
    app.dependency_overrides[get_db] = override_get_db

    admin_totp = pyotp.random_base32()
    with session() as db:
        db.add(
            User(
                email="admin@example.com",
                password_hash=hash_password(PASSWORD),
                role="admin",
                totp_secret=encrypt_totp_secret(admin_totp),
            )
        )
        db.commit()

    admin = login("admin@example.com", PASSWORD, pyotp.TOTP(admin_totp).now())
    yield admin, store
    app.dependency_overrides.clear()
    engine.dispose()


def login(email, password, code=None):
    client = TestClient(app)
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password, "totp_code": code})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = client.cookies[settings.csrf_cookie_name]
    return client


def invite(admin, email):
    links = {}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.api.admin.send_invitation", lambda to, token: links.update(token=token))
        created = admin.post("/api/v1/admin/users", json={"email": email})
    assert created.status_code == 201
    return created.json()["id"], links["token"]


def accept(token):
    client = TestClient(app)
    response = client.post("/api/v1/auth/invite/accept", json={"token": token})
    if response.status_code == 200:
        client.headers["X-CSRF-Token"] = client.cookies[settings.csrf_cookie_name]
    return client, response.status_code


def make_employee(admin, email):
    user_id, token = invite(admin, email)
    client, code = accept(token)
    assert code == 200
    assert client.get("/api/v1/requests").status_code == 403  # setup not finished
    done = client.post("/api/v1/auth/setup/complete", json={"new_password": NEW_PASSWORD})
    assert done.status_code == 200
    login(email, NEW_PASSWORD)
    return client, user_id


def send_token(asker, owner, owner_id):
    created = asker.post("/api/v1/requests", json={"owner_id": owner_id, "reason": "deploy"})
    assert created.status_code == 201
    path = f"/api/v1/requests/{created.json()['id']}"
    assert owner.post(f"{path}/send", json={"token": "s3cr3t-value"}).status_code == 204
    return path


def test_token_is_encrypted_and_opens_only_once_for_the_requester(portal):
    admin, store = portal
    asker, _ = make_employee(admin, "a@example.com")
    owner, owner_id = make_employee(admin, "b@example.com")
    other, _ = make_employee(admin, "c@example.com")
    path = send_token(asker, owner, owner_id)

    assert "s3cr3t-value" not in str(store)
    for intruder in (owner, other):
        assert intruder.post(f"{path}/open").status_code == 404
    assert admin.post(f"{path}/open").status_code == 403
    assert asker.post(f"{path}/open").json() == {"token": "s3cr3t-value"}
    assert asker.post(f"{path}/open").status_code == 404
    assert not store


def test_sender_can_revoke_before_it_is_opened(portal):
    admin, store = portal
    asker, _ = make_employee(admin, "a@example.com")
    owner, owner_id = make_employee(admin, "b@example.com")
    path = send_token(asker, owner, owner_id)

    assert asker.post(f"{path}/revoke").status_code == 404
    assert owner.post(f"{path}/revoke").status_code == 204
    assert asker.post(f"{path}/open").status_code == 404
    assert not store


def test_expired_token_and_disabled_sender(portal):
    admin, store = portal
    asker, _ = make_employee(admin, "a@example.com")
    owner, owner_id = make_employee(admin, "b@example.com")

    expired = send_token(asker, owner, owner_id)
    store.clear()  # what the Redis TTL does
    assert asker.post(f"{expired}/open").status_code == 410

    pending = send_token(asker, owner, owner_id)
    assert admin.post(f"/api/v1/admin/users/{owner_id}/disable").status_code == 204
    assert asker.post(f"{pending}/open").status_code == 404
    assert not store


def test_employee_cannot_manage_users(portal):
    admin, _ = portal
    employee, _ = make_employee(admin, "a@example.com")
    assert employee.get("/api/v1/admin/users").status_code == 403
    assert employee.post("/api/v1/admin/users", json={"email": "x@example.com"}).status_code == 403


def test_invitation_works_once(portal):
    admin, _ = portal
    _, token = invite(admin, "a@example.com")
    assert accept(token)[1] == 200
    assert accept(token)[1] == 410


def test_invitation_expires(portal):
    admin, _ = portal
    user_id, token = invite(admin, "a@example.com")
    for db in app.dependency_overrides[get_db]():
        db.get(User, user_id).invite_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert accept(token)[1] == 410


def test_failed_email_creates_no_user(portal, monkeypatch):
    admin, _ = portal

    def fail(to, token):
        raise OSError("mail server down")

    monkeypatch.setattr("app.api.admin.send_invitation", fail)
    assert admin.post("/api/v1/admin/users", json={"email": "a@example.com"}).status_code == 502
    assert len(admin.get("/api/v1/admin/users").json()) == 1
