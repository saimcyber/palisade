# Future work

The project plan's scope-creep rule: anything worth doing that isn't part
of a milestone's acceptance test goes here instead of into the
milestone. Each item says why it matters and why it isn't done. These
are deliberate stopping points, not things left undone.

## Security

| Item | Why it matters | Why not now |
| --- | --- | --- |
| **Runtime detection (Falco)** | Admission stops bad pods from starting. Nothing watches what a running pod actually does: a shell spawned in the gateway, an unexpected outbound connection, a write to a sensitive path. | Falco's kernel driver / eBPF probe under the WSL2 kernel is its own investigation. The plan scoped runtime security out from the start. |
| **Ship the audit log somewhere durable** | The audit lines are container stdout, which rotates. That is the open repudiation gap in `THREAT-MODEL.md`. | Needs a log store (Loki is the natural fit next to Grafana) and memory the 10 GB VM doesn't have spare. |
| **Enforce the demo key at the edge** | Any valid key works through the public tunnel, so "only the demo key is handed out" is a procedure, not a control (ADR 0026). | An account-less Cloudflare Quick Tunnel can't carry an edge rule. It would need a named tunnel plus an Access policy or a Worker. |
| **Require a passing scan at admission** | CI scans before signing (ADR 0031), but the cluster trusts the signature, not the scan. Attesting Trivy's result as an in-toto predicate and verifying it in Kyverno would make the cluster itself require a recent clean scan. | A second attestation type and policy, and a scan freshness window to decide on. |
| **Migrate Kyverno policies to CEL `ValidatingPolicy`** | `kyverno.io/v1 ClusterPolicy` is deprecated upstream (the Kyverno CLI warns on every run). | A rewrite of working, live-tested policies. Better done as its own change, with `tests/policy/` as the safety net. |
| **Verify checksum-file signatures** | The downloaded binaries are checked against their published SHA-256, but the checksum files themselves aren't signature-verified (ADR 0031, limitations). | Each publisher signs differently (cosign bundles, GPG). Worth doing per tool. |

## Operations

| Item | Why it matters | Why not now |
| --- | --- | --- |
| **Alertmanager with a real receiver** | The alert rules fire into Prometheus and are tested with `promtool`, but nothing notifies anyone (ADR 0023). | A receiver needs a destination (Slack, email, PagerDuty) that a public portfolio repo shouldn't hard-code. The rules are the part being demonstrated. |
| **More than one gateway replica** | One replica is a single point of failure for the API. | It also needs Redis to stop being a single point of failure, and the 4 GB GPU is the real ceiling either way (ADR 0005). |
| **Native Linux GPU path end to end** | `cluster-up.sh` already branches to the NVIDIA device plugin on native Linux, but it has only ever run on WSL2. | No native Linux GPU machine to test on. |

## Cloud

| Item | Why it matters | Why not now |
| --- | --- | --- |
| **The AWS module, switched on** | `infra/terraform/aws/` proves keyless CI-to-cloud access: GitHub OIDC, a plan-only role for pull requests and an apply role for `main`. It ran during M2, and the evidence is in that milestone's document. | The original account was decommissioned. The module is off by default, and anyone can enable it against their own account with four repository variables (`infra/terraform/aws/README.md`, ADR 0028). |
