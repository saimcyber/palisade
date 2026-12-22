# Runbook

One entry per alert that actually exists (`deploy/observability/prometheus-config.yaml`),
then one failure that has happened and that no alert can see. No speculative entries for alerts that don't exist yet - a runbook
entry for an alert nobody wrote is a lie waiting to be found during an
actual incident.

---

## PalisadeSLOBurnRateHigh

**Fires when:** the chat-completion `5xx` rate, *minus* deliberate
load-shed `503`s, exceeds 5%, sustained `for: 5m`.

**What it means:** Requests are failing for real - something in the
gateway, Redis, or vLLM is actually broken. Load shedding is excluded
(it has its own alert, `PalisadeLoadShedding`), and since ADR 0027 a vLLM
or Redis outage *does* count here: the gateway stays in rotation and
answers each request with an audited `503`, rather than being pulled from
its Service and leaving the ingress to answer anonymously.

**First checks:**
1. `kubectl logs -n palisade deploy/palisade-gateway --tail=50` - look
   for `outcome: "upstream_error"` or `"redis_unavailable"` in the
   `chat_completion_settled` lines and read the `status` field.
2. `kubectl get pods -n palisade` - is vLLM `Running` and `1/1`? A
   crashed or restarting vLLM pod is the most likely cause.
3. Ask the gateway which dependency is down - `/readyz` names it (the
   image has no `curl`, so use its Python):
   ```bash
   kubectl exec -n palisade deploy/palisade-gateway -- python -c \
     "import urllib.request as u, urllib.error as e
   try: print(u.urlopen('http://localhost:8080/readyz').read().decode())
   except e.HTTPError as x: print(x.code, x.read().decode())"
   ```

**Likely fix:** If vLLM crashed, let it restart (`kubectl get pods -w`)
and confirm `/readyz` recovers once it does. If Redis is unreachable,
check the pod and ask it directly:
```bash
kubectl get pods -n palisade -l app.kubernetes.io/name=redis
kubectl logs -n palisade deploy/redis --tail=20
kubectl exec -n palisade deploy/redis -- redis-cli ping
```
`PONG` with the gateway still reporting `redis_unavailable` points at the path
between them: the `redis` Service, or `networkpolicy-redis.yaml`. No answer
means Redis itself is hung, and deleting the pod is safe. It resets every
tenant's rate-limit and budget window, which ADR 0021 accepts, and nothing
else is stored there but cached responses.

---

## PalisadeGPUSaturated

**Fires when:** `nvidia_smi_utilization_gpu_ratio` exceeds 95%,
sustained `for: 10m`.

**What it means:** The GPU is genuinely busy, not necessarily a
problem by itself - check whether requests are still being served
correctly before assuming this needs intervention.

**First checks:**
1. Check the GPU & Model dashboard's queue-depth panel
   (`vllm:num_requests_waiting`) - a growing queue alongside high
   utilisation means demand is outpacing capacity, which is exactly
   what `PalisadeLoadShedding` (below) exists to handle gracefully.
2. Check `palisade_load_shed_total` is actually incrementing. If GPU
   utilisation is high but nothing is being shed, the in-flight ceiling
   (`max_in_flight_upstream_requests`, default 8) may be set too high
   for what this GPU can actually sustain.

**Likely fix:** This is expected behaviour under real load, not an
incident on its own - the system is designed to shed before this
becomes a correctness problem. If it's sustained and legitimate, the
next step is lowering `max_in_flight_upstream_requests` (ADR 0024) so
shedding engages earlier, protecting latency for admitted requests at
the cost of admitting fewer.

---

## PalisadeGPUMemoryPressure

**Fires when:** `nvidia_smi_memory_used_bytes / nvidia_smi_memory_
total_bytes` exceeds 90%, sustained `for: 5m`.

**What it means:** The GPU is close to running out of VRAM. Added
after M5's chaos day found that an earlier VRAM-exhaustion test peaked
at ~95.4% memory used with no alert firing at all - `PalisadeGPU
Saturated` only watches compute utilisation, which is a different
thing entirely from memory pressure.

**First checks:**
1. `kubectl get pods -n palisade -l app.kubernetes.io/name=vllm` - is
   vLLM still `1/1 Running`? Memory pressure from something *other*
   than vLLM (a stray debugging pod, a leaked process) is the most
   likely cause if vLLM itself looks healthy.
2. `nvidia-smi` on the host - compare dedicated VRAM usage against
   what vLLM's own Deployment is configured to use
   (`--gpu-memory-utilization`, `--kv-cache-memory-bytes` in
   `deploy/charts/palisade/values.yaml`).
3. On a WSL2/Windows host specifically: this metric only sees
   dedicated VRAM, not the Windows driver's shared-memory fallback
   (`docs/evidence/m5/07-*`) - this alert can fire while the platform
   is still serving correctly, just more slowly. On native Linux there
   is no such fallback, and this alert firing is a much stronger
   signal of imminent failure.

**Likely fix:** Delete whatever is holding memory that isn't vLLM.
If vLLM itself is the only thing running and this still fires, the
GPU genuinely doesn't have enough VRAM for the current configuration -
lower `--gpu-memory-utilization` or `--kv-cache-memory-bytes`, at the
cost of a smaller KV cache and lower max concurrency.

---

## PalisadeTenantBudgetExhausted

**Fires when:** `increase(palisade_budget_rejected_total[5m]) > 0`.

**What it means:** A tenant hit its configured token budget - this is
**working as designed**, not an incident. Confirmed firing live for
real during M4's acceptance test (`docs/evidence/m4/02-*`).

**First checks:**
1. The alert's `tenant` label names who. Check the Cost & Tenancy
   dashboard's "budget remaining by tenant" panel to confirm it's
   genuinely at zero, not a metric lag artefact.
2. If this fires for a tenant whose budget *shouldn't* be exhausted
   (wrong tenant, unexpectedly low configured budget), check
   `PALISADE_TENANTS` in the gateway's Secret
   (`deploy/secrets/gateway-secret.enc.yaml`) for a misconfigured value.

**Likely fix:** If the budget is correctly exhausted and the tenant
needs more, that's a SOPS-encrypted secret edit and a redeploy - not a
live, hot-reloadable change (ADR 0021's stated limitation: tenant
config is read once at startup).

---

## PalisadeInjectionBlockSpike

**Fires when:** more than 5 suspected prompt-injection attempts in 5
minutes (`palisade_prompt_guard_blocks_total{reason="injection_suspected"}`).

**What it means:** Either a real attacker is probing the gateway, or a
legitimate integration is sending prompts that happen to match the
guard's coarse regexes (ADR 0022 - it's deliberately keyword-based and
can false-positive on legitimate text that resembles the textbook
injection phrasing).

**First checks:**
1. Check the Security dashboard's prompt-guard panel for how concentrated
   in time the spike is. The metric carries only a `reason`, so get the
   tenant from the audit log:
   `kubectl logs -n palisade deploy/palisade-gateway --since=15m | grep injection_suspected`.
2. The gateway's audit log never contains prompt content (by design,
   ADR 0022/`tests/test_privacy.py`) - there is no way to inspect *what*
   was blocked from inside this project's own logging. If root-causing
   a false positive requires seeing the actual text, that has to come
   from the caller's own side, not this platform's logs.

**Likely fix:** If it's a real attack, no action is needed beyond
confirming the guard is actually blocking (it is, by construction - a
block is what triggered the alert). If it's a false positive from a
legitimate integration, the regex in `app/guard.py` needs narrowing -
a code change, not a runtime config change.

---

## PalisadeRestartLoop

**Fires when:** any `palisade` namespace pod restarts more than 3 times
in 15 minutes.

**What it means:** Something is crash-looping - most likely vLLM (OOM,
bad weights) or the gateway (unhandled exception, bad config).

**First checks:**
1. `kubectl get pods -n palisade` - which pod, and what's its restart
   count.
2. `kubectl logs -n palisade <pod> --previous` - the crashed instance's
   last log lines, not the new one's.
3. If it's vLLM: check for `torch.OutOfMemoryError` specifically (see
   docs/CONVENTIONS.md's GPU notes - this has a known history on this
   hardware).

**Likely fix:** Depends entirely on the crash reason found above. A
genuine VRAM exhaustion is covered by `docs/POSTMORTEM-001.md`'s
chaos-day finding.

**On WSL2: `torch.OutOfMemoryError` with VRAM reported free.** If vLLM
fails at startup on a small allocation (20-150 MiB) while the error
message says over 1 GiB of the card is free, the card is not what ran
out. Windows did. GPU memory a pod allocates through `/dev/dxg` is
charged to the Windows-side `vmmemWSL` process, on top of the VM's own
memory, and Windows refuses it once its commit limit is reached. The
close-out audit hit this right after the vLLM image pull (8.6 GB, about three times that unpacked): the VM was
holding several GB of page cache, Windows had about 0.5 GB free, and
vLLM failed 8 starts in a row with an unchanged config that had passed
before.

1. Check from Windows (PowerShell):
   `$o=Get-CimInstance Win32_OperatingSystem; $o.FreeVirtualMemory/1MB`
   is commit headroom in GB. Under ~2 GB means this is the cause.
   `(Get-Process vmmemWSL).PrivateMemorySize64/1GB` shows how much the
   VM holds.
2. Give the page cache back (it refills on demand):
   `docker exec k3d-palisade-server-0 sh -c 'sync; echo 1 > /proc/sys/vm/drop_caches; echo 1 > /proc/sys/vm/compact_memory'`.
   `make gitops` does this itself, repeatedly during the image pre-pull and
   once more before vLLM starts. Doing it only afterwards was not enough:
   the pull alone took a 16 GB host down to about 1 GB of headroom.
3. `kubectl delete pod -n palisade -l app.kubernetes.io/name=vllm` to
   skip the CrashLoopBackOff wait, then watch it reach `1/1`.
4. If the gateway still doesn't appear, check that the `palisade` app
   isn't stuck on a failed sync. Its retry policy (ADR 0030) re-attempts
   on its own, at most 5 minutes apart.

Lowering `--kv-cache-memory-bytes` or `--max-model-len` will not fix this
case, and would change the configuration `docs/SLO.md` was measured
under. Keep image builds and large pulls away from a vLLM start on this
machine.

---

## PalisadeLoadShedding

**Fires when:** `increase(palisade_load_shed_total[5m]) > 0`.

**What it means:** The gateway is deliberately refusing requests with
`503` because too many are already in flight to vLLM - this is the
system protecting itself, working as designed (ADR 0024), confirmed
live under real saturation (`docs/evidence/m5/01-*`).

**First checks:**
1. Is this expected (a real traffic spike, or an intentional load test)
   or unexpected (normal-looking traffic volume triggering it)? Check
   the SLO dashboard's "in-flight requests vs. the shed ceiling" panel.
2. If it's firing under normal traffic, the ceiling
   (`max_in_flight_upstream_requests`, default 8) may be set too low
   for what this hardware can actually sustain - cross-check against
   `docs/SLO.md`'s saturation numbers.

**Likely fix:** No action needed if this is genuinely protecting the
system under real saturation - that's the intended behaviour. If it's
firing too eagerly, raise `max_in_flight_upstream_requests` and
re-measure with `tests/load/saturation.js`, not by guessing.

---

## PalisadeGatewayDown

**Fires when:** Prometheus cannot scrape the gateway (`up == 0`) or the
target is missing altogether (`absent(...)`), sustained `for: 2m`.

**What it means:** Every other gateway alert is computed from metrics the
gateway itself exports, so a gateway that is down, never scheduled, or
unreachable silences all of them at once. This is the one alert that
fires on that silence. It was added in the close-out audit, after it
showed the burn-rate rule could not see a gateway that wasn't there.

**First checks:**
1. `kubectl get deploy,pods -n palisade -l app.kubernetes.io/name=palisade-gateway`.
   No pods at all usually means a sync problem, not a crash:
   `kubectl -n argocd get application palisade` and its
   `status.operationState.message`. The gateway is sync-wave 2, so it is
   only created once vLLM (wave 1) is healthy.
2. Pods present but not `1/1`: `kubectl describe pod` for admission
   refusals (Kyverno or Pod Security) and `kubectl logs --previous` for
   crashes.
3. Pods healthy but still alerting: the scrape path. Check Prometheus'
   Targets page: `kubectl port-forward -n monitoring svc/prometheus 9090:9090`,
   then <http://localhost:9090/targets>. Prometheus scrapes the
   gateway Service on port 8080, which `networkpolicy-gateway.yaml`
   admits from any source. A change to that rule, or to the Service, is
   the first suspect.

**Likely fix:** Stuck behind vLLM, fix vLLM first (`PalisadeRestartLoop`
above). Refused at admission, the refusal message names the policy, and
the manifest is fixed in git rather than by hand. A network policy or
Service change that broke the scrape is reverted the same way.

---

## A merged sops-cmp digest isn't running

The SOPS plugin is a sidecar on Argo CD's own repo-server, which the
Terraform bootstrap installs. Argo CD doesn't deploy it, so after merging a
`Bump sops-cmp digest` PR every app still reads Synced while the old image
keeps running. Compare
`kubectl -n argocd get pods -l app.kubernetes.io/name=argocd-repo-server -o yaml | grep sops-cmp`
with `infra/terraform/cluster/argocd-values.yaml`, then run `make gitops` to
roll it. Hard-refresh `palisade-secrets` afterwards: Synced means the new
image can decrypt.
