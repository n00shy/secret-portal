# Secret Portal Backend

FastAPI application for the Secret Portal.

## Current implementation

- FastAPI application and health endpoint.
- SQLite / SQLAlchemy database configuration.
- Alembic migration for users and server-side sessions.
- Argon2id password hashing.
- Opaque random session and CSRF tokens; only token digests are stored.
- Login, current-user and logout endpoints.
- Redis-backed atomic login throttling: 5 attempts per IP/email pair and 30 attempts per client IP per 15-minute window.
- HttpOnly session cookie and CSRF double-submit validation.
- Mandatory TOTP verification for Admin accounts.
- TOTP secrets encrypted at rest using a key supplied outside the repository.
- One-time local Admin bootstrap command; no public registration endpoint.
- Email-based password reset with a 30-minute, single-use link; completing a reset revokes all active sessions.

## Local development

From this directory:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Start Redis locally in a separate terminal:

```bash
docker run --rm --name secret-portal-redis -p 127.0.0.1:6379:6379 redis:7-alpine redis-server --save "" --appendonly no
```

The default connection is `redis://localhost:6379/0`. Login deliberately returns HTTP 503 if Redis is unavailable; the brute-force protection is not silently bypassed.

Create a local `.env` file (never commit it). Generate a Fernet key:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set the generated value as `TOTP_ENCRYPTION_KEY`. Run the command again and set the second value as `SECRET_ENCRYPTION_KEY`. For local HTTP development only, set `COOKIE_SECURE=false`. Production must use HTTPS and keep secure cookies enabled. You can override `REDIS_URL`, `LOGIN_RATE_LIMIT_MAX_ATTEMPTS`, `LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS`, and `LOGIN_RATE_LIMIT_WINDOW_SECONDS` through the environment.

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

Health check: `GET /health`

Run the automated tests from `backend/` with `pytest -q`.

## Authentication API

- `POST /api/v1/auth/login` — JSON body: `email`, `password`, and required `totp_code` for Admin (employees sign in with email and password).
- `GET /api/v1/auth/me` — returns the authenticated account.
- `POST /api/v1/auth/logout` — requires the CSRF cookie to be echoed in the `X-CSRF-Token` request header.
- `POST /api/v1/admin/users/{user_id}/disable` — Admin-only; requires CSRF validation, disables an employee account, and revokes all of that employee's active sessions. Admin accounts and the current Admin session cannot be disabled through this endpoint.

The CSRF cookie is intentionally readable by the browser so the frontend can copy it into the request header. The session cookie is HttpOnly.

## Configuration

Environment variables are loaded through Pydantic Settings. Never commit `.env`, real credentials, TOTP encryption keys, session tokens, or production configuration.

## Current limitations

- Reactivation and broader role management are not implemented.
- Redis is required for login throttling. If Redis is unavailable, login returns HTTP 503 rather than bypassing protection. Configure trusted proxy handling before deploying behind a reverse proxy; the limiter deliberately does not trust arbitrary `X-Forwarded-For` headers.
- The bootstrap command is intended for a single initial operator and must not be run concurrently.

## Token requests

- The Admin invites employees (`POST /api/v1/admin/users`). The emailed link is valid for 24 hours and works once (`/api/v1/auth/invite/accept`); the employee then sets a password (`/setup/complete`) and signs in with email and password. TOTP is required for the Admin only. Pending invitations can be resent (`/admin/users/{id}/invite`).
- An employee requests a token from a colleague (`POST /api/v1/requests`); the colleague sends it (`/{id}/send`) and can revoke it before it is opened (`/{id}/revoke`).
- The requester can open it once (`/{id}/open`). It is kept only in Redis, encrypted, for up to 24 hours. SQLite stores only the request and its state.
- Keep Redis persistence disabled so secrets are not written to disk. A Redis restart drops unopened tokens.

## Email

Set `SMTP_HOST`, `SMTP_PORT` (587, STARTTLS), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` and `APP_URL` (the public frontend URL) in `.env`. With no `SMTP_HOST` and `ENVIRONMENT=development`, the invitation link is printed in the API log instead. Set `ENVIRONMENT=production` when deploying.

## Sign-in protection and password reset

- Every failed login returns the same 401 message, and unknown emails cost the same password-hashing time.
- A TOTP code is accepted once.
- After 4 failures an account is delayed (30s, doubling, at most 15 minutes), whatever the IP. Someone can delay another user this way, which is why it is capped and never a permanent lock.
- `POST /api/v1/auth/password/forgot` emails a 30-minute, single-use link; `/password/reset` sets the password and ends all sessions.

## Container image

`backend/Dockerfile` builds a runtime-only image (no pytest) that runs as UID 10001. The SQLite file lives in `/app/data`, so mount a persistent volume there and make it writable by that UID (in Kubernetes: `fsGroup: 10001`).

- Migrations are a separate step with the same image: `alembic upgrade head`.
- Behind a reverse proxy set `FORWARDED_ALLOW_IPS` to the proxy address, otherwise the login rate limiter sees the proxy as the only client.
- Run a single replica while the database is SQLite.
