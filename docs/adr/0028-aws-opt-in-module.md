# 28. AWS integration is an opt-in module

- **Status:** Accepted. Amends ADR 0009 (the design is unchanged; what
  changes is that it is no longer assumed to be live).

## Context

M2 built keyless CI access to AWS: a GitHub OIDC provider, a read-only
`palisade-ci-plan` role assumable only from pull requests, a
`palisade-ci-apply` role assumable only from a push to `main`, S3 remote
state, and one CI-managed bucket (ADR 0009). It ran against a real account,
and that is where the M2 evidence comes from.

That account was later decommissioned. The close-out audit found what that
left behind:

- the `terraform` workflow was **red on `main`**. A history-rewrite
  force-push made GitHub treat every path as changed, so the `apply` job
  ran and failed `AssumeRoleWithWebIdentity`, because the roles no longer
  existed;
- the account ID was hard-coded in seven places: both workflow role ARNs,
  both S3 backend blocks and three variable defaults. The OIDC subject
  prefix was hard-coded too, so the module only ever worked for this one
  repository in that one account;
- `scripts/setup-billing-budget.sh` defaulted its alert address to a
  personal email.

Nothing at runtime uses AWS. The inference path, GitOps, policy and
observability are all local, and the S3 bucket is not read by any running
component. The module demonstrates a pipeline control, and keeping it
matters for that reason.

## Decision

**Keep the module, make it opt-in, and remove every account-specific
value from the repository.**

- **Partial S3 backends.** `backend.tf` in each root keeps `key`, `region`
  and `use_lockfile`. The bucket is supplied at `init` time, from
  `backend.hcl` by hand or `-backend-config` in CI. A committed
  `backend.hcl.example` shows the shape.
- **Required inputs.** `github_oidc_subject_prefix`, `state_bucket_name`
  and `app_bucket_name` have no defaults, and each root has a
  `terraform.tfvars.example`. The unused `github_repo` variable is gone.
  It claimed to scope the trust policy, but nothing referenced it.
- **CI gated on repository variables.** `validate` (fmt, `init
  -backend=false`, `validate`) runs on both roots for every change and
  needs no credentials. `plan` and `apply` run only when `AWS_ENABLED` is
  `true`, and build the role ARNs and backend from `AWS_ACCOUNT_ID`,
  `TF_STATE_BUCKET` and `TF_APP_BUCKET`. When those are unset, the two
  jobs show as skipped, not failed.
- **The billing guard requires `NOTIFY_EMAIL`** instead of defaulting to one.
- `infra/terraform/aws/README.md` documents what the module proves, its
  cost ($0), and the four-step enable procedure: billing guard, subject
  prefix, hand-applied bootstrap (with the first-apply local-state step),
  then four repository variables.

## Rejected

- **Delete the AWS code.** M2's acceptance test included "no AWS secrets
  stored in the repository", and the OIDC trust policy is the strongest
  part of that story. Removing the code would also remove the thing the
  M2 document explains.
- **Make the failing job `continue-on-error`.** That would leave a check
  that is permanently red, or quietly ignored. A skipped job says
  honestly that the path is off.
- **Create a new account now.** It costs nothing in money, but every future
  account would need the same edits again. Removing the hard-coding is the
  change that pays off regardless of which account, or whose fork, runs it
  next.

## Consequences

- `main` has no red workflow. The `terraform` workflow proves the
  configuration is valid without proving it deploys, and the README says
  so rather than implying a live account.
- A fork can turn the module on by setting four variables, with no edits
  to the code.
- The M2 evidence is historical: it shows the module working when it was
  last enabled. It no longer describes a running system.
