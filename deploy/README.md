# Deploying Secret Portal on the k3s node

Plain Kubernetes manifests (`deploy/k8s`), applied by `deploy/deploy.sh` on the node. `python deploy/validate.py` checks them offline (schema, Pod Security "restricted", and that services, ingress and network policies connect); CI runs it on every push.

What runs, in the `secret-portal` namespace:

| Pod | Notes |
|---|---|
| `backend` | One replica. Migrations run in an init container. SQLite on a 2 Gi volume (on the snapshotted data disk). |
| `frontend` | Static files behind unprivileged nginx. |
| `redis` | No persistence. Only the backend may connect. |

Traefik (built into k3s) terminates HTTPS with a Let's Encrypt certificate from cert-manager. `/api` goes to the backend, everything else to the frontend. A default-deny NetworkPolicy allows only Traefik to reach the web pods.

## Before the first deploy

1. The infrastructure is applied (see `infra/README.md`) and CI has pushed images to GHCR from `main`.
2. GHCR packages `secret-portal-backend` and `secret-portal-frontend` are **public** (GitHub profile > Packages > Package settings > Change visibility). They contain no secrets.
3. `put-secrets.sh` was run. For invitation emails also store a Gmail App Password:
   `aws ssm put-parameter --region us-west-1 --name /secret-portal/smtp-password --type SecureString --value '<app password>'`
4. The node finished its first boot: `tail /var/log/secret-portal-bootstrap.log` shows `bootstrap finished`.

## Deploy

```bash
aws ssm start-session --region us-west-1 --target <instance_id>   # from terraform output
sudo -i
git clone --depth 1 https://github.com/n00shy/secret-portal && cd secret-portal/deploy
APP_HOST=<hostname output, like 54-1-2-3.sslip.io> \
LETSENCRYPT_EMAIL=you@example.com \
IMAGE_TAG=<commit sha of the images> \
SMTP_USER=you@gmail.com \
./deploy.sh
```

Run it again with a new `IMAGE_TAG` to update. To test without hitting Let's Encrypt limits add
`ACME_SERVER=https://acme-staging-v02.api.letsencrypt.org/directory` (browsers will warn about that certificate).

## Create the first admin

```bash
kubectl -n secret-portal exec -it deploy/backend -- python -m app.cli create-admin --email you@example.com
```

It asks for a password and prints the authenticator setup once.

## Check it works

- `kubectl -n secret-portal get pods,certificate` : pods `Running`, certificate `READY True`.
- Real client IPs: open the site from your own machine, then
  `kubectl -n secret-portal logs deploy/backend --tail=5`. The address in the request lines must be **yours**, not `10.42.x.x`. If it is an internal address the login rate limiter treats everyone as one client; tell me and we fix the Traefik setting.
- `https://<host>/docs` must return 404 (API docs are off in production).

## Known limits

- Single node, single backend replica: an update or a crash means a short outage.
- Email (invitations, password reset) needs `SMTP_USER` and the `smtp-password` parameter. Without them the API answers 502 when you invite someone.
- sslip.io hostnames change if the Elastic IP changes. A real domain removes that, and is needed for proper email sending later.
