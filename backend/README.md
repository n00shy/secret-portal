# Secret Portal Backend

FastAPI application for the Secret Portal.

## Current implementation

- FastAPI application entry point and health endpoint.
- SQLAlchemy database configuration for SQLite.
- Initial user and server-side session models.
- Argon2id password hashing and opaque session/CSRF token primitives.
- SQLite foreign-key enforcement and WAL mode.

## Local development

From the `backend/` directory:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API health endpoint is available at `/health`.

The database schema is intentionally not auto-created at application startup. Alembic migrations and the authentication workflows will be added before account data is used.

## Configuration

Settings are read from environment variables or a local `.env` file. Do not commit real credentials, encryption keys, or production configuration. The default cookie setting is secure-only and therefore expects HTTPS when authentication cookies are introduced.
