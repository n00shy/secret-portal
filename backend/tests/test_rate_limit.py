from unittest.mock import MagicMock

from fastapi import HTTPException
from starlette.requests import Request

from app.core import rate_limit


def make_request(client_host="192.0.2.10"):
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/auth/login",
        "raw_path": b"/api/v1/auth/login",
        "query_string": b"",
        "headers": [],
        "client": (client_host, 12345),
        "server": ("testserver", 80),
    }
    return Request(scope)


def test_rate_limiter_uses_shared_redis_atomic_script(monkeypatch):
    redis_client = MagicMock()
    redis_client.eval.return_value = [1, 0]
    redis_context = MagicMock()
    redis_context.__enter__.return_value = redis_client
    redis_context.__exit__.return_value = False
    factory = MagicMock(return_value=redis_context)
    monkeypatch.setattr(rate_limit.Redis, "from_url", factory)

    rate_limit.consume_login_attempt(make_request(), "employee@example.test")

    redis_client.eval.assert_called_once()
    args = redis_client.eval.call_args.args
    assert args[1] == 2
    assert args[2].startswith("login:ip:")
    assert args[3].startswith("login:pair:")


def test_rate_limiter_returns_429_when_limit_is_exceeded(monkeypatch):
    redis_client = MagicMock()
    redis_client.eval.return_value = [0, 240]
    redis_context = MagicMock()
    redis_context.__enter__.return_value = redis_client
    redis_context.__exit__.return_value = False
    monkeypatch.setattr(
        rate_limit.Redis,
        "from_url",
        MagicMock(return_value=redis_context),
    )

    try:
        rate_limit.consume_login_attempt(make_request(), "employee@example.test")
        assert False, "Expected HTTP 429"
    except HTTPException as exc:
        assert exc.status_code == 429
        assert exc.headers["Retry-After"] == "240"


def test_rate_limiter_fails_closed_when_redis_is_unavailable(monkeypatch):
    from redis.exceptions import ConnectionError

    monkeypatch.setattr(
        rate_limit.Redis,
        "from_url",
        MagicMock(side_effect=ConnectionError("redis unavailable")),
    )

    try:
        rate_limit.consume_login_attempt(make_request(), "employee@example.test")
        assert False, "Expected HTTP 503"
    except HTTPException as exc:
        assert exc.status_code == 503
