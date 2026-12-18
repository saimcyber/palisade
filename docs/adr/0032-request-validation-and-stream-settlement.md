# 32. Validate the request before reserving budget; settle every stream exactly once

- **Status:** Accepted. Extends ADR 0006 (server-side request policy) and
  ADR 0024 (load shedding).

## Context

The close-out audit read the gateway's request path against the claims
the docs make for it, and found that four of them did not hold for
inputs a client controls.

| # | Input | What happened |
| --- | --- | --- |
| 1 | `max_tokens: -1000000` on a streaming request | The budget reservation is `prompt + max_tokens`, so it was *negative*. vLLM refused the request with a 400, and the streaming path keeps a reservation once upstream has been called, so the tenant's spend counter was permanently *credited*. One request took the counter to `-999995`, confirmed with a probe against the real handler. |
| 2 | `max_tokens: "lots"` | `min(int, str)` raised `TypeError`: a `500`, after the rate-limit slot was spent, with no audit line and no metric. |
| 3 | `n: 8` or `best_of: 8` | One request generated up to eight completions while reserving, rate-limiting and load-shedding as one. |
| 4 | A body that is not JSON, or is JSON but not an object | An unhandled `500`, again unaudited and uncounted: the same failure class as POSTMORTEM-001. |
| 5 | OpenAI multi-part content (`content: [{"type":"text","text":...}]`) | The injection check read it, but PII redaction only handled a plain string, so an email address in a text part reached the model and the logs. `THREAT-MODEL.md` said PII was always redacted. |
| 6 | Two requests differing only in `top_p`, `stop`, `seed`, `tools`, ... | The cache key was an allowlist of fields, so the second request could be served the first request's answer. |
| 7 | A client that disconnects mid-stream | The settlement (limiter release, usage reconcile, audit line) ran in a generator `finally` that cancellation could interrupt, so a slot or an audit line could be lost. |

## Decision

**1. Validate before anything is reserved.** A new `validate_request()` in
`policy.py` runs straight after the body is parsed and before the guard,
the policy or the budget:

- the body must be a JSON object, and `messages` a non-empty list of
  objects;
- `max_tokens` must be absent, `null`, or a positive integer. A `bool`
  is refused even though Python treats it as an `int`.

Any failure gets `400 {"error": "invalid_request", "detail": ...}`, an
audit line with outcome `invalid_request`, and a count in
`palisade_http_requests_total`. Upstream is never called and nothing is
reserved.

**2. Pin what multiplies cost.** `apply_policy` sets `n = 1` and drops
`best_of`. A tenant who needs several completions sends several requests,
and each one is budgeted, rate-limited and shed on its own.

**3. Redact every text part.** Guard and redaction share one
`_text_parts()` reader, so the check and the redaction always look at
the same text. Parts that are not text pass through unchanged, copied on
write so the caller's object is never mutated.

**4. Key the cache on the whole request.** The key is a SHA-256 over the
tenant and the policy-applied body, minus only the fields that change how
the answer is *delivered*, not what it says (`stream`, `stream_options`).
A field added to the API later is in the key by default; leaving it out
has to be decided on purpose.

**5. Settle each stream exactly once.** `_StreamSettlement` is called from
the relay generator's `finally` and from the response's own `__call__`
`finally`, whichever comes first. The second call does nothing. The
awaits inside it are shielded from cancellation, and a stream that never
reached upstream gets its whole reservation refunded. A client that hangs
up is recorded as status `499` with outcome `client_disconnected`. That
is nginx's convention, and it keeps client aborts separate from server
errors in the SLO.

**6. Smaller items.** A client's `X-Request-ID` is echoed only if it is at
most 128 characters of `[A-Za-z0-9._-]`, since it goes into logs and the
upstream call; otherwise a fresh ID is issued. The unused `Timer` class
was removed.

## Proof

Every item has a test written first and run against the unchanged code:
35 of the new tests failed there and pass after the change
(`tests/test_request_validation.py`, `tests/test_stream_lifecycle.py`,
and additions to `test_guard.py` and `test_cache.py`). The stream tests
drive the raw ASGI app with a `send` that raises, which is what a client
hanging up looks like to the server, under both ASGI spec 2.0 and 2.4.
The suite is 101 passed, 1 skipped (the GPU integration test). The same
inputs were then replayed with curl against the rebuilt cluster
(`docs/evidence/m5/12-close-out-*`).

## Rejected

- **Clamp a bad `max_tokens` instead of refusing it.** Silently changing
  a request hides a client bug, and a negative value is never a
  reasonable thing to send. The ceiling still clamps large *valid* values,
  as ADR 0006 decided.
- **Validate with a Pydantic model of the whole OpenAI schema.** That
  would refuse fields the gateway does not care about and would need
  updating every time the API grows. The gateway checks exactly the
  fields its own controls depend on and forwards the rest.
- **Charge `n` times the reservation instead of pinning `n`.** That would
  keep the feature, but load shedding counts requests rather than
  completions, so one request could still take several slots' worth of
  GPU time.
- **A `BackgroundTask` for stream cleanup.** In Starlette 1.7, when the
  server reports a disconnect as an exception (ASGI spec 2.4 and later),
  `StreamingResponse` raises `ClientDisconnect` before it reaches the
  background task, so the task never runs in exactly the case that needed
  fixing. A `finally` in `__call__` runs on every path.

## Consequences

- The budget is now a lower bound the client cannot lower. Spend can only
  go up, by at most the reserved amount per request.
- `n > 1` is unsupported. The README says so.
- An unchanged request that differs only in `stream` still hits the cache,
  as before. Any other difference misses it.
