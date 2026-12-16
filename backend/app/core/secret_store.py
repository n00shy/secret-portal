"""Short-lived, read-once secrets: encrypted with Fernet, kept only in Redis."""

from collections.abc import Iterator
from contextlib import contextmanager

from cryptography.fernet import Fernet
from fastapi import HTTPException, status
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import settings

SECRET_TTL_SECONDS = 24 * 60 * 60


def _key(request_id: int) -> str:
    return f"secret:{request_id}"


def _fernet() -> Fernet:
    key = settings.secret_encryption_key
    if key is None:
        raise RuntimeError("SECRET_ENCRYPTION_KEY must be configured.")
    return Fernet(key.get_secret_value().encode("ascii"))


@contextmanager
def _redis() -> Iterator[Redis]:
    try:
        with Redis.from_url(settings.redis_url, decode_responses=True) as client:
            yield client
    except RedisError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Secret storage is temporarily unavailable.",
        ) from exc


def put_secret(request_id: int, value: str) -> None:
    encrypted = _fernet().encrypt(value.encode()).decode()
    with _redis() as client:
        client.set(_key(request_id), encrypted, ex=SECRET_TTL_SECONDS)


def take_secret(request_id: int) -> str | None:
    """Return the secret and delete it in one atomic step (Redis 6.2+)."""
    fernet = _fernet()
    with _redis() as client:
        encrypted = client.getdel(_key(request_id))
    return None if encrypted is None else fernet.decrypt(encrypted.encode()).decode()


def delete_secrets(request_ids: list[int]) -> None:
    if request_ids:
        with _redis() as client:
            client.delete(*[_key(i) for i in request_ids])
