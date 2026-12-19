#!/usr/bin/env bash
# Deploys Secret Portal onto the k3s node.
# Run ON THE NODE (SSM session) as root, from a checkout of this repository. See deploy/README.md.
set -euo pipefail

: "${APP_HOST:?public host name, for example 54-1-2-3.sslip.io}"
: "${LETSENCRYPT_EMAIL:?email for Lets Encrypt expiry notices}"
: "${IMAGE_TAG:?tag of the images to run (the commit SHA that CI pushed)}"

export GHCR_OWNER="${GHCR_OWNER:-n00shy}"
export SMTP_USER="${SMTP_USER:-}"
export SMTP_HOST="${SMTP_HOST:-}"
[ -n "$SMTP_USER" ] && [ -z "$SMTP_HOST" ] && SMTP_HOST="smtp.gmail.com"
# Use https://acme-staging-v02.api.letsencrypt.org/directory while testing, to avoid rate limits.
export ACME_SERVER="${ACME_SERVER:-https://acme-v02.api.letsencrypt.org/directory}"

AWS_REGION="${AWS_REGION:-us-west-1}"
SSM_PREFIX="${SSM_PREFIX:-/secret-portal}"
CERT_MANAGER_VERSION="v1.22.0"
NAMESPACE="secret-portal"

export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
export PATH="$PATH:/snap/bin"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for tool in kubectl envsubst aws; do
  command -v "$tool" >/dev/null || { echo "Missing: $tool (is the first-boot script finished?)" >&2; exit 1; }
done

echo "==> Traefik: keep the real visitor IP"
kubectl apply -f "$here/cluster/traefik-config.yaml"

echo "==> cert-manager $CERT_MANAGER_VERSION"
if ! kubectl get crd certificates.cert-manager.io >/dev/null 2>&1; then
  kubectl apply -f "https://github.com/cert-manager/cert-manager/releases/download/${CERT_MANAGER_VERSION}/cert-manager.yaml"
fi
for d in cert-manager cert-manager-cainjector cert-manager-webhook; do
  kubectl -n cert-manager rollout status "deploy/$d" --timeout=300s
done

echo "==> Namespace"
kubectl apply -f "$here/k8s/00-namespace.yaml"

echo "==> Secrets from Parameter Store (values are never printed)"
tmp="$(mktemp -d -p /dev/shm)"
trap 'rm -rf "$tmp"' EXIT
chmod 700 "$tmp"
param() { aws ssm get-parameter --region "$AWS_REGION" --name "$SSM_PREFIX/$1" --with-decryption --query Parameter.Value --output text; }
printf '%s' "$(param totp-encryption-key)" > "$tmp/TOTP_ENCRYPTION_KEY"
printf '%s' "$(param secret-encryption-key)" > "$tmp/SECRET_ENCRYPTION_KEY"
if aws ssm get-parameter --region "$AWS_REGION" --name "$SSM_PREFIX/smtp-password" >/dev/null 2>&1; then
  printf '%s' "$(param smtp-password)" > "$tmp/SMTP_PASSWORD"
fi
kubectl -n "$NAMESPACE" create secret generic secret-portal-env --from-file="$tmp" --dry-run=client -o yaml | kubectl apply -f -

echo "==> Application"
# shellcheck disable=SC2016  # envsubst needs the literal names
vars='${APP_HOST} ${SMTP_HOST} ${SMTP_USER} ${GHCR_OWNER} ${IMAGE_TAG} ${ACME_SERVER} ${LETSENCRYPT_EMAIL}'
for f in "$here"/k8s/[1-6]*.yaml; do
  envsubst "$vars" < "$f"
  echo "---"
done | kubectl apply -f -

for d in redis backend frontend; do
  kubectl -n "$NAMESPACE" rollout status "deploy/$d" --timeout=300s
done

echo
kubectl -n "$NAMESPACE" get certificate 2>/dev/null || true
echo "Site: https://$APP_HOST  (the certificate can take a minute or two)"
