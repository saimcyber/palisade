# Partial backend configuration: everything except the bucket, which is
# account-specific and so is supplied at init time -
#   terraform init -backend-config=backend.hcl          (by hand)
#   terraform init -backend-config="bucket=$TF_STATE_BUCKET" (CI)
# Nothing in this repository names an AWS account any more (ADR 0028).
terraform {
  backend "s3" {
    key          = "app/terraform.tfstate"
    region       = "us-east-1"
    use_lockfile = true
  }
}
