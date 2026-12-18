# Partial backend configuration: everything except the bucket, which is
# account-specific and so is supplied at init time -
#   terraform init -backend-config=backend.hcl          (by hand)
#   terraform init -backend-config="bucket=$TF_STATE_BUCKET" (CI)
# Nothing in this repository names an AWS account any more (ADR 0028).
#
# First apply on a brand-new account: the state bucket this points at
# doesn't exist yet - this same root creates it. Rename this file to
# backend.tf.off, `terraform init && terraform apply` with local state,
# rename it back, then `terraform init -migrate-state
# -backend-config=backend.hcl`. See ../README.md and docs/adr/0009.
terraform {
  backend "s3" {
    key          = "bootstrap/terraform.tfstate"
    region       = "us-east-1"
    use_lockfile = true
  }
}
