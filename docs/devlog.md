# Devlog

A running log of what I worked on, what broke, and what I learned building
Palisade. Newest entries at the top. The polished per-milestone write-ups live in
[`../documentation/`](../documentation/); this is the rougher day-to-day version.

---

## Close-out audit: checking every claim again before calling it finished

Before declaring the project complete I re-read every layer against what
the docs say it does, rebuilt the cluster from scratch, and replayed the
suspicious cases live before changing anything. It was worth it. Short
version (the full record is the close-out addendum in
`documentation/M5-Resilience-Proof.docx`):

- **The budget could be bypassed.** A streaming request with
  `max_tokens: -1000000` reserved a *negative* amount, vLLM refused it,
  and the streaming path kept the reservation, so one request moved a
  tenant's spend counter to `-999995`. `n: 3` got three completions for
  the price of one. Malformed bodies were unaudited 500s. PII in OpenAI
  multi-part content wasn't redacted. The cache key ignored `stop`,
  `seed`, `tools` and friends. All fixed test-first: 35 new tests failed
  on the old code (ADR 0032).
- **Admission had a side door.** Every Kyverno rule matched
  `spec.containers` only, so an init container on `busybox:latest` with
  full capabilities sailed through. Now init containers are covered, PSA
  `restricted` is enforced on both namespaces, and a new `manifests`
  workflow lints, schema-checks and policy-tests `deploy/` before Argo
  CD ever sees it (ADR 0029).
- **The signature didn't quite cover the scan.** CI scanned one build and
  signed a second. Now the pushed digest is re-scanned before signing,
  every downloaded binary is checksum-verified, and third-party images
  are pinned by digest (ADR 0031). Pinning vLLM's digest exposed that the
  `ctr` pre-pull by tag isn't visible to the CRI under the digest
  reference, so the pre-pull now uses the digest too.
- **Any commit could deploy anywhere.** Everything ran in Argo CD's
  `default` project. Now there are three projects, with `default`
  emptied (ADR 0030).
- **Grafana had been quietly broken.** Its background installer tried to
  auto-update the bundled Prometheus plugin at every start, failed on the
  read-only filesystem, and left the plugin unregistered: every
  dashboard blank. I only found it by trying to take the README
  screenshots. It was also downloading code at runtime that nothing had
  scanned. Now disabled.
- **The baseline itself broke twice.** vLLM OOM'd at startup with VRAM
  free, because Windows had run out of *commit*: GPU memory from WSL2 is
  charged to `vmmemWSL`, and the VM was full of page cache from the vLLM
  image pull. Then Argo CD used up its retries during the crash loop and never
  created the gateway. `make gitops` now releases the page cache, and the
  apps retry with capped backoff. Both are in the RUNBOOK.
- **Shipping the fixes broke things too.** Once the AppProjects went live,
  the root app stopped syncing. It had no `destination.namespace`, and
  Argo CD checks the field as written, so `''` matched nothing. The
  workloads kept running, but nothing could deploy until I set it.
  kubeconform had passed it, since each object was valid on its own. A
  new CI check now compares every Application against its project. Then
  every image build failed on newly published CVEs. Along the way, a
  "clean" scan of the cosign binary turned out to have examined nothing,
  because Trivy skips files without the executable bit. I'd already put
  the claim in a commit message, so the next commit corrects it.
- **The final rebuild found more.** Streaming the vLLM image ate the host's
  memory before the one-off cache release even ran, so two rebuilds were
  killed part-way. The release now runs throughout the pull. Then the
  README screenshots caught Grafana a second time: opening the four
  dashboards in a row got it OOMKilled at 256Mi, and the panels just said
  "No data". `make demo` had passed minutes before, because it asks
  Prometheus directly. The Kyverno panel was worse: it read 0 right after
  a real refusal, because `increase()` can't see a counter that is born
  at 1. Lesson: test the thing people actually look at.
- **Then I read every document as if I'd never seen the project.** The
  runbook pointed at Redis checks nobody had written, the SLO said "see
  below" with nothing below, the threat model claimed admission checks
  `sops-cmp`'s signature when it doesn't, and the fork instructions
  couldn't have worked. Now there's `scripts/fork-setup.sh`, tested in a
  throwaway clone, and a real time-to-first-token number.
- AWS became an opt-in module (ADR 0028), since the account is gone.
  `main` is protected against force-pushes, and Dependabot is on.

## M5 done: break it on purpose, then prove it

Chaos day: six written hypotheses, each run against the live cluster. Two
real bugs came out of it, a streaming error recorded as success and a
Redis outage answered with an unaudited 500, both written up in
`docs/POSTMORTEM-001.md`, fixed, and re-verified live. VRAM exhaustion
degraded *softly* instead of crashing, and working out why (the Windows
driver backs overflow with host RAM) took a second, more careful pass at
the numbers.

Also: load shedding with a bounded in-flight ceiling that refunds every
shed reservation (ADR 0024), a k6 saturation test (ADR 0025), gateway
readiness that no longer hides a vLLM outage from Prometheus (ADR 0027),
an opt-in public demo over a Cloudflare Quick Tunnel (ADR 0026), and the
five engineering docs. `make demo` runs every control against the real
cluster, and its first run found three more bugs, including a Kyverno
`:latest` bypass through digest pinning.

## M4 done: tenants, budgets and seeing what happens

Per-tenant API keys (stored only as SHA-256 hashes), token budgets and a
sliding-window rate limit, both as atomic Lua scripts in Redis so that two
concurrent requests can't both spend the last tokens. A tenant-scoped
response cache, and a prompt guard with PII redaction (ADR 0021, 0022).
Prometheus, Grafana and kube-state-metrics, plus a small project-built
GPU exporter because the NVIDIA one needs NVML, which WSL2 doesn't have
(ADR 0023). The acceptance test was literal: two tenants under k6,
tenant-b exhausting a deliberately tiny budget while tenant-a stayed at
100% success.

## M3 done: the cluster enforces the rules itself

Argo CD now deploys everything from git (app-of-apps: policies, then secrets,
then workloads), and Kyverno refuses any of my images that my own CI didn't sign.
The recorded refusal is in `docs/evidence/m3/`.

What broke, roughly in order:

- Kyverno rejected images `cosign verify` was happy with. Four wrong fixes
  before I decoded the stored certificate and found an empty intermediate chain.
  The real fix was `type: SigstoreBundle` in the policy (ADR 0018).
- Pods were admitted and then never started: `runAsNonRoot` can't be checked
  against a user *name*. Numeric `runAsUser` in the chart (ADR 0019).
- vLLM had no security context at all. Hardened rather than exempted:
  non-root, read-only, offline, zero egress.
- A sync-wave deadlock (gateway readiness waits on vLLM, vLLM's wave waited on
  the gateway), a hook Job that could hang forever, and two fields the API
  server silently dropped. Argo CD said "Synced" through some of these, so
  `kubectl diff` became my main check.
- `make gitops` makes the bootstrap reproducible. A clean rebuild passes, with
  every policy created before the first workload pod (ADR 0020).

## M2 done: the pipeline signs what it ships

GitHub Actions builds, scans (Trivy gate), pushes and keylessly signs the
gateway with an SBOM attestation. AWS access is OIDC-only, with separate plan
and apply roles. The big gotcha: GitHub's OIDC subject claim uses the new
immutable `owner@id/repo@id` format for newer repos, and the old format fails
with a bare `AccessDenied`. Details in `documentation/M2-Supply-Chain-CICD.docx`.

## M1 done: an OpenAI-compatible gateway in front of vLLM

Got vLLM serving Qwen3-0.6B *inside* the k3d cluster (not just in host Docker),
put a small FastAPI gateway in front of it, and made `make gpu-check` +
the M1 acceptance test pass.

Three bugs cost me most of the time, and all three were worth learning:

- **`--gpu-memory-utilization` on a 4 GB card.** `0.7` worked in host Docker but
  OOM'd at KV-cache allocation once the same image ran through a k3d node — at
  0.7, 0.6, and even with the context length halved. Each attempt died needing
  only 30–50 MiB more, which is the tell that the percentage is being computed
  from a wrong total somewhere in the nested-container CDI path. Fix: state the
  KV cache size directly with `--kv-cache-memory-bytes=512M`.
- **Naming a Service `vllm`.** Kubernetes injects `<SERVICE>_PORT` env vars for
  every Service a pod can see, so it overwrote `VLLM_PORT` (which vLLM uses for
  its own internal IPC) with a URI and crashed. Fix: `enableServiceLinks: false`.
- **`VLLM_WSL2_ENABLE_PIN_MEMORY=1`** — vLLM disables pinned memory on any WSL2
  kernel by default, but its engine now hard-requires it. Without the var,
  startup fails with `RuntimeError: UVA is not available`.

Notes are in `docs/CONVENTIONS.md`; the full write-up is
`documentation/M1-Inference-Service.docx`.

## reframed the plan around milestones

Rewrote the project plan so it's organised purely by milestone goal +
acceptance test, instead of by any kind of schedule. This is a side project
around a degree; I'd rather gate each milestone on "the test passes" than
pretend I know how long anything takes. Also fixed every shellcheck finding and
turned on the pre-commit hooks (gitleaks, detect-private-key, yaml/json checks).

## M0: a GPU-capable k3d cluster on WSL2

First real milestone. The hard part was GPU access: the NVIDIA device plugin
can't work under WSL2 because it goes through NVML, which isn't supported
against `/dev/dxg`. Ended up injecting the GPU with **CDI** instead — a pod
needs `runtimeClassName: nvidia` *and* the `cdi.k8s.io/gpu` annotation, and
`nvidia-ctk` leaves `libdxcore.so` out of the generated spec so a script has to
append it. Full story in `docs/adr/0002-gpu-in-k3d.md`.

Set up the repo skeleton, a `make doctor` that runs ~28 environment checks, and
a pinned toolchain installer. Learned the hard way to verify a version actually
exists before pinning it — I pinned a Trivy release that had never shipped and
got a 404 mid-install.
