from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Secret Portal API"
    environment: str = "development"
    database_url: str = "sqlite:///./data/secret_portal.db"
    redis_url: str = "redis://localhost:6379/0"
    login_rate_limit_max_attempts: int = 5
    login_rate_limit_ip_max_attempts: int = 30
    login_rate_limit_window_seconds: int = 900

    session_cookie_name: str = "secret_portal_session"
    csrf_cookie_name: str = "secret_portal_csrf"
    session_ttl_hours: int = 12
    cookie_secure: bool = True
    cookie_samesite: str = "lax"
    totp_encryption_key: SecretStr | None = None
    secret_encryption_key: SecretStr | None = None
    app_url: str = "http://localhost:5173"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.database_url.startswith("sqlite:///"):
        db_path = settings.database_url.removeprefix("sqlite:///")
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    return settings


settings = get_settings()
