import pytest

from app.core.security import digest_token, hash_password, new_csrf_token, new_session_token, verify_password


def test_password_hash_verifies_and_is_not_plaintext():
    password = "Correct-Horse-Battery-42"
    password_hash = hash_password(password)

    assert password_hash != password
    assert verify_password(password_hash, password)
    assert not verify_password(password_hash, "wrong-password")


def test_password_policy_rejects_short_password():
    with pytest.raises(ValueError):
        hash_password("short")


def test_session_and_csrf_tokens_are_random_and_hashed():
    session_token = new_session_token()
    csrf_token = new_csrf_token()

    assert len(session_token) >= 40
    assert len(csrf_token) >= 40
    assert digest_token(session_token) != session_token
    assert digest_token(session_token) != digest_token(new_session_token())
