# Palisade

**A secure, self-hosted LLM inference platform.**
GitOps-delivered LLM serving with a verified supply chain, per-tenant token
budgets, and policy enforcement at admission.

https://github.com/user-attachments/assets/77ae7517-ca81-406b-b6da-1953ded806ed

> **Status: complete.** All six milestones (M0–M5) pass their acceptance tests
> from a clean rebuild. `make up && make gitops` reproduces the platform, and
> `make demo` checks every control against the live cluster.
>
> New here? The [project overview (PDF)](documentation/Palisade-Overview.pdf)
> covers the whole project in one sitting.

```mermaid
flowchart LR
    caller["API caller"] -->|"HTTPS (opt-in tunnel)"| cf["Cloudflare<br/>Quick Tunnel"]
    cf --> ingress["Ingress<br/>/v1/* and /healthz only"]
    ingress --> gw["Gateway<br/>auth · guard · budgets · cache · load shedding"]
    gw --> redis[("Redis<br/>limits · budgets · cache")]
    gw --> vllm["vLLM on the RTX 3050<br/>no egress"]
    verify["model-verify<br/>signed weight manifest"] -.-> vllm
    git["git push to main"] --> ci["CI: test · scan · SBOM · sign"] --> ghcr["GHCR"]
    git --> argo["Argo CD"] --> kyverno{"Kyverno<br/>signature · :latest · pod security"}
    ghcr -.-> kyverno -->|admits| gw
    prom["Prometheus + Grafana<br/>8 alert rules"] -.->|scrape| gw
```

Full diagrams, sync-wave ordering and trust boundaries: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

### This is what happens when you try to deploy an unsigned image

```
$ kubectl apply -f unsigned-pod.yaml
Error from server: error when creating "/tmp/unsigned-pod.yaml": admission webhook "mutate.kyverno.svc-fail" denied the request:

resource Pod/palisade/gateway-unsigned was blocked due to the following policies

verify-palisade-image-signatures:
  verify-gateway-signature: 'failed to verify image ghcr.io/saimcyber/palisade-gateway@sha256:c07cca10...: .attestors[0].entries[0].keyless: sigstore bundle verification failed: no matching signatures found'
```

Not a demo flag, not a staged failure — this is the cluster's real
admission webhook, on the actual pod spec the gateway Deployment uses,
differing from a working one only in the image digest
([full transcript](docs/evidence/m3/03-unsigned-image-refused.txt)). The
same policy refuses a **validly signed** image too, if it was signed by
the wrong GitHub Actions workflow
([recorded run](docs/evidence/m5/05-chaos-wrong-identity-signature.txt)) —
a real signature isn't enough; it has to be *this repo's* signature.

---

## Status

| Milestone | State |
| --- | --- |
| M0 Foundations | Complete — verified from a clean rebuild |
| M1 Inference service | Complete — gateway streams real tokens from the GPU, in-cluster |
| M2 Supply chain & CI/CD | Complete — signed, SBOM-attested image on ghcr.io; OIDC-only AWS access (now an opt-in module, off by default: [ADR 0028](docs/adr/0028-aws-opt-in-module.md)) |
| M3 Kubernetes, GitOps & policy | Complete — push deploys itself; unsigned image refused; verified from a clean rebuild |
| M4 Platform & observability | Complete — per-tenant budgets/rate limits enforced live; Prometheus+Grafana+alerts running, verified from a clean rebuild |
| M5 Resilience & proof | Complete — k6 saturation test in CI, load shedding, chaos day (real bugs found, fixed and verified live), a repeatable `make demo`, the public tunnel ([evidence](docs/evidence/m5/10-public-tunnel.txt)), all five engineering docs and a postmortem; verified from a clean rebuild ([run](docs/evidence/m5/08-clean-rebuild.txt)) and a fresh GitHub clone ([run](docs/evidence/m5/09-fresh-clone.txt)) |

**Close-out audit.** Before calling the project finished, every layer was
re-checked against what these docs claim, with the suspicious cases
replayed live before anything was changed. It found and fixed a token
budget bypass (a negative `max_tokens` on a streaming request credited the
tenant: one request moved the counter to `-999995`), an init-container
bypass of every Kyverno rule, CI signing a build it hadn't scanned, Argo
CD apps that could deploy anywhere, and a Grafana plugin auto-update that
had silently blanked every dashboard. The design decisions are in ADRs
([0028](docs/adr/0028-aws-opt-in-module.md)–[0032](docs/adr/0032-request-validation-and-stream-settlement.md))
and every finding is in the M5 document's close-out addendum. The
`12-close-out-*` files in [`docs/evidence/m5/`](docs/evidence/m5/) hold the
proof, including a clean rebuild and a full `make demo` run afterwards.

**API notes.** The gateway speaks the OpenAI chat-completions API with a
few deliberate restrictions: `max_tokens` must be a positive integer (and
is capped server-side), `n` is always 1 and `best_of` is ignored, so one
request is always one budgeted completion. Malformed requests get an
audited `400 invalid_request` ([ADR 0032](docs/adr/0032-request-validation-and-stream-settlement.md)).

## See it run

The video at the top of this page is a narrated walkthrough (synthetic voice,
captions on screen; [the file](docs/demo/palisade-demo.mp4)): the model
server is deleted mid-answer, a tenant runs out of budget, a validly signed
image from the wrong workflow is refused, and the platform recovers by
itself. It is typeset from the output and timings of
[one recorded `make demo` run](docs/evidence/m5/13-demo-video-run.txt), with
only the recovery wait sped up. The time to first token comes from
[a separate measurement](docs/evidence/m5/12-close-out-ttft.txt).

```bash
make demo          # the whole platform, live, with pass/fail checks (DEMO_CHAOS=0 skips the vLLM kill)
make tunnel        # a public https URL for the capped demo tenant; make tunnel-down to stop it
make dashboards    # Grafana on http://localhost:3000 - SLO, GPU, Cost & Tenancy, Security
```

Or talk to it directly. It is the OpenAI chat API, so any OpenAI client
works with the base URL and key changed:

```bash
curl -N http://localhost:8080/v1/chat/completions \
  -H "Host: palisade.local" \
  -H "Authorization: Bearer $(cat ~/.config/palisade/demo-tenant-a-key)" \
  -H "Content-Type: application/json" \
  -d '{"model": "palisade-small", "stream": true,
       "messages": [{"role": "user", "content": "What is a service mesh?"}]}'
```

The key files hold the demo tenants' raw API keys, which are never committed.
On a fork, `scripts/fork-setup.sh` (below) creates them.

**What it looks like.** All four dashboards were captured from the live
cluster after a load test and a `make demo` run. Below, tenant-b runs out
of budget and gets refused while tenant-a carries on, and repeated prompts
start being served from the cache:

![Cost and tenancy dashboard: tokens per second, budget remaining and budget rejections per tenant, and cache hit rate](docs/img/dashboard-cost.png)

The SLO view of the same run. The wide plateau is the load test being
rate-limited. The later error spike is two failed requests out of very few,
from the demo deleting vLLM mid-response, and it clears on its own:

![SLO dashboard: request rate by status, error rate, p95 latency, time to first token, and in-flight requests against load shedding](docs/img/dashboard-slo.png)

<details>
<summary>GPU and Security dashboards</summary>

VRAM drops when vLLM is deleted and returns when its replacement loads the
model:

![GPU dashboard: utilisation, VRAM used, vLLM queue depth and completion tokens per second](docs/img/dashboard-gpu.png)

![Security dashboard: auth failures, prompt guard blocks, rate-limited requests and Kyverno denials](docs/img/dashboard-security.png)

</details>

`make demo` runs against the real cluster, nothing mocked: a streamed
completion from the GPU, auth and the prompt guard refusing bad requests,
one tenant exhausting its budget while another is unaffected, Kyverno
admitting a signed image and refusing a wrong-signer image and a `:latest`
tag, NetworkPolicies blocking lateral movement and vLLM's egress, vLLM
deleted mid-stream and recovering on its own, and what Prometheus recorded
about all of it - [a full passing run](docs/evidence/m5/12-close-out-make-demo.txt).
Its first run found three real bugs - a Kyverno bypass
for `:latest`, a second variant of a chaos-day audit bug, and an alert
that could never fire - see the [postmortem's addendum](docs/POSTMORTEM-001.md).

The public URL is a Cloudflare Quick Tunnel - no account, no token, a new
hostname every start - and it is off unless someone runs `make tunnel`.
Only the `tenant-public` key (10 requests/minute, 3000 tokens) is handed
out. Why it's built this way, and what it doesn't protect against:
[ADR 0026](docs/adr/0026-public-demo-tunnel.md).

## Why I built this

Running a model is the easy part. The work an AI company needs from its platform
team is everything *around* the model: who may call it, how much each customer
may spend, what is allowed to run, and how anyone can tell when it breaks.
Palisade is that layer, built end to end on one local GPU, with a delivery
pipeline that refuses to ship anything it can't cryptographically verify.

I'm a Cyber Security undergraduate moving into platform and DevSecOps
engineering. The work was split into milestones **M0–M5**, each gated on an
acceptance test. [`documentation/`](documentation/) has a write-up of each one,
dead ends included, and the [devlog](docs/devlog.md) has the working notes.

## Quickstart

```bash
make tools      # install the pinned toolchain (idempotent)
make doctor     # verify the environment, including GPU passthrough
make up         # create the local k3d cluster with GPU support
make gpu-check  # acceptance: a scheduled pod must see the GPU
make gitops     # age key, Argo CD + Kyverno, root app; waits until all Synced
```

After `make gitops`, the only way to change what runs is to push to `main`.
`make help` lists everything.

### Running it from a fork

Argo CD syncs from *my* repository, and both Secrets (tenant keys, Grafana's
password) are encrypted to *my* age key, which is never committed. One script
replaces all of that with yours, before the first `make gitops`:

```bash
scripts/fork-setup.sh https://github.com/<you>/palisade.git
git diff        # review, then commit and push to your main
make gitops
```

It generates an age key and three tenant API keys under `~/.config/palisade`,
re-creates both Secrets, and points the Argo CD apps and projects at your fork.

The published images work as they are: they are public, and Kyverno checks them
against the identity that signed them. To ship your own builds, also change
`saimcyber` to your GitHub owner in `.github/workflows/`, `deploy/`, `docker/`
and `infra/terraform/cluster/`, or Kyverno will — correctly — refuse them.

## GPU access

On **WSL2** the NVIDIA device plugin cannot be used: it discovers GPUs through
NVML, which is unsupported against WSL's `/dev/dxg` driver model. Palisade
injects the GPU with **CDI** instead, so a pod needs both:

```yaml
runtimeClassName: nvidia
metadata:
  annotations:
    cdi.k8s.io/gpu: "nvidia.com/gpu=all"
```

On **native Linux** the device plugin is used as normal, giving real
scheduler-level GPU accounting. `scripts/cluster-up.sh` branches on the host.
The full investigation — three separate failures, including a one-line warning
that was the entire problem — is in
[`docs/adr/0002-gpu-in-k3d.md`](docs/adr/0002-gpu-in-k3d.md).

## Requirements

| Requirement | Notes |
| --- | --- |
| Linux or WSL2 | Developed on WSL2 / Ubuntu 24.04 |
| Docker | With GPU passthrough (`docker run --gpus all`) |
| NVIDIA GPU | Developed against an RTX 3050 Laptop, 4 GB VRAM |
| ~50 GB disk | The node holds ~26 GB of unpacked images, nearly all of it vLLM, plus ~10 GB of compressed layers; then node/CUDA images and weights |
| 16 GB RAM | The WSL2 VM is capped at 10 GB — see `.wslconfig` |

## Cluster profiles

The whole Linux VM is capped at 10 GB of RAM, so the plan assumed the stack
would have to be split in two. Measured, it all fits, and today both targets
do the same thing. The second name is kept for a future, heavier addition:

| Target | Contents |
| --- | --- |
| `make up-lite` | Cluster + GPU support (the application arrives via `make gitops`) |
| `make up-full` | Identical to `up-lite` — M4's observability stack measured small enough to always run, via GitOps (ADR 0023) |

## Repository layout

```
services/gateway/      the gateway (FastAPI) and its unit tests
infra/terraform/       cluster add-ons (Argo CD, Kyverno), and the opt-in AWS module (S3, IAM, OIDC)
deploy/                Helm chart, Argo CD apps, Kyverno policies, SOPS secrets
deploy/observability/  Grafana dashboards and Prometheus alert rules
docker/                the GPU-capable k3s node image and the project-built helper images
scripts/               lifecycle and verification scripts
k8s/                   standalone M0/M1 acceptance-test manifests (GPU, CUDA, bare vLLM)
docs/                  architecture, ADRs, threat model, SLO, runbook, cost, postmortems
docs/evidence/         raw transcripts proving each milestone's claims, M3 through M5
documentation/         the project overview (PDF) and an engineering document per milestone
tests/                 load tests, alert-rule tests, admission-policy tests, Argo CD project checks
```

## Documentation

- [`documentation/Palisade-Overview.pdf`](documentation/Palisade-Overview.pdf) — the whole project in one document; start here
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system diagrams, sync-wave ordering, trust boundaries
- [`docs/THREAT-MODEL.md`](docs/THREAT-MODEL.md) — STRIDE mapped to real controls, and what's explicitly out of scope
- [`SECURITY.md`](SECURITY.md) — how to report a vulnerability
- [`docs/SLO.md`](docs/SLO.md) — the SLIs/targets this platform is actually measured against
- [`docs/RUNBOOK.md`](docs/RUNBOOK.md) — one entry per alert that actually exists, plus one failure no alert can see
- [`docs/COST.md`](docs/COST.md) — real cloud GPU pricing vs. real hosted-API pricing, worked out honestly
- [`docs/POSTMORTEM-001.md`](docs/POSTMORTEM-001.md) — the real bugs chaos testing found, blameless write-up
- [`docs/evidence/`](docs/evidence/) — raw command transcripts proving every claim above actually happened
- [`docs/adr/`](docs/adr/) — architecture decision records, including the dead ends and what was rejected
- [`docs/devlog.md`](docs/devlog.md) — running notes, newest first
- [`docs/FUTURE.md`](docs/FUTURE.md) — what's deliberately left out, and why
- [`docs/CONVENTIONS.md`](docs/CONVENTIONS.md) — how I work on this and what I've settled on
- [`documentation/`](documentation/) — the polished, dual-register (plain-language + technical) per-milestone write-ups

## License

MIT — see [LICENSE](LICENSE).
