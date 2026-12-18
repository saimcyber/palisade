# AWS integration (opt-in module)

**Off by default.** Nothing in Palisade's runtime depends on AWS. The model
server, gateway, GitOps, policy and observability all run on the local
cluster, and model weights come from Hugging Face, checked against a signed
manifest. This module exists to demonstrate one thing a platform team is
routinely asked to get right:

> **CI reaches a cloud account with no stored secrets, and with the least
> privilege each job needs.**

| What it creates | Why |
| --- | --- |
| A GitHub Actions OIDC identity provider in IAM | GitHub mints a short-lived token per job. AWS trusts that token, not a stored key |
| `palisade-ci-plan`: assumable **only from a pull request**, read-only | An unreviewed PR can see a plan but can never change anything |
| `palisade-ci-apply`: assumable **only from a push to `main`** | Infrastructure changes only after merge |
| An S3 bucket for Terraform state, versioned and encrypted, plus a lock file | Remote state that survives the laptop |
| A versioned, encrypted, fully private S3 bucket (`app` root) | The one resource CI is trusted to manage |

The reasoning, the two-role split and the immutable-subject gotcha that cost a
debugging session are in [ADR 0009](../../../docs/adr/0009-terraform-state-bootstrap.md).
Why it is opt-in is in [ADR 0028](../../../docs/adr/0028-aws-opt-in-module.md).

## Status in this repository

The account it originally ran against was decommissioned. That account was
the source of the M2 evidence: the two roles assumed over OIDC, and plan
comments on PRs. The code is kept, now with no account baked in anywhere,
so the capability can be switched back on with the four repository
variables below. With `AWS_ENABLED` unset, the `terraform` workflow still
runs `validate` on both roots on every change, while `plan` and `apply`
show as **skipped**, not failed.

## Cost

$0. IAM and OIDC are free, the S3 usage is a few KB of state, and **no
compute of any kind** is defined: no EC2, EKS, NAT gateway or load
balancer. A budget alarm is still set up first, before any Terraform.

## Enabling it

Prerequisites: an AWS account, an admin profile for the one-time bootstrap,
`aws` and `terraform` installed (`make tools`), and `gh` authenticated.

1. **Billing guard first**, before any Terraform:
   ```bash
   NOTIFY_EMAIL=you@example.com AWS_PROFILE=<admin> bash scripts/setup-billing-budget.sh
   ```
2. **Find this repository's OIDC subject prefix.** Repositories created
   recently use GitHub's immutable `owner@id/repo@id` format, and a trust
   policy written for the old `owner/repo` format fails with a bare
   `AccessDenied`:
   ```bash
   gh api repos/<owner>/<repo>/actions/oidc/customization/sub
   # use sub_claim_prefix without the leading "repo:"
   ```
3. **Bootstrap by hand**, once. This root creates IAM, so CI never applies
   it. On a brand-new account the state bucket doesn't exist yet, so the
   first apply uses local state:
   ```bash
   cd infra/terraform/aws/bootstrap
   cp terraform.tfvars.example terraform.tfvars   # fill in your values
   cp backend.hcl.example backend.hcl             # same state bucket name
   mv backend.tf backend.tf.off
   terraform init && terraform apply              # local state
   mv backend.tf.off backend.tf
   terraform init -migrate-state -backend-config=backend.hcl
   ```
4. **Point CI at it.** Set four repository variables:
   ```bash
   gh variable set AWS_ACCOUNT_ID  --body <account id>
   gh variable set TF_STATE_BUCKET --body palisade-tfstate-<account id>
   gh variable set TF_APP_BUCKET   --body palisade-model-artifacts-<account id>
   gh variable set AWS_ENABLED     --body true
   ```
   From then on, a PR touching `infra/terraform/aws/app/` gets a plan
   comment, and the merge applies it.

## Turning it off again

```bash
gh variable set AWS_ENABLED --body false     # CI stops assuming any role
cd infra/terraform/aws/app
terraform init -backend-config="bucket=palisade-tfstate-<account id>"
terraform destroy                            # the app bucket
cd ../bootstrap && terraform destroy         # roles, OIDC provider, state bucket
```

## What it does not do

- It provisions no compute and serves no traffic. It is a delivery-pipeline
  control, not part of the inference path.
- `apply` runs unattended on merge, with no manual approval gate. A GitHub
  Environment with required reviewers would add one, but on a one-person
  project the only possible reviewer is the author, so the gate would be
  ceremony rather than a control. The control is the narrow scope of the
  `ci-apply` role, which covers one bucket and nothing else. A team should
  add the Environment.
