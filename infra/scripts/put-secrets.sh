#!/usr/bin/env bash
# Creates the application's encryption keys in SSM Parameter Store (SecureString).
# Existing parameters are never overwritten. Run from AWS CloudShell.
set -euo pipefail

REGION="us-west-1"
export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION"
PREFIX="/secret-portal"

for name in totp-encryption-key secret-encryption-key; do
  if aws ssm get-parameter --region "$REGION" --name "$PREFIX/$name" >/dev/null 2>&1; then
    echo "$PREFIX/$name already exists, leaving it alone."
    continue
  fi
  # A Fernet key is 32 random bytes, URL-safe base64 encoded.
  value="$(openssl rand -base64 32 | tr '+/' '-_')"
  aws ssm put-parameter --region "$REGION" --name "$PREFIX/$name" \
    --type SecureString --value "$value" >/dev/null
  echo "Created $PREFIX/$name"
done
echo "SMTP password (optional): aws ssm put-parameter --region $REGION --name $PREFIX/smtp-password --type SecureString --value '<app password>'"
