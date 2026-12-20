from unittest.mock import MagicMock

import pyotp
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core import rate_limit
from app.main import app
from tests.test_token_requests import NEW_PASSWORD, PASSWORD, login, make_employee, portal  # noqa: F401


def attempt(email, password, code=None):
    body = {"email": email, "password": password, "totp_code": code}
    return TestClient(app).post("/api/v1/auth/login", json=body)


def reset(token, password):
    body = {"token": token, "new_password": password}
    return TestClient(app).post("/api/v1/auth/password/reset", json=body).status_code


def test_every_login_failure_looks_the_same(portal):
    answers = [
        attempt("nobody@example.com", PASSWORD),
        attempt("admin@example.com", "wrong-password"),
        attempt("admin@example.com", PASSWORD, "000000"),
    ]
    assert {a.status_code for a in answers} == {401}
    assert len({a.json()["detail"] for a in answers}) == 1


def test_totp_code_cannot_be_reused(portal, monkeypatch):
    admin, _ = portal
    secret = pyotp.random_base32()
    monkeypatch.setattr("app.api.auth.match_totp", lambda stored, code: 10**9)
    code = pyotp.TOTP(secret).now()
    assert attempt("admin@example.com", PASSWORD, code).status_code == 200
    assert attempt("admin@example.com", PASSWORD, code).status_code == 401


def test_password_reset_link_works_once_and_ends_sessions(portal, monkeypatch):
    admin, _ = portal
    employee, _ = make_employee(admin, "a@example.com")
    sent = []
    monkeypatch.setattr("app.api.auth.send_password_reset", lambda email, token: sent.append(token))
    client = TestClient(app)
    for email in ("a@example.com", "nobody@example.com"):
        assert client.post("/api/v1/auth/password/forgot", json={"email": email}).status_code == 204
    assert len(sent) == 1

    assert reset(sent[0], "Brand-New-Password-99") == 204
    assert reset(sent[0], "Brand-New-Password-99") == 410
    assert employee.get("/api/v1/auth/me").status_code == 401
    assert attempt("a@example.com", NEW_PASSWORD).status_code == 401
    assert attempt("a@example.com", "Brand-New-Password-99").status_code == 200


def test_delay_grows_and_is_capped():
    assert [rate_limit.delay_for(n) for n in (4, 5, 6, 7, 50)] == [0, 30, 60, 120, 900]


def test_delayed_account_is_rejected(monkeypatch):
    client = MagicMock()
    client.__enter__.return_value = client
    client.ttl.return_value = 60
    monkeypatch.setattr(rate_limit.Redis, "from_url", MagicMock(return_value=client))
    with pytest.raises(HTTPException) as error:
        rate_limit.check_account_delay("a@example.com")
    assert error.value.status_code == 429


def _cli_db(monkeypatch):
    import contextlib

    from app.db import get_db

    db = next(app.dependency_overrides[get_db]())
    monkeypatch.setattr("app.cli.SessionLocal", lambda: contextlib.nullcontext(db))
    return db


def _answer_with_real_code(monkeypatch):
    seen = {}
    real = pyotp.random_base32

    def fake_random():
        seen["secret"] = real()
        return seen["secret"]

    monkeypatch.setattr("app.cli.pyotp.random_base32", fake_random)
    monkeypatch.setattr("builtins.input", lambda prompt="": pyotp.TOTP(seen["secret"]).now())


def test_reset_admin_totp_activates_only_after_a_valid_code(portal, monkeypatch, capsys):
    from sqlalchemy import select

    from app.cli import reset_admin_totp
    from app.models import User

    db = _cli_db(monkeypatch)
    old = db.scalar(select(User).where(User.email == "admin@example.com")).totp_secret
    _answer_with_real_code(monkeypatch)
    reset_admin_totp("admin@example.com")
    user = db.scalar(select(User).where(User.email == "admin@example.com"))
    assert user.totp_secret != old and user.last_totp_step is None
    assert "Scan this QR code" in capsys.readouterr().out


def test_reset_admin_totp_keeps_old_secret_when_code_is_wrong(portal, monkeypatch):
    from sqlalchemy import select

    from app.cli import reset_admin_totp
    from app.models import User

    db = _cli_db(monkeypatch)
    old = db.scalar(select(User).where(User.email == "admin@example.com")).totp_secret
    monkeypatch.setattr("builtins.input", lambda prompt="": "000000")
    with pytest.raises(SystemExit):
        reset_admin_totp("admin@example.com")
    assert db.scalar(select(User).where(User.email == "admin@example.com")).totp_secret == old
