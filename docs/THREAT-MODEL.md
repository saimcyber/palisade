# Threat Model

STRIDE applied to an LLM inference platform, not a generic web service -
each threat below is the kind that's specific to running a model behind
a gateway, mapped to the control that actually exists in this
repository and the evidence that it works, not just that it was
intended to.

**Scope.** The gateway, vLLM, Redis, the Kubernetes cluster and its
policies, the CI/CD pipeline, and the opt-in Cloudflare Quick Tunnel
demo (ADR 0026). Out of
scope: the Windows/WSL2 host OS, Docker Desktop itself, and GitHub's own
infrastructure - all trusted boundaries this project depends on but
does not control.

## Spoofing

| Threat | Control | Evidence |
| --- | --- | --- |
| A caller presents another tenant's identity | API keys are never stored in plaintext - only a SHA-256 hash is compared, and the raw key never outlives `auth.py`'s one function call | `app/auth.py`, ADR 0021 |
| A build pipeline that isn't this repository's own CI produces a signature Kyverno accepts | Keyless cosign signing ties the signature to an exact GitHub OIDC identity: this repository, this workflow file, `refs/heads/main` - not a key anyone could copy | ADR 0008, `deploy/policies/kyverno-verify-signatures.yaml` |
| GitHub's OIDC subject claim is matched against a stale/mutable format, letting a different repo's token pass | `use_immutable_subject` checked explicitly before any trust policy was written | ADR 0009, docs/CONVENTIONS.md's OIDC note |

## Tampering

| Threat | Control | Evidence |
| --- | --- | --- |
| An image is modified after signing (registry compromise, MITM) | Cosign signature verification at admission, scoped per-namespace, enforced (`failureAction: Enforce`) | `docs/evidence/m3/03-unsigned-image-refused.txt`, `docs/evidence/m4/06-*` |
| Model weights are poisoned or substituted | `model-verify` Job checks a keyless-signed SHA-256 manifest against every downloaded file before vLLM ever starts, and fails closed | ADR 0012 |
| The live cluster is changed by hand, bypassing Git | Argo CD's `selfHeal` reverts any drift on the next reconcile | `docs/evidence/m3/05-argocd-self-heal.txt` |
| A request body is tampered with in transit | Not mitigated for the local Ingress (plain HTTP on localhost - a stated M3 limitation); the public path, the Cloudflare Quick Tunnel, terminates TLS 1.3 at Cloudflare's edge, and `cloudflared` reaches that edge over its own encrypted QUIC/HTTP2 connection | `docs/evidence/m5/10-public-tunnel.txt` |
| A floating tag (`:latest`) lets a different build run later than the one reviewed | `disallow-latest-tag`, including a second rule for the `repo:latest@sha256:...` form Kyverno's own digest pinning produces - without it, `:latest` was admitted for exactly this project's own signed images. Every rule also covers init containers, which until the close-out audit it did not | `deploy/policies/kyverno-disallow-latest-tag.yaml`, `tests/policy/`, `make demo` §6, ADR 0029 |
| A third-party image (vLLM, Redis, Grafana, Prometheus, kube-state-metrics) is re-pointed upstream under the same tag | Pinned as `tag@sha256:` - the node pulls the digest, so a re-pushed tag changes nothing until a commit moves the pin | ADR 0031 |
| A binary baked into an image (cosign, sops) or used in CI (syft, helm, kubeconform, Kyverno CLI) is swapped at its download URL | Each download is checked against the project's published SHA-256 before use | ADR 0031 |
| A tenant lowers its own recorded spend - a negative `max_tokens` made the budget reservation negative, and on the streaming path that credit was kept | `max_tokens` must be a positive integer or absent, checked before anything is reserved; the request is refused with an audited `400`. Reproduced live before the fix (one request: counter `-999995`) | ADR 0032, `tests/test_request_validation.py`, `docs/evidence/m5/12-close-out-*` |
| A commit deploys outside the platform's boundary (another namespace, another repository, `argocd` itself) | Argo CD projects: workload apps may deploy only this repository into `palisade`/`monitoring`, only four named cluster-scoped kinds; the root app may create only Applications; `default` is emptied | ADR 0030, `deploy/argocd/projects.yaml` |

## Repudiation

| Threat | Control | Evidence |
| --- | --- | --- |
| No record of which tenant did what, or why a request was refused | One structured `chat_completion_settled` audit line per request, at every terminal outcome (success, every rejection reason, every error) - tenant, outcome, status, token counts, duration | `app/routes/chat.py::_audit`, `docs/evidence/m4/07-streaming-live.txt` |
| The audit record itself is wrong - a failed request logged as a success | Every upstream failure mode found so far maps to `upstream_error`: an abrupt mid-stream disconnect, vLLM's own in-band `{"error": ...}` event on a graceful shutdown, and an unreachable Redis (audited `redis_unavailable`, not a bare 500 with no line at all) | `docs/POSTMORTEM-001.md`, `tests/test_streaming.py`, `tests/test_redis_unavailable.py` |
| A request leaves no record at all | Malformed bodies (not JSON, not an object, bad `max_tokens`) used to raise an unhandled `500` with no audit line; they are now an audited `400 invalid_request`. A client that hangs up mid-stream is recorded as `499 client_disconnected`, settled exactly once even under cancellation | ADR 0032, `tests/test_stream_lifecycle.py` |
| A cluster change has no record of who/why | Every change is a Git commit; ADRs record the decision at the time it was made, not reconstructed after | `docs/adr/` |
| **Gap**: audit lines are container stdout only - nothing ships them anywhere durable | Not mitigated. A real deployment would need a log pipeline (Loki, CloudWatch, anything); this one relies on `kubectl logs` still having the data, which rotates |  |

## Information Disclosure

| Threat | Control | Evidence |
| --- | --- | --- |
| Tenant A receives tenant B's cached answer | The response cache key includes the tenant's hash - no two tenants can ever share an entry | `app/cache.py`, `tests/test_cache.py::test_different_tenants_never_share_a_cache_entry` |
| A tenant receives a cached answer to a *different* request (other `stop`, `seed`, `tools`, sampling settings) | The key covers the whole policy-applied request except delivery-only fields (`stream`, `stream_options`); it used to cover an allowlist of fields | ADR 0032, `tests/test_cache.py` |
| A prompt containing PII (email, SSN, card number) is forwarded to the model or appears in a log | The prompt guard redacts these patterns before the request leaves the gateway, in plain-string content and in every text part of OpenAI multi-part content (the multi-part form was skipped until the close-out audit); the audit log never contains prompt content at all, by construction | ADR 0022, ADR 0032, `tests/test_privacy.py`, `tests/test_guard.py` |
| Secrets (API keys, tenant config, Grafana's admin password) committed in plaintext | SOPS + age - only encrypted values are ever committed; the private key never enters Git | ADR 0015 |
| Gateway internals (`/metrics` - every tenant's name, spend and remaining budget - plus `/docs`, `/openapi.json`, `/readyz`) reachable from the edge | The Ingress is an explicit allowlist: `/v1` (Prefix) and `/healthz` (Exact); everything else is Traefik's own 404 and never reaches the gateway. It routed `/` until M5 - found and fixed before the public tunnel, which fronts this Ingress, ever ran. Grafana and Prometheus are never routed through it at all | `deploy/charts/palisade/templates/gateway-ingress.yaml`, `docs/evidence/m5/10-public-tunnel.txt` |
| **Gap**: any valid key works through the public tunnel, not only the demo key | Not enforced - only `tenant-public`'s key (10 req/min, 3000 tokens) is ever handed out, which is a procedure, not a control. Enforcing it needs an edge rule an account-less Quick Tunnel cannot carry | ADR 0026 |
| A raw API key is recoverable from gateway memory or a core dump | Only the SHA-256 hash is ever held past the single `authenticate()` call - a dump of this process yields no usable credential | `app/auth.py` |

## Denial of Service

| Threat | Control | Evidence |
| --- | --- | --- |
| One tenant exhausts the model's capacity, starving every other tenant (**token exhaustion as DoS** - the plan names this explicitly) | Per-tenant token budgets, checked and reserved *before* the GPU is touched - confirmed live: tenant-b exhausted while tenant-a stayed at 100% success | `docs/evidence/m4/08-two-tenants-k6-run-post-rebuild.txt` |
| A tenant floods the gateway with requests | Sliding-window rate limit, atomic Lua reservation, race-tested | ADR 0021, `tests/test_tenancy.py` |
| One request multiplies its own cost - `n: 8` generated eight completions on a single reservation and a single load-shedding slot (reproduced live: 3 choices, 24 tokens, on a reservation for 8) | `n` is pinned to 1 and `best_of` dropped by the server-side policy | ADR 0032, `tests/test_request_validation.py` |
| Too many requests queue behind a saturated vLLM, so every request eventually times out instead of a clean, fast failure | Load shedding: a bounded in-flight ceiling returns `503` immediately once saturated, rather than queueing indefinitely | ADR 0024, `tests/load/saturation.js`, `.github/workflows/load-test.yml` |
| VRAM exhaustion crashes vLLM | Not prevented - `--kv-cache-memory-bytes` bounds normal operation. Chaos day's deliberate exhaustion degraded *softly* on this host (the Windows driver backed the overflow with host RAM) rather than crashing, which would plausibly not hold on native Linux. `PalisadeGPUMemoryPressure` (>90% for 5m) now pages before that point - before chaos day, no alert watched GPU memory at all | `docs/evidence/m5/07-chaos-vram-exhaustion.txt` |
| Redis becomes unavailable, silently disabling budget/rate-limit enforcement | Fails closed per request: every Redis call sits behind the handler's `RedisError` catch, so with Redis down each request gets an audited `503 redis_unavailable` and is never served with limits unchecked. (Until ADR 0027 this was also enforced by pulling the gateway from rotation via `/readyz` - which hid the failure from the audit log and from Prometheus rather than adding protection) | `app/routes/chat.py`, `docs/evidence/m5/03-chaos-redis-pause.txt`, ADR 0027 |

## Elevation of Privilege

| Threat | Control | Evidence |
| --- | --- | --- |
| A compromised container escapes to the node or escalates privilege | Two independent layers. Kyverno: non-root, numeric UID, `drop: [ALL]` capabilities, read-only root filesystem, memory limits, on every container *and init container* in `palisade`. Pod Security Admission `restricted` (v1.36) on both `palisade` and `monitoring`: no privileged containers, host namespaces, `hostPath`, privilege escalation, or unconfined seccomp, ephemeral containers included | ADR 0013, 0019, 0029 |
| A compromised pod uses its service-account token against the Kubernetes API | No token is mounted (`automountServiceAccountToken: false`) in any pod that never calls the API - all of them except kube-state-metrics, whose role is read-only | close-out audit, `deploy/` |
| An unsigned or tampered image is scheduled into the cluster | Signature verification at admission for every first-party image in `palisade` and `monitoring`: gateway, model-verify and gpu-exporter. **Gap**: `sops-cmp` runs beside Argo CD in `argocd`, outside that policy's scope. It goes through the same scan-and-sign pipeline and is pinned by digest, but its signature is checked by whoever merges the bump, not by the cluster | ADR 0018, `docs/evidence/m4/06-*` |
| A compromised pod uses the network to reach other services or the internet | Default-deny NetworkPolicy; vLLM has **zero** egress of any kind, confirmed with raw-IP/DNS/hostname probes and controls | ADR 0014, `docs/evidence/m3/04-networkpolicy-enforcement.txt` |
| A compromised CI job or leaked token gains standing cloud access | GitHub OIDC-federated, short-lived AWS credentials - no long-lived access key exists to leak. The AWS integration is now an opt-in module, off by default: the account it ran against during M2 was decommissioned, and the CI jobs skip unless the repository's `AWS_ENABLED` variable is set | ADR 0009, ADR 0028 |

## Supply chain (cross-cutting)

Every first-party image (gateway, model-verify, sops-cmp, gpu-exporter)
goes through the identical pipeline: build, Trivy HIGH/CRITICAL gate
(`exit-code: 1`, no silent downgrade), SBOM via Syft, keyless cosign
signature, SBOM attestation - all before the digest that reaches the
cluster is chosen. The pushed digest itself is scanned again before it is
signed, so the signature covers exactly what Trivy saw (ADR 0031). For the three that
run in `palisade` and `monitoring`, a tampered or re-pushed image without that
exact chain is refused at admission, not just at build time - the distinction
that makes this a supply-chain control rather than a CI nicety. `sops-cmp` is
installed with Argo CD, before any policy exists, so its digest pin is what
protects it. vLLM's
own upstream image is the one named, accepted exception (trusted on its
publisher's word, not a signature) - recorded honestly in M3's
limitations rather than quietly exempted from this table. Since the
close-out audit it is at least trusted at one exact build: it is pinned
by digest, as are the other third-party images. Grafana no longer
downloads plugin updates at runtime either; it runs only the plugin code
in its pinned image.

## Explicitly not modeled

- **Prompt injection is defence in depth, not solved.** The guard
  (ADR 0022) catches textbook phrasing; a determined attacker using
  synonyms, encoding, or multi-turn framing is not caught by anything
  here. Stated as a limitation at the point it was built, not
  discovered later.
- **Model poisoning via the training data itself.** Out of scope - this
  project serves a pre-trained model and verifies the weights it
  downloads match a known-good checksum; it has no opinion on how that
  checksum's own weights were produced.
- **Side-channel attacks on the GPU** (timing, power analysis) -
  genuinely out of scope for a single-owner project on shared consumer
  hardware.
