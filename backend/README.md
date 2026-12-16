# Secret Portal Backend

FastAPI application for the Secret Portal.

## Current implementation

- FastAPI application and health endpoint.
- SQLite / SQLAlchemy database configuration.
- Alembic migration for users and server-side sessions.
- Argon2id password hashing.
- Opaque random session and CSRF tokens; only token digests are stored.
- Login, current-user and logout endpoints.
- HttpOnly session cookie and CSRF double-submit validation.
- Mandatory TOTP verification for Admin accounts.
- TOTP secrets encrypted at rest using a key supplied outside the repository.
- One-time local Admin bootstrap command; no public registration endpoint.

## Local development

From this directory:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a local `.env` file (never commit it). Generate a Fernet key:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set the generated value as `TOTP_ENCRYPTION_KEY`. For local HTTP development only, set `COOKIE_SECURE=false`. Production must use HTTPS and keep secure cookies enabled.

Apply the schema:

```bash
alembic upgrade head
```

Create the first Admin account:

```bash
python -m app.cli create-admin --email admin@example.com
```

The command prompts for the password and prints a TOTP provisioning URI once. Add it to an authenticator app and keep the authenticator available. The database must already be migrated and must not contain users.

Run the API:

```bash
uvicorn app.main:app --reload
```

Health check: `GET /health`\n\nRun the automated tests from `backend/` with `pytest -q`.

## Authentication API

- `POST /api/v1/auth/login` — JSON body: `email`, `password`, and required `totp_code` for Admin (also required for employees if they have TOTP enabled).
- `GET /api/v1/auth/me` — returns the authenticated account.
- `POST /api/v1/auth/logout` — requires the CSRF cookie to be echoed in the `X-CSRF-Token` request header.\n- `POST /api/v1/admin/users/{user_id}/disable` — Admin-only; requires CSRF validation, disables an employee account, and revokes all of that employee's active sessions. Admin accounts and the current Admin session cannot be disabled through this endpoint.

The CSRF cookie is intentionally readable by the browser so the frontend can copy it into the request header. The session cookie is HttpOnly.

## Configuration

Environment variables are loaded through Pydantic Settings. Never commit `.env`, real credentials, TOTP encryption keys, session tokens, or production configuration.

## Current limitations

- No invitation or employee provisioning API yet.\n- Employee disabling is implemented, but user listing, reactivation, and broader role management are not implemented.
- No password-reset email flow yet.
- No login rate limiter yet; do not expose this API publicly until rate limiting and operational protections are added.
- Admin TOTP enrollment is performed during the one-time bootstrap command. Employee TOTP enrollment is not implemented yet.
- The bootstrap command is intended for a single initial operator and must not be run concurrently.
- Automated tests cover password/token primitives, employee login/logout, CSRF enforcement, and Admin employee disabling/session revocation. They still need to be executed in a dependency-complete environment before this milestone is considered verified.
