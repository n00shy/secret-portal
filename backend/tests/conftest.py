import pytest


@pytest.fixture(autouse=True)
def no_account_delay(monkeypatch):
    """API tests run without Redis; the delay logic has its own tests."""
    for name in ("check_account_delay", "record_failed_login", "reset_account_delay"):
        monkeypatch.setattr(f"app.api.auth.{name}", lambda email: None)
