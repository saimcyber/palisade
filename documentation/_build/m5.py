# -*- coding: utf-8 -*-
"""Content for the M5 engineering document."""
from docx_kit import *  # noqa: F403
from m0 import dual, _steps, _qa  # reuse the shared rendering helpers

SECTIONS = [
    "cover", "what_it_was_for", "starting_point", "decisions",
    "what_was_built", "how_it_was_done", "deep_dive", "deviations",
    "tool_choices", "limitations", "mistakes", "explain", "glossary_and_next",
    "close_out_audit",
]

REBUILD_RESULT = (
    "**Passed from a clean rebuild.** `make down && make up && make gpu-check && make gitops` brought a "
    "brand-new cluster to all six Applications Synced + Healthy, with the gateway running at the digest "
    "that carries both chaos-day fixes and every alert rule present including the one chaos day itself "
    "found missing - `docs/evidence/m5/08-clean-rebuild.txt`. A separate `git clone` from GitHub into a "
    "directory with no relationship to the working copy then ran the gateway's full test suite (56 "
    "passed) and the environment doctor script (29 passed) with zero setup beyond what the repository "
    "itself declares - `docs/evidence/m5/09-fresh-clone.txt`. `make demo` then exercises every control "
    "against the live cluster with a pass/fail check per step, and `make tunnel` put the platform on a "
    "public URL - `docs/evidence/m5/10-public-tunnel.txt`."
)


# =============================================================================
def cover(D):
    d = D.d
    t = d.add_table(rows=1, cols=1)
    c = t.rows[0].cells[0]
    shade_cell(c, F_COVER); c.text = ""
    p = c.paragraphs[0]; no_space(p, 20, 2)
    r = p.add_run("PALISADE")
    r.bold = True; r.font.size = Pt(26); r.font.name = BODY_FONT; r.font.color.rgb = WHITE
    p2 = c.add_paragraph(); no_space(p2, 2, 2)
    r = p2.add_run("Engineering Log  ·  Milestone M5")
    r.font.size = Pt(17); r.font.name = BODY_FONT
    r.font.color.rgb = RGBColor(0xC9, 0xE6, 0xE9)
    p3 = c.add_paragraph(); no_space(p3, 4, 18)
    r = p3.add_run("Resilience and Proof: breaking it on purpose, and writing down what actually happened")
    r.italic = True; r.font.size = Pt(11); r.font.name = BODY_FONT
    r.font.color.rgb = RGBColor(0xA8, 0xD2, 0xD7)

    D.spacer(8)
    D.table(
        ["Field", "Detail"],
        [
            ["Milestone", "**M5 - Resilience, Proof and Storytelling**"],
            ["Goal", "Prove the platform performs under load, survives real failures, and can be "
                     "understood by a stranger without the person who built it in the room"],
            ["Result", "**Passed.** Chaos day found two real bugs and an observability gap; turning it "
                       "into a repeatable `make demo` found three more, including a Kyverno bypass. All "
                       "fixed, tested and verified live. The platform runs on a public URL behind a "
                       "capped demo tenant, opt-in, with its internals unreachable from the internet"],
            ["Rebuild", REBUILD_RESULT],
            ["Gateway", "Deliberate load shedding in front of vLLM (`InFlightLimiter`, ADR 0024); every "
                       "upstream failure mode found so far audited as a failure, never a false success; "
                       "alerted counters initialised at zero so their alerts can actually fire"],
            ["Edge", "Ingress narrowed from `/` to an allowlist (`/v1/*`, `/healthz`) before going "
                     "public; Cloudflare Quick Tunnel, operator-run and off by default (ADR 0026)"],
            ["Chaos day", "Six hypotheses written before any experiment ran, all tested for real against "
                          "the live cluster - kill vLLM mid-stream, stall Redis, lose Redis, a validly "
                          "signed image from the wrong workflow, an old but genuinely signed image, and "
                          "VRAM exhaustion"],
            ["New docs", "`docs/THREAT-MODEL.md`, `docs/SLO.md`, `docs/RUNBOOK.md`, `docs/COST.md`, "
                        "`docs/ARCHITECTURE.md`, `docs/POSTMORTEM-001.md`, ADRs 0024-0027"],
        ],
        widths=[1.35, 5.25],
    )

    D.h2("How this document is organised")
    D.p("Same structure as M0-M4, answering the same six standing questions.", color=SLATE, after=8)
    D.table(
        ["The question", "Where it is answered"],
        [
            ["**1. Everything that was done**", "§4 What was built and **§5 How it was done**"],
            ["**2. What was done differently**, and why", "**§7 Deviations** - a wrong hypothesis and a "
             "wrong first conclusion, both corrected in the open"],
            ["**3. How it was done**", "§5, plus **§6** - a VRAM test that measured the wrong thing twice"],
            ["**4. What the limitations are**", "**§9 Limitations**"],
            ["**5. Why this tool/approach over the alternatives**", "**§8 Tool choices**, ADRs 0024-0027"],
            ["**6. Plain language and technical, both**", "Throughout, as **IN PLAIN LANGUAGE** / "
             "**TECHNICALLY** pairs"],
        ],
        widths=[2.1, 4.5],
    )
    D.callout("The one thing to take away from M5",
              "The two most damaging bugs in this entire project were never caught by a test, an alert, "
              "or a code review - because nothing had ever actually broken the dependencies they depend "
              "on. Both were found by a single `kubectl delete pod` and a single `redis-cli CLIENT "
              "PAUSE`. An audit-logging platform's correctness claims are only as strong as the failure "
              "modes someone has actually gone looking for.", "ok")


# =============================================================================
def what_it_was_for(D):
    D.h1("1. What M5 Was For")
    D.h2("1.1  The goal, stated simply")
    dual(D,
         "M0-M4 built a working system. M5 is the part that actually gets it read by a hiring manager: "
         "proof it holds up under load, proof it survives real failures with a plan for what happens "
         "next, and documents that let a stranger understand what it does and does not do without asking "
         "the person who built it.",
         "Run a k6 saturation test to find the real breaking point, add deliberate load shedding so that "
         "breaking point fails gracefully instead of falling over, spend a chaos day deliberately "
         "breaking the live cluster and recording exactly what happens, and write the five documents a "
         "real production system is expected to have but almost no portfolio project does: a threat "
         "model, an SLO backed by measured numbers, a runbook, a cost analysis, and a blameless "
         "postmortem of a real failure.")
    D.h2("1.2  The acceptance test")
    D.table(
        ["Criterion (from the plan)", "How it was demonstrated", "Evidence"],
        [
            ["A stranger can understand the project without the builder in the room", "Five standalone "
             "documents, each answering one real operational question, cross-linked from the README "
             "above the fold", "`docs/*.md`"],
            ["`git clone && make up` reproduces the platform on a clean machine", "A real `git clone` from "
             "GitHub into a directory with no relationship to the working copy; full test suite and "
             "environment doctor both passed with zero extra setup", "`09-fresh-clone.txt`"],
            ["(supporting) The acceptance command passes from a clean rebuild, not an already-warm cluster",
             "`make down && make up && make gitops`: all six Applications Synced + Healthy, the correct "
             "gateway digest, all seven alert rules, a real end-to-end completion", "`08-clean-rebuild.txt`"],
            ["(supporting) Chaos day: break it deliberately, write down what actually happened",
             "Six hypotheses written first, all tested for real; two real bugs found, fixed and verified "
             "live; one hypothesis proven wrong in an informative way", "`docs/evidence/m5/`"],
        ],
        widths=[2.3, 3.2, 1.5],
        size=8.8,
    )
    D.callout("Why the hypotheses were written before the experiments",
              "A hypothesis adjusted after seeing the result isn't a hypothesis, it's a rationalisation. "
              "`docs/evidence/m5/chaos-hypotheses.md` was committed before the first `kubectl delete pod` "
              "ran, specifically so that being wrong - which happened, more than once - would show up on "
              "the page rather than get quietly smoothed into 'yes, as expected.'", "note")


# =============================================================================
def starting_point(D):
    D.h1("2. What Was True Going Into M5")
    D.table(
        ["Inherited from M4", "Consequence for M5"],
        [
            ["M4's open items: no Alertmanager receiver, `estimate_tokens` can under-reserve",
             "Neither was in scope for M5's own acceptance test; both are still open, now carried forward "
             "a second milestone rather than silently dropped"],
            ["vLLM's `--kv-cache-memory-bytes=512M` fix already in place from M1's GPU-in-k3d "
             "investigation", "The chaos day's VRAM experiment inherited this exact configuration - it "
             "turned out to matter more than expected, §6"],
            ["No load-shedding mechanism anywhere in the request path", "A fixed `max_in_flight_upstream_"
             "requests` ceiling had to be designed, built and tested from zero before the saturation test "
             "could show anything other than an unbounded queue"],
            ["Every exception handler in `upstream.py`/`chat.py` covered only the failure modes that had "
             "already been observed (`ConnectError`, `TimeoutException`, `HTTPStatusError`)",
             "Neither `httpx.RemoteProtocolError` nor any `redis.exceptions.RedisError` subtype had ever "
             "been triggered before - chaos day was the first time anything actually forced either "
             "dependency to fail mid-request, §4 and §6"],
        ],
        widths=[3.0, 3.6],
    )


# =============================================================================
def decisions(D):
    D.h1("3. Decisions, With the Decision Records")
    D.table(
        ["ADR", "Decision", "In one line, why"],
        [
            ["0024", "Load shedding via a plain in-process integer counter "
             "(`InFlightLimiter`), not `asyncio.Semaphore` or a Redis-backed limit",
             "Single-threaded cooperative asyncio has no race between check-then-increment with no "
             "`await` in between - a plain counter is correct and needs nothing else to fail"],
            ["0025", "k6 saturation test runs twice: in CI against a dependency-free Python stub "
             "upstream, and separately by hand against the real GPU for real numbers",
             "A self-hosted GitHub Actions runner on this public repo would let any fork's PR execute "
             "code on the machine holding this project's signing material - rejected outright"],
            ["0026", "The public demo is a Cloudflare Quick Tunnel, run by an operator on the host, in "
             "front of the Ingress - not an in-cluster Deployment, not a named tunnel",
             "Public exposure should be a deliberate, visible act, not desired state Argo CD re-creates; "
             "a Quick Tunnel has no account and no credential to leak or revoke"],
            ["0027", "Gateway readiness probes `/healthz`, not `/readyz`; `/readyz` stays as an "
             "operator's dependency check",
             "Every replica shares one vLLM and one Redis, so dependency-gated readiness removes them all "
             "at once - hiding the outage from the audit log, the metrics and the SLO alert"],
        ],
        widths=[0.5, 2.6, 3.5],
        size=9.2,
    )


# =============================================================================
def what_was_built(D):
    D.h1("4. What Was Built")
    D.h2("4.1  Load shedding, in front of vLLM")
    D.code(
        "every request, immediately before the call to vLLM:\n"
        "  limiter.try_acquire()  - plain int, no await between check and increment\n"
        "    True  -> proceed; limiter.release() in finally\n"
        "    False -> 503, palisade_load_shed_total += 1, the budget reservation is refunded\n"
        "                                                   (the upstream was never called)")
    D.h2("4.2  The two bugs chaos day actually found")
    D.table(
        ["Bug", "What was wrong", "Fix"],
        [
            ["`httpx.RemoteProtocolError` uncaught in the streaming path", "vLLM's connection closing "
             "mid-stream propagated past `relay()`'s own `except UpstreamError` clause (wrong exception "
             "type) - `status_code` never left its default `\"200\"`, so the audit log reported a "
             "truncated, failed stream as a success", "Caught explicitly in `upstream.py`, raised as "
             "`UpstreamError(502, ...)` - audit log now correctly reports `outcome=upstream_error, "
             "status=502`"],
            ["`redis.exceptions.RedisError` uncaught anywhere in the request handler", "A paused Redis "
             "outlasting the client's own ~5s socket timeout raised from the very first Redis call - "
             "Starlette's generic handler returned a bare `500` with **no audit line at all**, worse than "
             "the first bug since there was no record whatsoever", "`create_chat_completion` is now a "
             "thin wrapper catching `RedisError` and returning a clean, audited `503` "
             "(`outcome=redis_unavailable`)"],
        ],
        widths=[1.6, 2.8, 2.1],
        size=8.8,
    )
    D.h2("4.3  The documents")
    D.table(
        ["Document", "What it answers"],
        [
            ["`THREAT-MODEL.md`", "STRIDE mapped to real controls and real evidence files, plus an "
             "explicit \"not modeled\" section (prompt injection as defence-in-depth only, training-data "
             "poisoning and GPU side-channels out of scope)"],
            ["`SLO.md`", "SLIs and targets from measured numbers, an error-budget section distinguishing "
             "deliberate `429`/`503` from genuine `5xx`"],
            ["`RUNBOOK.md`", "One entry per alert that actually exists - no speculative entry for an "
             "alert nobody wrote"],
            ["`COST.md`", "Real AWS GPU-rental pricing against a real hosted-API price per token, worked "
             "out as cost-per-million-tokens on both sides after an early draft's unit-conversion error "
             "was caught and fixed"],
            ["`ARCHITECTURE.md`", "Three diagrams (system overview, Argo CD sync-wave ordering, request-"
             "path sequence) and a trust-boundaries table"],
            ["`POSTMORTEM-001.md`", "A blameless write-up of the two chaos-day bugs - what broke, why "
             "nothing caught it sooner, what changed as a result"],
        ],
        widths=[1.5, 5.1],
        size=9.0,
    )
    D.h2("4.4  The new alert chaos day found missing")
    D.p("The VRAM exhaustion experiment (§6) peaked at roughly 95% GPU memory used with no alert firing "
        "- the only GPU alert that existed, `PalisadeGPUSaturated`, watches compute utilisation, not "
        "memory. `PalisadeGPUMemoryPressure` (`>90%` for `5m`) closes that gap, with its own `promtool` "
        "test cases and a runbook entry carrying the WSL2/WDDM caveat §6 found.")
    D.h2("4.5  make demo - chaos day, made repeatable")
    dual(D,
         "One command walks through everything the platform claims to do, against the real cluster, and "
         "checks each claim: a real answer streamed from the GPU, bad requests refused, one customer "
         "running out of budget while another carries on, the cluster refusing to run untrusted software, "
         "the model server unable to reach the internet, and the model server killed mid-answer and "
         "recovering by itself. Running it the first time found three problems nothing else had.",
         "`scripts/demo.sh`, nine sections, each ending in a pass/fail assertion and a non-zero exit if "
         "any fail. Admission checks are server-side dry runs of the gateway's own live pod spec with only "
         "the image swapped, so nothing persistent is created; the chaos step deletes the vLLM pod during a "
         "stream and asserts both the client's error and the audit line. `DEMO_CHAOS=0` skips the slow "
         "model reload.")
    D.table(
        ["What the first run found", "Why nothing caught it before", "Fix"],
        [
            ["Kyverno admitted `palisade-gateway:latest`", "`verifyImages` runs in the mutating webhook "
             "and pins a verified tag to `:latest@sha256:...` before validation, so `!*:latest` no longer "
             "matched - only for this project's own signed images", "A second rule matching `!*:latest@*`"],
            ["A stream killed by vLLM's *graceful* shutdown was audited `ok`/200", "On SIGTERM vLLM sends "
             "an in-band `{\"error\": ...}` event and a clean `[DONE]` - no exception, so chaos day's "
             "`RemoteProtocolError` fix never ran", "Treat the in-band event as `UpstreamError(502)`"],
            ["`PalisadeTenantBudgetExhausted` never fired", "A labelled counter created on its first "
             "`.inc()` starts at 1, so `increase()` sees no change", "Create every alerted series at 0 on "
             "startup"],
        ],
        widths=[2.0, 2.8, 1.8],
        size=8.6,
    )
    D.h2("4.6  The public demo, and what it found first")
    dual(D,
         "The platform can now be put on a real public web address for anyone to try, using a free "
         "Cloudflare service that needs no account. Before turning it on, a check showed the front door "
         "was letting through far more than the API - including a page listing every customer's usage - "
         "so the front door was tightened first.",
         "`make tunnel` starts `cloudflared` as a Quick Tunnel against `localhost:8080` with `Host: "
         "palisade.local`, so the public path is exactly the Traefik Ingress. That Ingress routed `/`, "
         "exposing `/metrics`, `/docs`, `/openapi.json` and `/readyz` unauthenticated; it is now an "
         "allowlist of `/v1` and `/healthz`. Verified from the public side: TLS 1.3 at Cloudflare's edge, "
         "internals `404`, first streamed token at ~0.2s, `tenant-public` limited at exactly 10/min.")
    D.h2("4.7  An outage the platform could not see")
    dual(D,
         "The second time the demo ran, the gateway's numbers vanished from the monitoring system "
         "exactly while the model server was down - the moment they mattered most. The cause was a health "
         "check that took the gateway out of service whenever the model server was down, so nobody saw "
         "the failures it would otherwise have recorded. The gateway now stays in service and reports "
         "each failure itself.",
         "Readiness was `/readyz`, which checks vLLM and Redis. With vLLM restarting, the single gateway "
         "pod left its Service: callers got Traefik's anonymous `503 no available server`, and "
         "`up{job=\"palisade-gateway\"}` read `0` for the whole outage because Prometheus scrapes through "
         "that Service. Readiness now probes `/healthz` (ADR 0027); the request path already fails "
         "closed per request. The SLO alert was corrected with it - it counted load-shed `503`s as "
         "errors, contradicting `docs/SLO.md` - and now subtracts `palisade_load_shed_total`, with "
         "`promtool` cases proving shedding doesn't page and an unreachable upstream does. The final "
         "demo run asserts both: the gateway's own `503` during the kill, and an unbroken scrape target.")


# =============================================================================
def how_it_was_done(D):
    D.h1("5. How It Was Done")
    _steps(D, [
        ("Load shedding built and unit-tested before the saturation test ran",
         "`InFlightLimiter`'s plain try-acquire/release, wired into both the streaming and non-streaming "
         "paths immediately before the vLLM call, with the budget reservation refunded on every shed - "
         "tested against a saturated limiter, a freed slot letting the next request through, and the "
         "refund path, before a single k6 request hit a real GPU."),
        ("The saturation test run twice, for two different reasons",
         "In CI, against `tests/load/stub_upstream.py` - a dependency-free `http.server` stand-in for "
         "vLLM - because a self-hosted runner on a public repo is a real supply-chain risk this project "
         "already treats seriously (ADR 0025). By hand, against the real RTX 3050, for the numbers that "
         "actually matter: ramping 1 to 30 VUs over 45s, a mixed signal of real rate-limiting and real "
         "load-shedding that took a second look to describe honestly rather than paper over."),
        ("Chaos day run hypothesis-first, against the live cluster, nothing staged",
         "`docs/evidence/m5/chaos-hypotheses.md` written and committed before the first `kubectl delete "
         "pod`. Each of six experiments - kill vLLM mid-stream, stall Redis, lose Redis outright, a "
         "validly signed image from the wrong GitHub Actions workflow, an old but genuinely signed image, "
         "VRAM exhaustion - got its own prediction, its own real command against the real cluster, and "
         "its own evidence file with the raw transcript, not a summary of one."),
        ("Both real bugs fixed, tested, and then verified live a second time after deploying the fix",
         "Unit tests first (`test_upstream_disconnecting_mid_stream_is_a_handled_upstream_error`, "
         "`tests/test_redis_unavailable.py`), then the exact same chaos scenario re-run against the fixed "
         "code once it reached the real cluster - not trusting a green test suite alone to mean the fix "
         "actually works where it matters."),
        ("A second pass found three things the first pass at 'done' had gotten wrong",
         "The VRAM experiment's first write-up concluded vLLM ran in under 120MiB of additional VRAM - "
         "physically impossible for a 1.4GiB checkpoint plus a 512MiB KV-cache reservation, caught before "
         "it went further and corrected with a second, better measurement (§6). The README's status line "
         "claimed 'M5 complete' before the clean-rebuild pass or this document existed - walked back to "
         "an honest status table naming exactly what was and wasn't done yet. And a postmortem draft "
         "mis-cited which file actually carried a corrected claim, caught by checking the citation "
         "against the real file rather than trusting the first draft's memory of where it lived."),
        ("The clean rebuild and the fresh clone, run as two separate, deliberately different tests",
         "`make down && make up && make gitops` proves the chart and config reproduce the running state; "
         "a real `git clone` into an unrelated directory, with its own fresh virtualenv and its own "
         "dependency install, proves the repository itself - not just the cluster's live state - is "
         "complete. Neither test substitutes for the other."),
    ])
    D.h2("5.1  The commands that matter")
    D.code(
        "make down && make up && make gpu-check && make gitops   # clean rebuild, all 6 Apps Synced/Healthy\n"
        "git clone https://github.com/saimcyber/palisade.git /tmp/fresh && cd /tmp/fresh/services/gateway\n"
        "python3 -m venv ~/freshvenv && ~/freshvenv/bin/pip install -q -r requirements-dev.txt\n"
        "~/freshvenv/bin/python -m pytest -q                      # 56 passed, 1 skipped, fresh clone\n"
        "kubectl delete pod -n palisade -l app.kubernetes.io/name=vllm   # chaos experiment 1\n"
        "redis-cli CLIENT PAUSE 8000 ALL                                 # chaos experiment 2")


# =============================================================================
def deep_dive(D):
    D.h1("6. Deep Dive - a VRAM Test That Measured the Wrong Thing, Twice")
    dual(D,
         "A test tried to run the GPU out of memory on purpose, to see whether the platform would crash "
         "cleanly or messily. It never crashed at all - which looked at first like good news, until the "
         "numbers behind that result turned out not to add up, and the real explanation took two more "
         "attempts to actually pin down.",
         "A scratch Pod held an escalating amount of GPU memory (512MiB, then 2.3GiB, then 3.6GiB) with "
         "vLLM scaled to zero, then vLLM was scaled back to 1 to see whether it would fit. It did, every "
         "time - even with `nvidia-smi` reporting only 77MiB free on a 4096MiB card. The first "
         "conclusion - vLLM's real footprint must be far smaller than its ~2.6GiB steady-state figure - "
         "didn't survive a second look: a 1.40GiB checkpoint plus a fixed 512MiB KV-cache reservation "
         "cannot run in under 120MiB of additional dedicated VRAM. `nvidia-smi` was not accounting for "
         "everything using the card.")
    D.h2("What was tried, in order")
    D.table(
        ["Attempt", "Result"],
        [
            ["Escalate the competing allocation until vLLM's restart fails", "It never failed, even at "
             "the card's effective limit - the first, incomplete read: \"this configuration is just more "
             "resilient than expected\""],
            ["Check Windows' own GPU performance counters (`Get-Counter`) for a second memory pool "
             "`nvidia-smi` doesn't report", "Found one: \"Shared Usage\" (host RAM borrowed by the GPU "
             "driver) jumped roughly 2.2GiB at exactly the point Dedicated Usage maxed out"],
            ["Check whether vLLM's own working set moved to that slower pool, or something else did",
             "Decode latency with the competing allocation present (3383ms) vs. without it (3078ms) was "
             "roughly 10% different, not several times slower - if vLLM's actively-read weights had "
             "moved to host RAM, decode would have been far slower than that"],
            ["State the conclusion at the honesty level the evidence actually supports", "The mechanism "
             "is real (Windows backs GPU memory overflow with host RAM rather than failing the "
             "allocation) but *which* allocation moved is not something the available counters can prove "
             "- narrowed the write-up to what was actually measured rather than what seemed most likely"],
        ],
        widths=[2.8, 3.8],
        size=8.8,
    )
    D.p("The hypothesis itself predicted a hard crash (`torch.OutOfMemoryError`, a restart loop) - that "
        "specific prediction was wrong on this host, and plausibly right on a native Linux host, which "
        "was never available to test. The honest finding is narrower than either \"it crashes\" or \"it's "
        "resilient\": on this exact Windows/WSL2/WDDM stack, VRAM exhaustion degrades softly in a way "
        "that is a property of the host, not of this platform's own design - and should not be read as "
        "evidence this configuration tolerates running out of VRAM anywhere else.")
    D.callout("Lesson",
              "A number that doesn't add up is worth more than a conclusion that sounds right. The first "
              "write-up's \"vLLM only needed 120MiB more\" was the more interesting-sounding claim and "
              "the wrong one; the real explanation needed a tool `nvidia-smi` doesn't have "
              "(`Get-Counter`) and a second, independent check (the latency numbers) before it was safe "
              "to write down.", "warn")


# =============================================================================
def deviations(D):
    D.h1("7. Deviations From the Plan")
    D.table(
        ["Plan said", "What was done", "Why"],
        [
            ["Chaos day: \"exhaust VRAM\" implies a crash to recover from", "VRAM exhaustion never "
             "crashed anything on this host - the finding became *why* it didn't, not a recovery story",
             "The real mechanism (a WSL2/WDDM memory-overflow fallback) turned out to be more interesting "
             "and more honest than forcing a crash that this host's driver stack doesn't actually produce"],
            ["(implicit) a chaos finding, once written up, is finished", "The VRAM write-up was revised "
             "twice after its first version - once for a measurement that was physically impossible, "
             "once to narrow an attribution claim the counters couldn't actually support", "Publishing a "
             "wrong conclusion and never revisiting it would be worse than the original mistake"],
            ["(implicit) M5 is 'complete' once chaos day and the docs exist", "The README's status line "
             "briefly claimed exactly that, then was walked back to an explicit status table", "The "
             "plan's own definition of 'finished' - the acceptance command passing from a clean rebuild, "
             "plus the milestone document existing - hadn't actually been met yet at that point"],
            ["Cloudflare Tunnel demo (implicitly: point it at the gateway)", "The Ingress was narrowed "
             "from `/` to an allowlist first, and the tunnel runs on the host, opt-in, never in the "
             "cluster", "Tunnelling the Ingress as it stood would have published `/metrics`; and public "
             "exposure as GitOps desired state would be on whenever the cluster runs (ADR 0026)"],
            ["A short demo video", "A scripted, self-checking `make demo` that performs every step the "
             "video was meant to show, live; `docs/demo/palisade-demo.mp4` is typeset from the recorded output "
             "and timings of one run, with a synthetic narrator", "A script can "
             "be re-run and fails loudly when something regresses - it found three bugs on its first run, "
             "which a one-off recording never would have"],
            ["(not in plan) a stale, empty `observability/` directory from M0's original scaffold",
             "Removed; the real dashboards and alert rules have lived in `deploy/observability/` since "
             "M4 and nothing referenced the old path", "Found while bringing the README's repository "
             "layout up to date - dead scaffolding left over three milestones is worth deleting, not "
             "documenting around"],
        ],
        widths=[1.9, 2.3, 2.4],
        size=8.8,
    )


# =============================================================================
def tool_choices(D):
    D.h1("8. Tool Choices - and What Was Rejected")
    D.table(
        ["Chose", "Over", "Because"],
        [
            ["**A plain `int` counter**", "`asyncio.Semaphore`, or a Redis-backed limit",
             "Single-threaded cooperative asyncio has no race between a check and an increment with no "
             "`await` between them - anything heavier is complexity this specific concurrency model "
             "doesn't need (ADR 0024)"],
            ["**k6 in CI against a stub, real GPU runs by hand**", "A self-hosted GitHub Actions runner",
             "A fork's PR running arbitrary code on the machine holding this project's cosign signing "
             "material is a real supply-chain risk on a public repo, not a hypothetical one (ADR 0025)"],
            ["Writing every chaos hypothesis before running the experiment", "Running the experiment "
             "first and describing the result afterward", "A hypothesis adjusted after the fact isn't "
             "evidence of anything except what you already believed"],
            ["`oras copy -r` for copying a real signature between repositories", "The deprecated `cosign "
             "copy`", "`cosign copy` silently copied only the raw image manifests, not the actual "
             "Sigstore bundle referrers - confirmed by a `cosign verify` immediately failing; `oras`'s "
             "explicit referrers-aware copy carried the real signature correctly"],
            ["Windows' `Get-Counter` GPU adapter-memory counters", "Trusting `nvidia-smi` alone",
             "`nvidia-smi` only ever reports one of two memory pools the WDDM driver actually uses; the "
             "VRAM chaos finding (§6) does not exist without the second counter"],
            ["**Cloudflare Quick Tunnel**, host-run", "A named tunnel, `ngrok`, an in-cluster "
             "`cloudflared`, or a forwarded router port", "No account, no credential to store or rotate, "
             "a new hostname every start, and off unless someone turns it on (ADR 0026)"],
        ],
        widths=[1.9, 2.1, 2.6],
        size=8.8,
    )


# =============================================================================
def limitations(D):
    D.h1("9. Limitations")
    D.p("What this setup genuinely cannot do, stated plainly.")
    D.table(
        ["Limitation", "Why it exists / what would fix it"],
        [
            ["No GPU memory alert existed until chaos day found the gap",
             "`PalisadeGPUMemoryPressure` closes it now, but the fact it was missing for two whole "
             "milestones is itself a limitation of the review process that should have caught it sooner"],
            ["The VRAM chaos finding's mechanism is inferred, not directly observed",
             "Windows' GPU adapter-memory counters report the whole adapter, not a specific process - "
             "there is no counter available here that can prove *which* allocation moved to host RAM, "
             "only that something did"],
            ["The VRAM finding was never reproduced on native Linux",
             "No such host was available to this project; the soft-degradation behavior is plausibly "
             "specific to this host's WSL2/WDDM driver stack and should not be assumed to hold elsewhere"],
            ["Redis's own periodic snapshotting means a restart doesn't always reset tenant state",
             "Only a genuine Pod reschedule, not a same-Pod container restart, is guaranteed to produce "
             "an empty store - documented precisely in `redis-deployment.yaml` and M4's limitations table "
             "after chaos day found the original wording was imprecise"],
            ["Any valid key works through the public tunnel, not only the demo key",
             "Handing out only `tenant-public`'s key is a procedure, not a control. Enforcing it needs an "
             "edge rule (Cloudflare Access, or a Traefik middleware) that an account-less Quick Tunnel "
             "cannot carry"],
            ["The public URL is ephemeral and carries no uptime guarantee",
             "By design - a new hostname per start is what makes it safe to run without an account. "
             "Provisioning can exceed cloudflared's own 15s request timeout; `tunnel.sh` retries three "
             "times, then fails clearly"],
            ["Public reachability was only tested from this laptop's own network",
             "One of the two Cloudflare edge addresses is unreachable from that network specifically, "
             "which slowed some requests by ~20s. Isolated to the address, not the platform - but a "
             "second, unrelated network was never tested"],
        ],
        widths=[2.6, 4.0],
        size=9.0,
    )


# =============================================================================
def mistakes(D):
    D.h1("10. Mistakes and What They Taught")
    D.table(
        ["Mistake", "Lesson"],
        [
            ["Concluded vLLM ran in under 120MiB of additional VRAM from a single `nvidia-smi` reading",
             "A number that contradicts known physical facts (a 1.4GiB checkpoint, a 512MiB fixed "
             "reservation) is a sign the measurement is incomplete, not a sign the system is unusually "
             "efficient - check for a second data source before writing the surprising conclusion down"],
            ["An edit meant for the streaming handler landed in a different function first, since all "
             "three upstream-calling functions had near-identical exception-handling blocks",
             "Caught only by re-running the regression test and seeing the exact original failure symptom "
             "persist - a fix isn't verified by writing it, it's verified by the test that was supposed "
             "to fail actually passing afterward"],
            ["Restarted Prometheus once right after updating its ConfigMap and assumed the new alert "
             "rule would be there", "The kubelet's local ConfigMap cache can lag the API server's "
             "committed value even for a pod that didn't exist at update time - confirmed the file on "
             "disk was already correct while the loaded rule set was still stale; a second restart picked "
             "up the real content. Documented in `prometheus-config.yaml`'s own header for the next "
             "person who hits it"],
            ["Published the README's 'M5 complete' status line before the clean-rebuild pass or this "
             "document existed", "A status claim should point at evidence that already exists, not at "
             "work still in flight - walked back to an explicit table naming exactly what was done and "
             "what wasn't, which turned out to be more useful than the confident version anyway"],
            ["Fixed chaos day's mid-stream bug for the one shape it was seen in", "The same failure has a "
             "graceful variant that never raised. A chaos experiment run once is a sample; scripting it "
             "into `make demo` is what turned it into a test - and it found the variant on the first run"],
            ["The tunnel script's first version reported `https://api.trycloudflare.com` as the assigned "
             "URL", "Its regex matched the API endpoint inside an error message. A success check has to "
             "look for evidence of success, not for any string that resembles it"],
            ["Read a burst of requests spread over 60+ seconds as a broken rate limit", "Measured the "
             "requests' timing before blaming the code: the delay was a TCP connect to an unreachable "
             "edge address, and the limiter was correct. Isolate the variable before fixing anything"],
            ["Wired readiness to shared dependencies back in M1, and documented it as a safety feature",
             "It looked protective and was tested to return 503 - but with one shared vLLM it could only "
             "ever remove every replica at once. Ask what a probe failing actually changes for traffic, not "
             "just whether it fails correctly"],
            ["A runbook step used `curl` inside an image that has none", "Never ran it verbatim. Every "
             "command in a runbook gets executed exactly as written before it ships"],
        ],
        widths=[2.9, 3.7],
        size=9.0,
    )


# =============================================================================
def explain(D):
    D.h1("11. Design Rationale - Questions Answered")
    _qa(D, [
        ("Why write every chaos hypothesis down before running anything?",
         "Because a prediction written after the result is just a story that happens to match - the "
         "value of chaos testing is specifically in finding out where your mental model of the system "
         "is wrong, and that only shows up if the prediction is locked in first."),
        ("Why does a cache hit still bill the tenant, and why does load shedding refund the reservation?",
         "Both exist for the same reason in opposite directions: the platform's numbers have to reflect "
         "what actually happened. A cache hit is still real usage a customer would expect to see on a "
         "bill; a shed request never reached the GPU at all, so charging for it would be billing for work "
         "that was never done."),
        ("Why keep publishing a finding that turned out to be wrong, instead of just fixing it quietly?",
         "Because the wrong first conclusion and the process of finding out it was wrong are both real "
         "engineering content - a document that only shows the final, correct answer teaches a reader "
         "nothing about how to catch the same mistake themselves."),
        ("Why does the VRAM chaos finding hedge so much about what actually moved to host RAM?",
         "Because the honest answer is that the available tooling cannot fully prove it. Claiming more "
         "certainty than the evidence supports is a worse failure than admitting the limit of what was "
         "actually measured."),
        ("What would you change starting over?",
         "Check a surprising number against the physical facts it implies before writing the conclusion "
         "down, not after. 'vLLM uses almost no extra memory' should have been checked against 'a "
         "1.4GiB checkpoint has to go somewhere' in the same sitting it was first observed, not in a "
         "follow-up pass."),
    ])


# =============================================================================
def glossary_and_next(D):
    D.h1("12. Glossary - Terms Introduced in M5")
    D.table(
        ["Term", "Plain meaning"],
        [
            ["**Load shedding**", "Deliberately rejecting a request before it reaches an overloaded "
             "dependency, instead of letting it queue indefinitely or fail unpredictably"],
            ["**Chaos day / chaos testing**", "Deliberately breaking a live system on purpose, under "
             "controlled conditions, to find failure modes before an untested one finds you some other way"],
            ["**Blameless postmortem**", "A write-up of a real failure that focuses on the mechanism that "
             "allowed it, not on who wrote the original code"],
            ["**SLO / SLI**", "A Service Level Objective is the target; a Service Level Indicator is the "
             "measured number compared against it"],
            ["**Error budget**", "How much a system is allowed to fail against its SLO before that "
             "failure counts as a real incident rather than expected, deliberate behaviour (like a "
             "designed `429` or `503`)"],
            ["**WDDM**", "Windows Display Driver Model - the Windows graphics driver stack a WSL2 host's "
             "GPU access runs through, with its own memory-management behaviour distinct from native "
             "Linux's NVIDIA driver"],
            ["**OCI referrers**", "A standard way to attach extra artifacts (like a cosign signature) to "
             "an image in a registry, keyed to its exact digest"],
            ["**Quick Tunnel**", "A Cloudflare tunnel that needs no account: `cloudflared` dials out to "
             "Cloudflare and gets a random public hostname that forwards to a local port - no inbound "
             "port is ever opened"],
            ["**Mutating vs validating webhook**", "Kubernetes admission runs mutating webhooks (which "
             "may rewrite an object) before validating ones (which only accept or refuse) - why a "
             "validate rule can see a different image string than the one submitted"],
        ],
        widths=[1.7, 4.9],
        size=9.0,
    )
    D.h2("12.1  Open items")
    D.table(
        ["Item", "Action"],
        [
            ["Any key works through the public tunnel", "An edge rule restricting it to the demo key, if "
             "the tunnel ever moves to a named, account-backed one"],
            ["Audit lines are container stdout only", "A log pipeline (Loki or similar) so they outlive "
             "pod log rotation"],
            ["No Alertmanager receiver (carried from M4)", "Wire one once there's a real notification "
             "channel to use"],
            ["VRAM soft-degradation mechanism never confirmed on native Linux", "Would need a non-WSL2 "
             "host this project doesn't currently have access to"],
        ],
        widths=[2.6, 4.0],
        size=9.0,
    )
    D.spacer(4)
    D.callout("Where this ends",
              "Six milestones, each closed by an acceptance test from a clean rebuild: a GPU in a "
              "cluster, a model behind an authenticated gateway, a signed supply chain, a cluster that "
              "only runs what git and its signatures allow, tenants that are metered and watched, and "
              "now proof - a load test that found the real ceiling, a chaos day and a repeatable demo "
              "that found bugs nothing else caught, and a public URL a stranger can use. Everything "
              "claimed here is backed by a transcript in `docs/evidence/`.", "ok")


# =============================================================================
def close_out_audit(D):
    D.h1("13. Addendum - The Close-out Audit")
    D.p("Before the project was declared finished, every layer was audited again from scratch: the "
        "gateway code, the chart and policies, the Argo CD apps, all eight workflows, every Dockerfile "
        "and script, the observability stack, the docs, and the GitHub settings themselves. This "
        "section records what that audit found, what was changed, and what still stands as a known "
        "limit. Nothing here was smoothed out of the record. Several findings were bugs in work "
        "earlier milestones had called complete, and two of the incidents below were caused by the "
        "audit's own fixes.", color=SLATE)
    dual(D,
         "The project already passed every milestone test. The audit asked a harder question: if a "
         "careful reviewer went through it line by line, what would they find? It turned out to be "
         "quite a lot. The most serious was a way to give yourself unlimited free usage by asking for "
         "a negative number of words. All of it was fixed, tested, and re-proved on a freshly built "
         "cluster.",
         "Seven gateway defects (G1-G7), eleven platform and CI gaps (P1-P11) and five missing "
         "deliverables (D1-D5) were found by reading code, not by tests, because no existing test "
         "exercised them. Each gateway fix landed with a test that failed first. Then the fixes were "
         "replayed against the live cluster before and after deployment. The work produced five new "
         "ADRs (0028-0032).")

    D.h2("13.1 Gateway defects")
    D.table(
        ["#", "Finding", "Fix"],
        [
            ["G1", "`max_tokens` was never type- or range-checked. A negative value made the budget "
             "reservation negative, and on the streaming error path that reservation was kept, so one "
             "request permanently **credited** the tenant. Replayed live: one request took the budget "
             "counter to -999995. A string value raised a 500",
             "Rejected with an audited 400 unless it is a positive integer, then clamped to the ceiling "
             "(ADR 0032)"],
            ["G2", "`n` and `best_of` were passed through. One request could generate n completions "
             "while budgeting and shedding counted it as one. Replayed live: `n=3` returned three "
             "choices", "`n` forced to 1, `best_of` dropped"],
            ["G3", "An invalid JSON body, or valid JSON that is not an object, raised an unhandled 500, "
             "after the rate-limit slot was spent and with no audit line. Same bug class as "
             "POSTMORTEM-001", "Audited 400 with a counted metric"],
            ["G4", "PII redaction skipped the OpenAI multi-part content form "
             "(`content: [{type: text, ...}]`), which the threat model said was always redacted",
             "Each text part is redacted"],
            ["G5", "The cache key ignored `top_p`, `stop`, `seed`, penalties, `tools` and similar, so a "
             "tenant could be served a cached answer to a different request",
             "Key is the whole policy-applied body (minus stream flags) plus the tenant"],
            ["G6", "A streaming response cancelled before its first chunk could leak its limiter slot "
             "and reservation", "Settlement moved into the response object itself, with status 499 "
             "for client disconnects. Proven by a test that closes an un-iterated stream"],
            ["G7", "Dead `Timer` class; client `X-Request-ID` echoed and forwarded with no length or "
             "charset limit", "`Timer` removed; ID accepted only if short and `[A-Za-z0-9._-]`"],
        ],
        widths=[0.4, 3.6, 2.6],
        size=8.6,
    )

    D.h2("13.2 Platform, CI and supply-chain gaps")
    D.table(
        ["#", "Finding", "Change"],
        [
            ["P1", "`terraform` was red on main: the AWS account behind it no longer exists",
             "AWS became an opt-in module - see 13.4 (ADR 0028)"],
            ["P2", "Nothing under `deploy/` had CI, so chart, policy and Argo changes reached the cluster "
             "unchecked", "New `manifests` workflow: `helm lint --strict`, `kubeconform -strict` with "
             "CRD schemas, `kyverno test` against fixture pods, `kyverno apply` over the real chart, and "
             "a project-boundary check for every Argo CD Application"],
            ["P3", "Kyverno rules checked only `containers`, so an init container could run `:latest` "
             "or as a writable root", "Init containers covered by every rule, plus Pod Security "
             "Admission `restricted` enforced on both namespaces (ADR 0029)"],
            ["P4", "CI scanned one build and pushed a second, so the signed digest was never the "
             "scanned one", "The pushed digest itself is re-scanned before it is signed (ADR 0031)"],
            ["P5", "cosign, sops and syft were downloaded with no checksum check, and cosign is "
             "model-verify's own trust anchor", "Every download checked with `sha256sum -c` against "
             "upstream checksums"],
            ["P6", "redis, grafana, prometheus, kube-state-metrics and vLLM pinned by tag only",
             "All pinned `tag@sha256:`"],
            ["P7", "Seven pods that never call the Kubernetes API still had a service-account token "
             "mounted", "`automountServiceAccountToken: false` on those seven; kube-state-metrics, "
             "which does read the API, keeps its token"],
            ["P8", "Every Argo CD app ran in the unrestricted `default` project",
             "Two scoped AppProjects; `default` locked to nothing (ADR 0030)"],
            ["P9", "`gitops-up.sh` declared success at four Synced apps out of six",
             "Expected count derived from the files in `deploy/argocd/apps/`"],
            ["P10", "Nothing alerted if the gateway itself was down: the burn-rate rule needs gateway "
             "data to fire", "`PalisadeGatewayDown` alert, rule tests and a runbook entry"],
            ["P11", "`main` was unprotected (a force-push is what turned `terraform` red); Dependabot "
             "was off", "Ruleset blocking force-push and deletion; Dependabot alerts, security updates "
             "and a grouped `dependabot.yml`"],
        ],
        widths=[0.4, 3.2, 3.0],
        size=8.6,
    )
    D.p("The missing deliverables were the README screenshots, a stale status table in the project "
        "plan, a devlog that stopped at M3, the `FUTURE.md` the plan's scope rule names, and README "
        "references to test folders that held only placeholders. All five were fixed.", size=10)

    D.h2("13.3 What went wrong while shipping the fixes")
    D.p("These were not in the audit's findings list. They surfaced because the fixes were deployed "
        "and re-proved instead of only being unit-tested, which is the strongest argument for doing "
        "exactly that.", color=SLATE)
    D.table(
        ["Incident", "Cause", "Resolution"],
        [
            ["Every Grafana dashboard rendered blank", "Grafana 13's background installer tries to "
             "update bundled plugins at startup, fails on the read-only root filesystem, and leaves "
             "the Prometheus data source plugin unregistered",
             "`GF_PLUGINS_PREINSTALL_DISABLED` and `GF_PLUGINS_PLUGIN_ADMIN_ENABLED=false`, verified "
             "in a local container before it shipped"],
            ["vLLM crash-looped with `torch.OutOfMemoryError` while reporting VRAM free",
             "GPU memory under WSL2 is charged to the Windows `vmmemWSL` process's commit. With the "
             "system drive nearly full, the pagefile could not grow, so Windows commit ran out",
             "Page caches dropped and memory compacted inside the node before vLLM starts (scripted "
             "into `gitops-up.sh`); runbook section under PalisadeRestartLoop"],
            ["The first two attempts at the final clean rebuild were stopped because the host ran out "
             "of memory", "The same accounting, one step earlier. Streaming the vLLM image into the "
             "node filled the VM with page cache faster than Windows took it back, leaving about 1 GB "
             "of commit headroom. Releasing the cache once, after the pull, came too late",
             "`gitops-up.sh` now releases the cache continuously while the image streams. The next "
             "rebuild kept several GB of headroom through the same pull"],
            ["Dashboards read `No data` while Prometheus had every series", "Opening the four "
             "dashboards in a row got Grafana OOMKilled at its 256Mi limit, which it nearly fills at "
             "idle. `make demo` could not see it, because it queries Prometheus directly",
             "Limit raised to 512Mi and `GOMEMLIMIT` set, so Go's garbage collector works to a "
             "budget. The same load then peaked at 380Mi with no kills"],
            ["The first sync gave up and the gateway was never created", "vLLM's slow start "
             "outlasted the five sync retries the apps then allowed", "Unlimited retries with capped "
             "exponential backoff on every child app (ADR 0030)"],
            ["The prepulled vLLM image was not recognised under its new digest reference", "An image pulled by tag has "
             "no repo digest recorded, so containerd's CRI could not resolve the new `@sha256:` "
             "reference to it", "The prepull now pulls by digest"],
            ["The app-of-apps stopped syncing when the AppProjects went live", "The root app had no "
             "`destination.namespace`. Argo CD checks the field as written, so an empty string did not "
             "match the bootstrap project's only permitted namespace. Running workloads were "
             "untouched, but nothing could deploy",
             "`namespace: argocd` set explicitly, plus a CI check that compares every Application "
             "against its project. That check fails on the manifest as first pushed"],
            ["All four image builds failed the Trivy gate", "New HIGH CVEs were published between "
             "runs, not caused by any change in the images", "cosign bumped to the newest release. "
             "Where no fix exists, each CVE got an entry justified against the image itself "
             "(`locale -a`, no `sqlite3` shell, sops and cosign making no request of the affected "
             "kind). A local build re-gated before pushing"],
            ["A commit message claimed a binary was scanned clean when it had not been scanned at all",
             "Trivy's Go-binary analyzer skips files without the executable bit, and the test "
             "download never set it", "Rescanned with `chmod +x`; the false claim corrected in the "
             "next commit, since rewriting history on a protected branch is not an option"],
            ["A model-verify digest bump never ran", "The Job is an Argo CD Sync hook, and hooks are "
             "left out of the diff, so a hook-only change leaves the app Synced", "Kept deliberately, "
             "since the model bytes had not changed, and documented in the template, correcting a "
             "comment that claimed the opposite. A later bump was run with an explicit sync, which "
             "re-verified the model and left vLLM running"],
            ["The Kyverno denials panel read 0 after a real refusal", "The panel used `increase()`. A "
             "rule's counter does not exist until its first denial, so it appears already at 1, and "
             "`increase()` cannot see a step it has no earlier sample for", "The panel now charts the "
             "running total, so the first refusal shows"],
            ["A merged SOPS plugin digest was not running", "Argo CD's own repo-server comes from the "
             "Terraform bootstrap, so Argo CD does not deploy it and all apps still read Synced",
             "`make gitops` re-run, which rolled it; the runbook now says so"],
        ],
        widths=[1.7, 2.6, 2.3],
        size=8.4,
    )
    D.callout("Lesson",
              "A scanner reporting nothing is not the same as a scanner reporting clean. Before "
              "trusting a zero, check the tool actually looked: here, one `ls -l` would have shown "
              "the missing executable bit. The same applies to every gate in this project. A Kyverno "
              "test passing proves nothing until a fixture that must fail does fail, which is why "
              "`tests/policy/` contains seven pods built to be refused.")

    D.h2("13.4 AWS: built, verified, then made opt-in")
    dual(D,
         "The AWS part proved that the build pipeline can reach a cloud account without any stored "
         "password. It worked and was recorded. Later the account was closed, and paying to keep it "
         "open would prove nothing new, so it is now an optional plug-in. It stays switched off until "
         "someone connects their own account.",
         "No account ID is committed any more. The Terraform backends are partial "
         "(`backend.hcl.example`), the account and OIDC subject prefix are required inputs "
         "(`terraform.tfvars.example`), and both workflow jobs are gated on `vars.AWS_ENABLED`, so on "
         "this repository they show as skipped rather than failed. Enabling it takes a billing alarm, "
         "a manual bootstrap, four repository variables and a push. "
         "`infra/terraform/aws/README.md` documents that, and ADR 0028 records the decision. The "
         "ADR 0009 evidence is unchanged: it did run.")

    D.h2("13.5 Limits that still stand")
    D.bullet("**Accepted-risk CVEs with no fix yet.** sops v3.13.3 and cosign v3.1.7 are the newest "
             "releases and are still built with Go toolchains that carry known net/http findings. "
             "Several Debian packages have no fixed version. Each entry is justified against how the "
             "image uses the code, and each file says when to remove it.", size=10)
    D.bullet("**Hook-only changes do not sync** (13.3). A new verifier runs at the next real sync, or "
             "on `argocd app sync palisade`.", size=10)
    D.bullet("**WSL2 commit headroom is tied to free space on the system drive.** The reclaim step "
             "makes vLLM's start reliable, but it cannot create memory Windows does not have.", size=10)
    D.bullet("**A 16 GB machine is the floor, not a comfortable fit.** The full stack runs, but the "
             "image pull and vLLM's start both need the reclaim step above.", size=10)
    D.bullet("**Dependency updates are proposed, not applied.** Dependabot opens grouped pull "
             "requests. Merging them is a reviewed human decision, and each one re-runs the gates.",
             size=10)
    D.bullet("**Local tool installs are version-pinned but not checksum-verified.** "
             "`install-tools.sh` sets up a developer machine. Everything that ships is checksum-verified.",
             size=10)

    D.h2("13.6 Final verification")
    dual(D,
         "With the audit's fixes in place, the whole platform was deleted and rebuilt from nothing, and "
         "every check was run again on the result. The attack that used to give a customer free usage "
         "is now refused, and the platform still recovers on its own when its main part is deleted.",
         "The cluster was rebuilt with `make down`, `make up`, `make gpu-check` and `make gitops`. "
         "The images built from this repository are built, scanned and signed by CI, and Kyverno checks "
         "that signature for the workloads it admits. The SOPS plugin is the exception: it starts "
         "with Argo CD, before the policies exist, and relies on its pinned digest. The checks below "
         "ran against that cluster. Four routine image digest bumps, the Grafana memory limit and the "
         "denials panel in 13.3 came after the rebuild and were verified on the running cluster.")
    D.table(
        ["Check", "Result", "Evidence (docs/evidence/m5/)"],
        [
            ["Clean rebuild", "All six Applications Synced and Healthy; vLLM ready on its first start",
             "`12-close-out-clean-rebuild.txt`"],
            ["`make demo`", "Every check passed, including vLLM deleted mid-response and recovering",
             "`12-close-out-make-demo.txt`"],
            ["Negative `max_tokens` replay", "Before: accepted, budget moved to -999995. After: 400, "
             "budget unchanged", "`12-close-out-request-validation.txt`"],
            ["Two-tenant load test", "Tenant A 100% served, p95 1.39 s against a 2 s target; tenant B "
             "stopped at its budget", "`12-close-out-load-tests.txt`"],
            ["Saturation load test", "No unlabelled errors in 16,071 requests; served p95 888 ms "
             "against a 1 s target", "`12-close-out-load-tests.txt`"],
            ["Argo CD project boundaries", "Three out-of-bounds Applications, all refused",
             "`12-close-out-appproject-refusal.txt`"],
            ["Pod Security `restricted`", "Every running pod in `palisade` complies",
             "`12-close-out-pod-security.txt`"],
            ["Fresh clone from GitHub", "101 unit tests pass; `make doctor` reports no failures",
             "`12-close-out-fresh-clone.txt`"],
        ],
        widths=[1.7, 3.0, 1.9],
        size=8.6,
    )
    D.p("Served latency under saturation was higher than in the earlier baseline (p95 888 ms against "
        "717 ms) while staying inside the target. Each run is a single sample of a few dozen served "
        "requests on a laptop GPU shared with the desktop, so the difference is recorded here rather "
        "than explained.", size=10)
    D.p("During the rebuild Kyverno also refused genuine images three times (`model-verify` twice, "
        "`gpu-exporter` once), because fetching their signatures from the registry timed out. That is "
        "the intended behaviour: when a signature cannot be checked, the image does not run. Later "
        "retries verified and admitted both.",
        size=10)

    D.h2("13.7 A last read of every document")
    dual(D,
         "After the final checks passed, every document was read against the code once more, as a "
         "stranger would read it. Nothing in the running system was wrong, but several sentences "
         "about it were, and the instructions for running your own copy would not have worked.",
         "Doubtful claims were checked against the manifest, metric or log line behind them, and "
         "every command added to the runbook was run as written. Milestone sections that record a past state were left "
         "alone, with notes added where a limit has since been closed.")
    D.table(
        ["What was wrong", "What changed"],
        [
            ["The threat model said every first-party image is signature-checked at admission. "
             "`sops-cmp` runs in `argocd`, which that policy does not cover",
             "Stated as a gap. The image is pinned by digest and signed, but the cluster does not "
             "check the signature"],
            ["The runbook pointed to Redis checks that did not exist, and to a panel label the metric "
             "does not carry",
             "Real commands, each executed on the live cluster"],
            ["The SLO's time-to-first-token row said 'see below' with nothing below",
             "Measured: p50 59 ms and p95 85 ms over 40 streams, one at a time, with "
             "`tests/load/ttft.py`"],
            ["The fork instructions left out the Grafana secret and the tenant keys",
             "`scripts/fork-setup.sh` does all of it, and was tested in a throwaway clone"],
            ["M1 and M2 pointed readers to the wrong section for deviations, and the plan said each "
             "exclusion had its own ADR", "Pointers corrected; the plan now says the reasons are recorded in "
             "its own table"],
            ["Dependabot proposed Python 3.15, where three pinned packages do not build",
             "The gates refused it, as they should. Python is now held at 3.12 and still receives "
             "every new digest"],
            ["`make cuda-check`, M1's acceptance test, could no longer run: its image was tagged "
             "`:latest`, which the admission policy added in M3 refuses. CI judged only `deploy/`, so "
             "nothing noticed",
             "The image carries its CUDA version as the tag and the check passes on the live cluster. The "
             "`manifests` workflow now runs `k8s/` through the same policies"],
        ],
        widths=[3.3, 3.3], size=9.0,
    )
