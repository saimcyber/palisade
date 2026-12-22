# -*- coding: utf-8 -*-
"""Content for the project overview: the whole project in one document."""
import os

from docx_kit import *  # noqa: F403

SECTIONS = ["cover", "problem", "architecture", "request_path", "delivery_path",
            "security", "choices", "results", "story", "limits", "running", "doc_map"]

DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "docs")


def picture(D, *path, width=6.5, caption=""):
    par = D.d.add_paragraph()
    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    par.add_run().add_picture(os.path.join(DOCS, *path), width=Inches(width))
    keep_with_next(par)
    no_space(par, 4, 3)
    D.p(caption, size=9, color=SLATE, after=10)


def cover(D):
    t = D.d.add_table(rows=1, cols=1)
    c = t.rows[0].cells[0]
    shade_cell(c, F_COVER)
    c.text = ""
    for i, (text, size, col, before, after) in enumerate((
        ("PALISADE", 28, WHITE, 22, 2),
        ("Project Overview", 17, RGBColor(0xC9, 0xE6, 0xE9), 2, 2),
        ("A secure, self-hosted LLM inference platform", 11.5, RGBColor(0xC9, 0xE6, 0xE9), 4, 20),
    )):
        p = c.paragraphs[0] if i == 0 else c.add_paragraph()
        no_space(p, before, after)
        r = p.add_run(text)
        r.bold = i == 0
        r.font.size = Pt(size)
        r.font.name = BODY_FONT
        r.font.color.rgb = col
    D.spacer(8)
    D.p("Palisade runs an open language model on one local GPU and builds the platform an AI company "
        "needs around it: identity, spending limits, abuse filtering, monitoring, and a delivery "
        "pipeline that refuses to run anything it cannot verify. This document explains the whole "
        "project and says where in the repository the evidence is.", size=11)
    D.table(["At a glance", ""], [
        ["Author", "Saim Zaib"],
        ["Repository", "https://github.com/saimcyber/palisade (MIT licence)"],
        ["Model", "Qwen3-0.6B served by vLLM on an NVIDIA RTX 3050 Laptop GPU with 4 GB of VRAM"],
        ["Platform", "Kubernetes (k3d), Helm, Argo CD, Kyverno, Terraform, Redis, Prometheus, Grafana"],
        ["Supply chain", "GitHub Actions, Trivy, Syft, cosign keyless signing, GitHub Container Registry"],
        ["Cloud cost", "Zero. An AWS module exists, is optional, and is switched off"],
        ["Status", "Complete. Six milestones, each closed by an acceptance test on a clean rebuild"],
    ], widths=[1.35, 5.25])
    D.callout("The idea in one sentence",
              "Every request is checked before it can use the GPU, and every image is checked before "
              "it can use the cluster.", "ok")


def problem(D):
    D.h1("1. The Problem")
    D.p("Starting a language model takes one command. Offering it to other people as a service raises "
        "questions that command does not answer. Each one shaped a part of Palisade.")
    D.table(["Question", "Palisade's answer"], [
        ["Who is calling?", "Each customer (tenant) has an API key. Only its SHA-256 hash is stored."],
        ["Who is spending the money?", "A token budget per tenant, reserved **before** the GPU does any work."],
        ["What if everyone calls at once?", "A rate limit per tenant and a cap on work in progress. Extra "
         "requests get a fast, clear refusal instead of a timeout."],
        ["Is this the software we built?", "Images are scanned and signed in CI. The cluster checks the "
         "signature itself and refuses anything else."],
        ["Is this the model we chose?", "Every weight file is compared with a signed list of hashes before "
         "the model server may start."],
        ["Who changed production?", "Git is the only way in. Manual changes are reverted automatically."],
        ["Would we know if it broke?", "Four dashboards, eight tested alert rules, a runbook, and failures "
         "caused on purpose to check all of them."],
    ], widths=[2.0, 4.6])


def architecture(D):
    D.h1("2. Architecture")
    picture(D, "img", "architecture.png",
            caption="The running platform. Shaded boxes are on the path of a request to the GPU.")
    D.p("Two decisions shape everything else. **The gateway is the product and the model is a "
        "replaceable part:** a larger model on a larger GPU would sit behind the same controls. "
        "**Monitoring can never block serving:** it is deployed last, so a failed dashboard cannot "
        "stop the gateway or the model from being released (ADR 0023).")
    D.p("Everything runs on one laptop. The GPU has to pass from Windows through WSL2, Docker and "
        "containerd to reach a pod, which was the riskiest unknown and was solved first (ADR 0002).")


def request_path(D):
    D.h1("3. The Path of a Request")
    D.p("The API copies OpenAI's chat format, so existing clients work by changing the address and the "
        "key (ADR 0004). Inside the gateway, cheap checks come first.")
    D.table(["Step", "Check", "If it fails"], [
        ["1", "**Authentication**: hash the key, look up the tenant", "401"],
        ["2", "**Rate limit**: sliding 60-second window, in Redis", "429 `rate_limited`"],
        ["3", "**Validation**: well-formed body, positive `max_tokens`", "400 `invalid_request`"],
        ["4", "**Prompt guard**: length, known injection phrases; emails, card and social security numbers are redacted", "400"],
        ["5", "**Budget**: reserve the estimated tokens, atomically", "429 `budget_exhausted`"],
        ["6", "**Cache**: the same tenant's identical, non-streamed request", "A hit returns the saved answer"],
        ["7", "**Load shedding**: at most 8 requests with the model at once", "503, and the reservation is refunded"],
        ["8", "**vLLM** generates; the budget is corrected to the real usage", "Audited 502 or 503"],
    ], widths=[0.5, 4.2, 1.9])
    D.p("Every authenticated request ends in one audit line with its tenant, outcome, status and token "
        "counts, and never the prompt. If Redis is unavailable, requests are refused rather than "
        "served without limits.")


def delivery_path(D):
    D.h1("4. The Path of a Change")
    picture(D, "img", "supply-chain.png",
            caption="From a commit to a running pod. A failure at any step stops everything after it.")
    D.p("**No signing key exists.** cosign uses the short-lived identity GitHub gives each CI job. The "
        "signature therefore names the exact workflow file, repository and branch that built the image, "
        "and there is no private key to leak (ADR 0008).")
    D.p("**The cluster does not trust the pipeline.** Kyverno verifies the signature again when a pod "
        "is created. An unsigned image is refused, and so is one that was really signed but by a "
        "different workflow of this same repository:")
    D.code("$ kubectl apply -f unsigned-pod.yaml\n"
           "admission webhook \"mutate.kyverno.svc-fail\" denied the request:\n"
           "  verify-palisade-image-signatures: verify-gateway-signature:\n"
           "    failed to verify image ghcr.io/saimcyber/palisade-gateway@sha256:...\n"
           "    sigstore bundle verification failed: no matching signatures found")
    D.p("**Git is the control panel.** Argo CD pulls the desired state from `main` and undoes manual "
        "changes. Admission policies are installed before any workload, so no pod can start before the "
        "rules that judge it exist (ADR 0020).")


def security(D):
    D.h1("5. Security in Layers")
    D.p("The full version is `docs/THREAT-MODEL.md`, which maps STRIDE threats to controls and evidence. "
        "These are the attacks that matter most here.")
    D.table(["Attack", "What stops it", "Proof"], [
        ["A malicious image is pushed to the registry", "Signature check at admission, bound to one "
         "workflow on `main`", "`docs/evidence/m3/03`, `docs/evidence/m5/05`"],
        ["The model files are swapped", "Signed hash list, checked by a separate job; the model server "
         "does not start on a mismatch", "ADR 0012"],
        ["A taken-over model server sends data out", "Network policy: vLLM has no outbound access at all",
         "`docs/evidence/m3/04`"],
        ["A container is taken over", "Non-root, read-only file system, no Linux capabilities, enforced by "
         "Kyverno and by Pod Security `restricted`", "`docs/evidence/m5/12-close-out-pod-security`"],
        ["One tenant tries to use everything", "Rate limit, token budget and load shedding", "`docs/evidence/m4/01`, `docs/evidence/m4/08`"],
        ["Secrets are read from the public repository", "Values are encrypted with SOPS and age; the private "
         "key is never committed", "ADR 0015"],
        ["A bad commit deploys somewhere it should not", "Argo CD projects limit the repository, the "
         "namespaces and the kinds of object", "ADR 0030"],
    ], widths=[1.9, 3.0, 1.7])


def choices(D):
    D.h1("6. Main Choices, and What Was Rejected")
    D.table(["Chosen", "Rejected", "Reason"], [
        ["**vLLM**", "Ollama, llama.cpp, TGI", "A production server with metrics and explicit memory "
         "controls (ADR 0003)"],
        ["**CDI** for the GPU", "NVIDIA device plugin", "The plugin relies on NVML, which cannot see the "
         "GPU under WSL2. Native Linux still uses it (ADR 0002)"],
        ["**One model replica**", "Autoscaling", "There is one GPU, and CPU load says nothing about it (ADR 0005)"],
        ["**Keyless signing**", "A stored key pair", "Nothing to store, rotate or steal (ADR 0008)"],
        ["**Argo CD**", "Flux; deploying from CI", "Health per application in one view, and no cluster "
         "credentials in CI (ADR 0016)"],
        ["**Kyverno**", "OPA Gatekeeper", "Policies in YAML, with signature checking built in (ADR 0013)"],
        ["**SOPS and age**", "Vault, Sealed Secrets", "Small, and encrypted files stay reviewable in Git (ADR 0015)"],
        ["**Plain manifests** for monitoring", "kube-prometheus-stack", "Five fixed targets do not need an "
         "operator (ADR 0023)"],
        ["**CI against a stub model**", "A self-hosted GPU runner", "On a public repository, a stranger's "
         "pull request could run code on the machine that holds the keys (ADR 0025)"],
    ], widths=[1.6, 1.7, 3.3])


def results(D):
    D.h1("7. Measured Results")
    D.table(["Measurement", "Target", "Result"], [
        ["95th percentile latency, light load", "under 2 s", "1.73 s, repeated at 1.39 s"],
        ["95th percentile latency of served requests during a flood", "under 1 s", "626 ms, repeated at 888 ms"],
        ["Requests ending in an answer or a clear refusal", "100%", "100% of 20,113, with no server errors"],
        ["Effect of one tenant's exhausted budget on another", "at least 99% success", "100% in two runs"],
        ["Time to first token, one request at a time", "measured only", "median 59 ms, 95th percentile 85 ms"],
        ["Recovery after deleting the model server", "no human action", "Serving again after 91 s in the recorded demo"],
    ], widths=[3.2, 1.3, 2.1])
    D.p("**The flood test, in full.** Thirty clients sent 20,113 requests in one burst. The rate limit "
        "refused 19,993, load shedding refused 76, and 44 were answered. 44 + 76 = 120, exactly the "
        "tenant's limit per minute. Refusing nearly everything, quickly and clearly, is the behaviour "
        "being tested.")
    picture(D, "img", "dashboard-cost.png", width=6.2,
            caption="Live dashboard: tenant-b runs out of budget and is refused while tenant-a carries on.")
    D.p("**What it would cost.** At the throughput measured under that flood, a rented GPU at $1.006 per "
        "hour works out at about $17.91 per million output tokens, against $0.60 for a small hosted "
        "model. Self-hosting at this scale is about 30 times dearer. Its value is control, privacy and "
        "policy, not price (`docs/COST.md`).")


def story(D):
    D.h1("8. What Breaking It Revealed")
    D.p("For chaos testing, the expected result of each failure was written down before causing it. "
        "These are the most useful things that testing and a final audit turned up.")
    D.table(["What was found", "How", "What changed"], [
        ["A broken answer was recorded as a success", "Deleting the model server in mid-stream",
         "The disconnect is now an audited `502`"],
        ["A stalled Redis produced a bare `500` and no audit line", "Pausing Redis",
         "An audited `503`, and never a request served without limits"],
        ["A negative `max_tokens` gave a tenant almost a million free tokens", "Close-out audit",
         "Validation before anything is reserved"],
        ["Init containers bypassed the admission policies", "Close-out audit",
         "Both container types covered, with 17 policy tests in CI"],
        ["CI scanned one build and signed another", "Close-out audit", "The pushed digest is scanned before it is signed"],
        ["Readiness checks hid the gateway during an outage", "First run of `make demo`",
         "The gateway stays reachable and answers with a clear `503`"],
    ], widths=[2.6, 1.8, 2.2])
    D.callout("The lesson", "No alert could have caught the first two bugs, because the system believed "
              "it was healthy. They had been there since the features were written "
              "(`docs/POSTMORTEM-001.md`).", "warn")


def limits(D):
    D.h1("9. Known Limits")
    for b in (
        "**Not highly available.** One machine, one gateway, one Redis, one GPU.",
        "**Audit logs are not kept permanently.** They live in container output, which rotates.",
        "**Alerts notify nobody.** They are tested and visible, but no receiver is connected.",
        "**The prompt guard is a list of patterns.** It stops common attacks, not inventive ones.",
        "**Nothing watches a pod after it starts.** Admission control ends at the door.",
        "**The secret-decryption helper is outside the signature policy.** It runs in Argo CD's namespace.",
        "**The AWS module is dormant.** It ran against a real account that has since been closed (ADR 0028).",
    ):
        D.bullet(b)
    D.p("`docs/FUTURE.md` explains what would close each gap and why it was left open.")


def running(D):
    D.h1("10. Running It")
    D.p("Requirements: Linux or WSL2, Docker with GPU access, an NVIDIA GPU, 16 GB of RAM and about 50 GB "
        "of disk. A fork needs its own keys first; `scripts/fork-setup.sh` creates them.")
    D.code("make tools       # install the pinned tools\n"
           "make doctor      # check the machine, including the GPU\n"
           "make up          # create the cluster\n"
           "make gpu-check   # a pod must see the GPU\n"
           "make gitops      # Argo CD, Kyverno, then everything else from Git\n"
           "make demo        # check every control against the live cluster\n"
           "make dashboards  # open Grafana")


def doc_map(D):
    D.h1("11. Where Everything Is Documented")
    D.table(["To learn about", "Read"], [
        ["Diagrams and trust boundaries", "`docs/ARCHITECTURE.md`"],
        ["Any single decision and its alternatives", "`docs/adr/`, 32 short records"],
        ["Threats, controls and gaps", "`docs/THREAT-MODEL.md`"],
        ["Service targets and measurements", "`docs/SLO.md`"],
        ["What to do when an alert fires", "`docs/RUNBOOK.md`"],
        ["The two bugs chaos testing found", "`docs/POSTMORTEM-001.md`"],
        ["Cost and the comparison with hosted models", "`docs/COST.md`"],
        ["Raw output behind the claims", "`docs/evidence/`"],
    ], widths=[3.0, 3.6])
    D.p("The engineering documents record how each milestone was built, including the dead ends:")
    D.table(["Milestone", "What it delivered"], [
        ["**M0** Foundations", "The toolchain, and a Kubernetes cluster whose pods can use the GPU"],
        ["**M1** Inference service", "vLLM and a streaming, OpenAI-compatible gateway"],
        ["**M2** Supply chain and CI/CD", "Scanned, signed images and keyless access to AWS"],
        ["**M3** Kubernetes, GitOps and policy", "Deployment from Git, and a cluster that enforces its own rules"],
        ["**M4** Platform and observability", "Tenants, budgets, the cache, dashboards and alerts"],
        ["**M5** Resilience and proof", "Load and chaos testing, the public demo, and the close-out audit"],
    ], widths=[2.6, 4.0])
