# Secret Portal

A small internal portal for passing short-lived secrets between employees.

- An employee asks a colleague for a token. The colleague sends it as text.
- The token lives only in Redis (Fernet-encrypted), for 24 hours at most.
- It is deleted the moment the requester opens it. The sender can revoke it before that.
- The admin invites employees by email (link valid 24 h, single use). Employees sign in with email and password. The admin also needs a TOTP code.
- Password reset by email (link valid 30 min, single use).

## Stack

| Part | Technology |
|---|---|
| Backend | FastAPI, SQLAlchemy, Alembic, SQLite, Redis, Argon2id, pyotp |
| Frontend | React, Vite, TypeScript, nginx (unprivileged) |
| Images | Multi-stage Dockerfiles, non-root, GHCR (amd64 and arm64) |
| CI | GitHub Actions: tests, Gitleaks, Trivy gate, image build and push |
| Infrastructure | Terraform on AWS (one EC2 Graviton node, k3s), state in S3, OIDC from GitHub Actions |
| Runtime | k3s, Traefik, cert-manager (Let's Encrypt), default-deny NetworkPolicy |

## Repository layout

```
backend/    FastAPI app, migrations, tests            (see backend/README.md)
frontend/   React app and nginx config
deploy/     Kubernetes manifests and deploy.sh        (see deploy/README.md)
infra/      Terraform: bootstrap/ and main/           (see infra/README.md)
.github/    CI and infrastructure workflows
```

## Run it locally

Backend: follow `backend/README.md` (venv, Redis container, `.env`, `alembic upgrade head`, `uvicorn`). Frontend:

```bash
cd frontend && npm ci && npm run dev    # proxies /api to 127.0.0.1:8000
```

Tests: `cd backend && pytest -q`.

## Deploy on AWS from zero

Do the steps in this order. The `infra/` and `deploy/` READMEs have the details.

1. **CI and images.** Push to `main`. CI must be green so images exist in GHCR. Then make both packages public (GitHub profile > Packages > each package > Package settings > Change visibility). Private packages cannot be pulled by k3s without credentials.
2. **State bucket and bootstrap** (once per AWS account, from a terminal with AWS CLI and Terraform 1.10 or newer):
   ```bash
   cd infra && BUCKET=$(./scripts/create-state-bucket.sh | tail -1)
   cd bootstrap
   terraform init -backend-config="bucket=$BUCKET" -backend-config="region=us-west-1"
   terraform plan -var="state_bucket=$BUCKET" -out=tfplan && terraform apply tfplan
   terraform output
   ```
3. **Secrets in SSM** (never in git or Terraform state):
   ```bash
   ./scripts/put-secrets.sh
   aws ssm put-parameter --region us-west-1 --name /secret-portal/smtp-password \
     --type SecureString --overwrite --value '<gmail app password, no spaces>'
   ```
4. **GitHub repository variables** (Settings > Secrets and variables > Actions > **Variables** tab, not Secrets): `AWS_REGION`, `TF_STATE_BUCKET`, `AWS_PLAN_ROLE_ARN`, `AWS_APPLY_ROLE_ARN`, `PERMISSIONS_BOUNDARY_ARN`, `DLM_ROLE_ARN`, `ALERT_EMAIL`. Create an environment named `production` with a required reviewer, limited to `main`.
5. **Create the infrastructure.** Actions > Infra > Run workflow on `main`, review the plan, approve. Note `instance_id` and `hostname` from the outputs.
6. **Wait for the first boot**, then open a shell (no SSH, SSM only):
   ```bash
   aws ssm start-session --region us-west-1 --target <instance_id>
   sudo -i
   tail /var/log/secret-portal-bootstrap.log     # wait for "bootstrap finished"
   ```
7. **Deploy the app** on the node:
   ```bash
   git clone --depth 1 https://github.com/n00shy/secret-portal && cd secret-portal/deploy
   APP_HOST=<hostname, like 1-2-3-4.sslip.io> \
   LETSENCRYPT_EMAIL=<your email> \
   IMAGE_TAG=<full commit sha of a green CI run on main> \
   SMTP_USER=<gmail address that owns the app password> \
   ./deploy.sh
   ```
8. **Create the admin** (the database starts empty):
   ```bash
   kubectl -n secret-portal exec -it deploy/backend -- python -m app.cli create-admin --email <you>
   ```
   It shows a QR code in the terminal. Scan it with your authenticator app, then type the 6-digit code the app shows. The admin is created only after that code is valid, so a bad enrollment can never lock you out.
9. **Check:** `kubectl -n secret-portal get pods,certificate` (pods Running, certificate READY True), sign in, try "Forgot password", invite a second email.

### Day-2 operations

| Task | How |
|---|---|
| Update the app | Wait for green CI on `main`, rerun `deploy.sh` with the new `IMAGE_TAG` |
| Admin lost the authenticator (QR shown, new secret active only after you enter a valid code) | `kubectl -n secret-portal exec -it deploy/backend -- python -m app.cli reset-admin-totp --email <you>` |
| Print the code the server expects (debug) | see the Troubleshooting table below |
| Reset the login delay counters | `kubectl -n secret-portal rollout restart deploy/backend` |
| Resend an invitation | Resend button in the admin user list |

### Cost and teardown

The node runs 24/7, so tear it down when you are only testing: run `terraform destroy` in `infra/main` (the data volume has `prevent_destroy`; remove that guard first if you really want the data gone). After a destroy check, in region `us-west-1`: Elastic IPs (unattached ones are billed), Volumes, and Snapshots (the DLM policy keeps 7). The S3 state bucket, IAM roles, OIDC provider and SSM parameters cost almost nothing and can stay, so the next deploy skips the bootstrap. A new deploy starts with an empty database.

## Troubleshooting: what went wrong and the fix

| Symptom | Cause | Fix |
|---|---|---|
| `Image` scan job fails on Trivy (backend) | `cryptography` pinned below a fixed release | Pin `cryptography>=50,<52`, rerun tests |
| Trivy fails on the nginx image | Alpine base packages out of date | `apk upgrade --no-cache` in the final stage; remaining nginx CVEs are in `.trivyignore.yaml` with an expiry date, remove it once Alpine ships nginx 1.30.7 |
| `InvalidLocationConstraint` creating the state bucket | The shell exported `AWS_REGION=us-east-1`, which must not carry a location constraint | Scripts now pin `us-west-1` |
| `terraform apply` prints "Apply cancelled" after typing yes | Terminal input glitch | `terraform plan -out=tfplan` then `terraform apply tfplan` |
| Infra workflow fails in Validate: invalid DLM description | DLM descriptions allow only letters, digits, spaces, `-` and `_` | Fixed in `backup.tf` |
| Infra workflow skips plan and apply | Values saved as repository **Secrets**, but the workflow reads **Variables** | Recreate them as Variables |
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | New GitHub repositories use immutable OIDC subjects (`repo:<owner>@<id>/<repo>@<id>`), not `repo:owner/name` | Trust policy in `infra/bootstrap/main.tf` uses the immutable prefix. Check yours with `gh api repos/<owner>/<repo>/actions/oidc/customization/sub` |
| Invitation or reset email never arrives; API answers 502 | No SMTP configured (`SMTP_USER` and the `smtp-password` SSM parameter are optional in `deploy.sh`) | Gmail needs 2-Step Verification and an App Password (https://myaccount.google.com/apppasswords); store it in SSM and rerun `deploy.sh` with `SMTP_USER`. The app password only works for the account that created it |
| "Invalid email, password or authenticator code" | One message covers four causes: wrong password, wrong code, reused code, or the per-account delay | Run the debug command below. A TOTP code is accepted once; after 4 failures the delay grows to 15 minutes |
| Authenticator entry never matches | Old entry from a previous deployment, or the setup key was copied wrongly, or the phone clock is not automatic | Delete old entries, run `reset-admin-totp`, scan the QR and confirm with a code (the old secret stays active until the new one is confirmed) |
| `create-admin` says bootstrap is disabled | The database already has users | Use `reset-admin-totp` instead |
| Invite link opens but the email host is wrong | `APP_URL` comes from `APP_HOST` | Rerun `deploy.sh` with the right hostname |

Debug: print the code the server currently expects (compare with your authenticator):

```bash
kubectl -n secret-portal exec deploy/backend -- python -c "import pyotp;from app.db import SessionLocal;from app.models import User;from app.core.security import decrypt_totp_secret as d;u=SessionLocal().query(User).first();print(pyotp.TOTP(d(u.totp_secret)).now())"
```

If the codes match, the password is the problem: use "Forgot password".

If the server code works but your authenticator app's code does not, the app entry is wrong (old entry, a mistyped setup key) or the phone clock is off. Fix the app: turn on automatic time (Google Authenticator: Settings > Time correction for codes > Sync now), delete old entries, run `reset-admin-totp` and add the new key. Do not use the command above as a daily way to sign in: it needs shell access to the node and bypasses the second factor. Treat it as emergency access only.

## Security notes

- The repository is public. No AWS keys, passwords or app passwords belong in it. AWS access uses OIDC; application secrets live in SSM Parameter Store.
- The plan role is read-only and cannot read secrets. The apply role is trusted only for the `production` environment and can create only `secret-portal-*` roles that carry the permissions boundary.
- No SSH and no open Kubernetes API: administration goes through SSM Session Manager.
- Tokens in invitation and reset links travel in the URL fragment, and an invitation is consumed only on a button click, so mail scanners cannot burn it.
- Known limits: single node and single backend replica (updates cause a short outage); sslip.io hostnames change if the Elastic IP changes; Gmail SMTP is for testing, use a real domain and a mail service for production.
