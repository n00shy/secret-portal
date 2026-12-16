import hashlib
import hmac
import secrets
import time

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

_password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def encrypt_totp_secret(secret: str) -> str:
    key = settings.totp_encryption_key
    if key is None:
        raise RuntimeError("TOTP_ENCRYPTION_KEY must be configured.")
    return Fernet(key.get_secret_value().encode("ascii")).encrypt(secret.encode()).decode()


def decrypt_totp_secret(encrypted_secret: str) -> str:
    key = settings.totp_encryption_key
    if key is None:
        raise RuntimeError("TOTP_ENCRYPTION_KEY must be configured.")
    try:
        return Fernet(key.get_secret_value().encode("ascii")).decrypt(
            encrypted_secret.encode()
        ).decode()
    except InvalidToken as exc:
        raise RuntimeError("Unable to decrypt the stored TOTP secret.") from exc


def match_totp(encrypted_secret: str | None, code: str | None) -> int | None:
    """Return the time step the code belongs to (one step of clock drift), or None."""
    if not encrypted_secret or not code or len(code) != 6 or not code.isdigit():
        return None
    totp = pyotp.TOTP(decrypt_totp_secret(encrypted_secret))
    now_step = int(time.time()) // totp.interval
    for step in (now_step - 1, now_step, now_step + 1):
        if hmac.compare_digest(totp.at(step * totp.interval), code):
            return step
    return None


# Verified when the email is unknown, so both cases cost the same time.
DUMMY_PASSWORD_HASH = _password_hasher.hash(secrets.token_urlsafe(32))
