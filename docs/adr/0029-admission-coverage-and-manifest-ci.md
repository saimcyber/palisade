# 29. Admission covers every container, and manifests are validated before Argo CD sees them

- **Status:** Accepted. Extends ADR 0013 (Kyverno policy design).

## Context

The close-out audit found three gaps between what the admission layer was
described as doing and what it did.

**1. Init containers walked past the policies.** Every Kyverno rule
pattern-matched `spec.containers` only. A pod with a compliant main
container and an init container on `busybox:latest`, running with full
capabilities, a writable root filesystem and no memory limit, was
admitted. The offline test suite written to prove it (`tests/policy/`)
failed 5 of 17 cases against the unchanged policies.

**2. The "baseline" policy was narrower than the name suggests.** It
checked four things: non-root, drop all capabilities, read-only root
filesystem, and memory limits. It never checked the controls the
Kubernetes Pod Security Standards treat as the baseline: privileged
containers, host namespaces and ports, `hostPath` volumes,
`allowPrivilegeEscalation`, seccomp. Its failure message also said "CPU
and memory limits", but the pattern only checked memory.

**3. Nothing validated `deploy/` before it reached the cluster.** Argo CD
syncs `main` automatically, so a schema error, a chart typo or a chart
change that broke one of the project's own policies was first found by
the live cluster. CI tested the gateway's code and scanned its images,
but nothing checked the manifests that deploy them.

## Decision

**Kyverno rules carry an `=(initContainers)` anchor.** It is a conditional
anchor: if the pod has init containers, each one must match the same
pattern as the main containers. This applies to all three tag rules
(cluster-wide) and all four baseline rules (palisade namespace). The live
cluster was inventoried first. All three init container images running
today (Argo CD's and Kyverno's own) carry explicit version tags, so the
cluster-wide rule refuses nothing that already runs.

**The palisade and monitoring namespaces enforce Pod Security Admission
`restricted`, pinned to `v1.36`.** This is the API server's built-in
implementation of the upstream standard, and it covers what the Kyverno
baseline does not, including ephemeral (debug) containers. A server-side
dry-run (`kubectl label --dry-run=server`) against both live namespaces
returned no warnings. Every pod already complied, including vLLM, the
model-verify Job and the GPU exporter's CDI pod. Pinning the version
means a cluster upgrade cannot tighten the standard without a commit.

**A `manifests` workflow gates `deploy/**`.** It runs on every pull
request and every push to `main` that touches the manifests:

| Step | What it catches |
| --- | --- |
| `helm lint --strict` | Chart errors |
| `kubeconform -strict` on the rendered chart, policies, Argo CD apps and observability stack, with CRD schemas pinned to a commit of datreeio/CRDs-catalog | Unknown fields, wrong types, wrong API versions, for Kyverno and Argo CD objects too |
| `kyverno test tests/policy` | A policy that stops refusing a known-bad pod: `:latest`, untagged, capabilities kept, writable root, no limit, root user, each in an init container where applicable |
| `kyverno apply` on the chart and observability stack | A manifest change that the cluster's own admission would refuse |

Every tool is downloaded at a pinned version and checked against its
published SHA-256. The Kyverno CLI is the same version the cluster runs,
so the CLI and admission evaluate patterns the same way.

## Rejected

- **Replace the Kyverno baseline with PSA alone.** PSA `restricted` does
  not require a read-only root filesystem or resource limits. Those two
  rules stay in Kyverno. The overlap on non-root and capabilities is
  deliberate: two independent layers.
- **Migrate the policies to Kyverno's CEL `ValidatingPolicy`.** The
  Kyverno CLI warns that `kyverno.io/v1 ClusterPolicy` is deprecated.
  Migrating would be a rewrite of working, live-tested policies, and the
  one being proven here is the signature check. It is recorded in
  `docs/FUTURE.md` instead.
- **Test the signature policy in CI too.** Keyless verification needs
  Rekor and the registry at test time. It is proven live instead: `make
  demo` section 6 deploys an unsigned image and checks that it is refused.

## Consequences

- A pod with any non-compliant container is refused at admission, and a
  manifest change that would be refused fails CI before Argo CD sees it.
- PSA `restricted` refuses `kubectl debug` ephemeral containers in these
  namespaces unless they are themselves restricted-compliant. Debugging
  goes through logs and metrics, which is the intent.
- Kyverno's autogen copies each Pod rule onto Deployments, Jobs,
  CronJobs and the other pod controllers (listed live in each
  ClusterPolicy's `status.autogen`). A non-compliant workload is
  therefore refused when its controller object is created, before any
  pod exists. PSA, by contrast, only warns at that stage and refuses the
  pods themselves.
