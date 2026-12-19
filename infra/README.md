# Infrastructure (Terraform on AWS)

One EC2 node (Graviton, Ubuntu 24.04) running k3s, in a small VPC.

- No SSH and no open Kubernetes API. Administration goes through SSM Session Manager.
- Secrets live in SSM Parameter Store, not in git or Terraform state.
- Terraform runs from GitHub Actions with OIDC (no AWS keys stored anywhere).
- A separate encrypted data disk holds the SQLite database; it is snapshotted daily (7 kept).
- A budget sends an email alert when the monthly cost approaches the limit.

```
infra/
  scripts/     one-off helpers run from AWS CloudShell
  bootstrap/   run once by a human: OIDC trust, GitHub roles, permissions boundary
  main/        the actual infrastructure, applied by GitHub Actions
```

## One-time setup (about 20 minutes)

Use the AWS Console with MFA, region **us-west-1**, and open **CloudShell**.

1. Create the state bucket:

   ```bash
   git clone https://github.com/n00shy/secret-portal && cd secret-portal/infra
   BUCKET=$(./scripts/create-state-bucket.sh | tail -1); echo $BUCKET
   ```

2. Install Terraform in CloudShell:

   ```bash
   sudo yum install -y yum-utils
   sudo yum-config-manager --add-repo https://rpm.releases.hashicorp.com/AmazonLinux/hashicorp.repo
   sudo yum -y install terraform
   ```

3. Create the GitHub trust and roles:

   ```bash
   cd bootstrap
   terraform init -backend-config="bucket=$BUCKET" -backend-config="region=us-west-1"
   terraform fmt -recursive ..          # commit the formatted files and .terraform.lock.hcl later
   terraform apply -var="state_bucket=$BUCKET"
   terraform output
   ```

   If the account already has a GitHub OIDC provider, add `-var="create_oidc_provider=false"`.

4. Create the application's keys (never printed, never in git):

   ```bash
   cd .. && ./scripts/put-secrets.sh
   ```

5. In GitHub: **Settings > Secrets and variables > Actions > Variables**, add:

   | Variable | Value |
   |---|---|
   | `AWS_REGION` | `us-west-1` |
   | `TF_STATE_BUCKET` | the bucket name from step 1 |
   | `AWS_PLAN_ROLE_ARN` | `plan_role_arn` output |
   | `AWS_APPLY_ROLE_ARN` | `apply_role_arn` output |
   | `PERMISSIONS_BOUNDARY_ARN` | `permissions_boundary_arn` output |
   | `DLM_ROLE_ARN` | `dlm_role_arn` output |
   | `ALERT_EMAIL` | your email for budget alerts |

   These are identifiers, not credentials.

6. **Settings > Environments > New environment** named `production`: add yourself as **required reviewer** and restrict deployment branches to `main`.
7. Lock the Terraform lock files into git: from `infra/bootstrap` and `infra/main` run `terraform init -backend=false` in CloudShell, then commit `.terraform.lock.hcl` from both.

## Deploying

**Actions > Infra > Run workflow** on `main`. It plans, waits for your approval on the `production` environment, then applies exactly that plan. Pull requests that touch `infra/` get a plan only.

## Using the node

```bash
aws ssm start-session --region us-west-1 --target <instance_id>     # shell, no SSH
```

`terraform output` prints both this command and the tunnel command for the Kubernetes API. The site name is the `hostname` output (`<ip>.sslip.io`).

## Costs (approximate, check current prices)

`t4g.medium` + public IPv4 + 30 GB of EBS + snapshots is roughly 25-35 USD a month in us-west-1. The budget alert defaults to 35 USD.

## Things to know

- `prevent_destroy` protects the data volume. To remove everything on purpose, remove that line first.
- Changing the bootstrap script or the AMI does not replace a running node (`ignore_changes`). To rebuild it: `terraform apply -replace=aws_instance.node` (the data disk is kept).
- One node means no high availability: if it fails, restore from the latest snapshot.
- The apply role is limited to this project's resources, but `ec2:*` in one region is broad by nature. The budget and the approval gate are the safety net.
