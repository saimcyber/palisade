"""The gateway's actual purpose: /v1/models and /v1/chat/completions.

Kept OpenAI-compatible on purpose (docs/adr/0004-openai-compatible-api.md) -
an existing client library or eval harness should be able to point at this
gateway by changing only a base URL and an API key.

Every request that reaches the upstream has already passed, in order: rate
limit -> request validation -> input guard -> budget reservation -> cache
lookup. Each is cheaper than the one after it (docs/adr/0021), so the
expensive resource - the GPU - is protected by a series of progressively
more expensive filters.
"""

from __future__ import annotations

import json
import logging
import time
from contextlib import aclosing

import anyio
import redis.exceptions
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.types import Receive, Scope, Send

from ..auth import authenticate
from ..guard import PromptRejected, apply_guard
from ..loadshed import InFlightLimiter
from ..observability import (
    budget_rejected_total,
    cache_tokens_saved_total,
    http_request_duration_seconds,
    http_requests_total,
    load_shed_total,
    log_event,
    rate_limited_total,
    redis_errors_total,
    request_id_var,
    tenant_budget_remaining,
    tenant_tokens_total,
    tokens_total,
    upstream_in_flight,
)
from ..policy import InvalidRequest, apply_policy, estimate_tokens, validate_request
from ..tenancy import Tenant, TenantStore
from ..upstream import (
    UpstreamError,
    chat_completion,
    list_models,
    stream_chat_completion,
)

router = APIRouter()
logger = logging.getLogger("palisade.chat")

CHAT_ROUTE = "/v1/chat/completions"

# nginx's convention for "the client closed the connection before the
# response finished". Not a 5xx, so the SLO burn-rate rule (which counts
# 5xx only) correctly treats a caller hanging up as the caller's choice.
CLIENT_CLOSED_REQUEST = 499


def _usage_total(usage: dict) -> int:
    return int(usage.get("prompt_tokens", 0)) + int(usage.get("completion_tokens", 0))


def _record_usage(tenant: Tenant, usage: dict, *, generated: bool) -> None:
    """Records a response's usage against the tenant (always) and, only
    when `generated` is true, against the platform-wide GPU-work counter
    too - a cache hit bills the tenant (ADR 0021) but did no GPU work, so
    it must not inflate the GPU dashboard's tokens/sec panel."""
    tenant_tokens_total.labels(tenant=tenant.name, direction="prompt").inc(
        usage.get("prompt_tokens", 0)
    )
    tenant_tokens_total.labels(tenant=tenant.name, direction="completion").inc(
        usage.get("completion_tokens", 0)
    )
    if generated:
        tokens_total.labels(direction="prompt").inc(usage.get("prompt_tokens", 0))
        tokens_total.labels(direction="completion").inc(
            usage.get("completion_tokens", 0)
        )
    else:
        cache_tokens_saved_total.inc(_usage_total(usage))


async def _refresh_budget_gauge(tenant_store: TenantStore, tenant: Tenant) -> None:
    used = await tenant_store.budget_used(tenant)
    tenant_budget_remaining.labels(tenant=tenant.name).set(
        max(tenant.token_budget - used, 0)
    )


def _audit(
    tenant: Tenant,
    *,
    outcome: str,
    status: int,
    start: float,
    usage: dict | None = None,
    cache_hit: bool = False,
) -> None:
    """The one structured audit line per request the plan calls for -
    tenant and outcome, never prompt content. Emitted at every terminal
    point (rejections included), not just on a successful request."""
    usage = usage or {}
    log_event(
        logger,
        "chat_completion_settled",
        tenant=tenant.name,
        outcome=outcome,
        status=status,
        cache_hit=cache_hit,
        prompt_tokens=usage.get("prompt_tokens", 0),
        completion_tokens=usage.get("completion_tokens", 0),
        duration_ms=round((time.monotonic() - start) * 1000, 1),
    )


def _count(status: int, start: float) -> None:
    http_requests_total.labels(
        route=CHAT_ROUTE, method="POST", status=str(status)
    ).inc()
    http_request_duration_seconds.labels(route=CHAT_ROUTE, method="POST").observe(
        time.monotonic() - start
    )


def _reject(
    tenant: Tenant,
    start: float,
    *,
    status: int,
    outcome: str,
    content: dict,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Every refusal goes through here, so none of them can skip the
    metric or the audit line - the property POSTMORTEM-001 was about."""
    _count(status, start)
    _audit(tenant, outcome=outcome, status=status, start=start)
    return JSONResponse(status_code=status, content=content, headers=headers)


def _shed(tenant: Tenant, start: float) -> JSONResponse:
    """The 503 a request gets when too many are already in flight to
    vLLM (ADR 0024) - distinct from every other rejection in this file
    because nothing about the request itself was wrong; capacity was."""
    load_shed_total.inc()
    return _reject(
        tenant,
        start,
        status=503,
        outcome="load_shed",
        content={"error": "upstream_saturated"},
        headers={"Retry-After": "2"},
    )


class _StreamSettlement:
    """Everything a streaming request owes once it ends - the in-flight
    slot, the budget reservation, the metric and the audit line - settled
    exactly once, whichever way it ends.

    Found by the close-out audit: these used to be released only in the
    relay generator's own `finally`. A client that hung up before the
    generator's first iteration meant that `finally` never ran, so the
    load-shedding slot leaked for the life of the process (`limit` such
    disconnects and every later streaming request is shed). A hang-up
    mid-stream ran the `finally` under cancellation, where its first
    `await` re-raised and skipped the audit line. Now both the generator
    and the response object call settle(); the first call wins, and its
    awaits are shielded from cancellation.
    """

    def __init__(
        self,
        tenant_store: TenantStore,
        tenant: Tenant,
        limiter: InFlightLimiter,
        reservation: int,
        start: float,
    ) -> None:
        self._tenant_store = tenant_store
        self._tenant = tenant
        self._limiter = limiter
        self._reservation = reservation
        self._start = start
        self._settled = False
        # Set by the relay generator the moment it starts. Until then the
        # upstream has not been called, so nothing was generated and the
        # whole reservation can be refunded.
        self.started = False

    async def settle(
        self, *, status: int, outcome: str, usage: dict | None = None
    ) -> None:
        if self._settled:
            return
        self._settled = True
        self._limiter.release()
        upstream_in_flight.set(self._limiter.in_flight)
        with anyio.CancelScope(shield=True):
            try:
                if usage:
                    await self._tenant_store.adjust_budget(
                        self._tenant, _usage_total(usage) - self._reservation
                    )
                    _record_usage(self._tenant, usage, generated=True)
                    await _refresh_budget_gauge(self._tenant_store, self._tenant)
                elif not self.started:
                    await self._tenant_store.adjust_budget(
                        self._tenant, -self._reservation
                    )
                    await _refresh_budget_gauge(self._tenant_store, self._tenant)
                # else: the stream started but no usage came back (an error,
                # or a hang-up before the final chunk). Keep the full
                # reservation rather than refund it - the upstream may
                # already have generated tokens nobody counted.
            except redis.exceptions.RedisError:
                # The response has already started by now - there is no
                # status code left to change. Counted so it's visible; the
                # reservation simply isn't reconciled this one time.
                redis_errors_total.inc()
        _count(status, self._start)
        _audit(
            self._tenant, outcome=outcome, status=status, start=self._start, usage=usage
        )


class _SettledStreamingResponse(StreamingResponse):
    """A StreamingResponse that settles its request even when the body
    iterator never ran to its own `finally` - see _StreamSettlement."""

    def __init__(self, content, settlement: _StreamSettlement, **kwargs) -> None:
        super().__init__(content, **kwargs)
        self._settlement = settlement

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                # Close the generator deterministically, here, so its own
                # `finally` (which knows the real outcome and usage) runs
                # now rather than whenever the garbage collector gets to it.
                aclose = getattr(self.body_iterator, "aclose", None)
                if aclose is not None:
                    await aclose()
                await self._settlement.settle(
                    status=CLIENT_CLOSED_REQUEST, outcome="client_disconnected"
                )


@router.get("/v1/models")
async def get_models(request: Request, tenant: Tenant = Depends(authenticate)) -> dict:
    client = request.app.state.http_client
    start = time.monotonic()
    try:
        data = await list_models(client, request_id_var.get())
        http_requests_total.labels(route="/v1/models", method="GET", status="200").inc()
        return data
    except UpstreamError as exc:
        http_requests_total.labels(
            route="/v1/models", method="GET", status=str(exc.status_code)
        ).inc()
        return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})
    finally:
        http_request_duration_seconds.labels(route="/v1/models", method="GET").observe(
            time.monotonic() - start
        )


@router.post(CHAT_ROUTE, response_model=None)
async def create_chat_completion(
    request: Request, tenant: Tenant = Depends(authenticate)
) -> StreamingResponse | JSONResponse:
    """Thin wrapper: every Redis call below this point (`tenant_store`,
    `response_cache`) can raise `redis.exceptions.RedisError` if Redis
    stalls or disconnects mid-request - found live during M5's chaos
    day (`docs/evidence/m5/03-*`), where a paused Redis produced an
    uncaught `TimeoutError` and a bare 500 with no audit line and no
    metric. One catch here, rather than wrapping every call site below,
    because the correct response is identical no matter which Redis
    call failed: 503, audited, counted."""
    start = time.monotonic()
    try:
        return await _create_chat_completion(request, tenant, start)
    except redis.exceptions.RedisError:
        redis_errors_total.inc()
        return _reject(
            tenant,
            start,
            status=503,
            outcome="redis_unavailable",
            content={"error": "redis_unavailable"},
        )


async def _read_body(request: Request) -> dict:
    try:
        raw = await request.json()
    except (
        ValueError
    ) as exc:  # JSONDecodeError and UnicodeDecodeError are both ValueErrors
        raise InvalidRequest("request body is not valid JSON") from exc
    return validate_request(raw)


async def _create_chat_completion(
    request: Request, tenant: Tenant, start: float
) -> StreamingResponse | JSONResponse:
    client = request.app.state.http_client
    tenant_store = request.app.state.tenant_store
    response_cache = request.app.state.response_cache
    request_id = request_id_var.get()

    if not await tenant_store.check_rate_limit(tenant):
        rate_limited_total.labels(tenant=tenant.name).inc()
        return _reject(
            tenant,
            start,
            status=429,
            outcome="rate_limited",
            content={"error": "rate_limited"},
            headers={"Retry-After": "1"},
        )

    try:
        body = await _read_body(request)
    except InvalidRequest as exc:
        return _reject(
            tenant,
            start,
            status=400,
            outcome="invalid_request",
            content={"error": "invalid_request", "detail": exc.detail},
        )

    try:
        body = apply_guard(body)
    except PromptRejected as exc:
        return _reject(
            tenant, start, status=400, outcome=exc.reason, content={"error": exc.reason}
        )

    body = apply_policy(body)
    reservation = estimate_tokens(body)

    if not await tenant_store.reserve_budget(tenant, reservation):
        budget_rejected_total.labels(tenant=tenant.name).inc()
        await _refresh_budget_gauge(tenant_store, tenant)
        return _reject(
            tenant,
            start,
            status=429,
            outcome="budget_exhausted",
            content={"error": "budget_exhausted"},
        )

    await _refresh_budget_gauge(tenant_store, tenant)

    log_event(
        logger,
        "chat_completion_request",
        tenant=tenant.name,
        stream=bool(body.get("stream")),
        max_tokens=body.get("max_tokens"),
    )

    limiter = request.app.state.in_flight_limiter

    if body.get("stream"):
        if not limiter.try_acquire():
            await tenant_store.adjust_budget(tenant, -reservation)
            await _refresh_budget_gauge(tenant_store, tenant)
            return _shed(tenant, start)
        upstream_in_flight.set(limiter.in_flight)
        settlement = _StreamSettlement(
            tenant_store, tenant, limiter, reservation, start
        )

        async def relay():
            settlement.started = True
            status = 200
            usage: dict | None = None
            completed = False
            try:
                async with aclosing(
                    stream_chat_completion(client, body, start, request_id)
                ) as chunks:
                    async for chunk, maybe_usage in chunks:
                        if maybe_usage:
                            usage = maybe_usage
                        yield chunk
                completed = True
            except UpstreamError as exc:
                status = exc.status_code
                completed = True
                # json.dumps, not an f-string: exc.detail can carry vLLM's own
                # JSON error body (the non-200 path), and interpolating that
                # unescaped produced an event no client could parse.
                yield f"data: {json.dumps({'error': exc.detail})}\n\n".encode()
            finally:
                if status != 200:
                    outcome = "upstream_error"
                elif completed:
                    outcome = "ok"
                else:
                    outcome, status = "client_disconnected", CLIENT_CLOSED_REQUEST
                await settlement.settle(status=status, outcome=outcome, usage=usage)

        return _SettledStreamingResponse(
            relay(), settlement, media_type="text/event-stream"
        )

    cached = await response_cache.get(tenant.key_hash, body)
    if cached is not None:
        usage = cached.get("usage") or {}
        await tenant_store.adjust_budget(tenant, _usage_total(usage) - reservation)
        _record_usage(tenant, usage, generated=False)
        await _refresh_budget_gauge(tenant_store, tenant)
        _count(200, start)
        _audit(
            tenant, outcome="ok", status=200, start=start, usage=usage, cache_hit=True
        )
        return JSONResponse(content=cached)

    if not limiter.try_acquire():
        await tenant_store.adjust_budget(tenant, -reservation)
        await _refresh_budget_gauge(tenant_store, tenant)
        return _shed(tenant, start)
    upstream_in_flight.set(limiter.in_flight)
    try:
        data = await chat_completion(client, body, request_id)
    except UpstreamError as exc:
        await tenant_store.adjust_budget(tenant, -reservation)
        await _refresh_budget_gauge(tenant_store, tenant)
        return _reject(
            tenant,
            start,
            status=exc.status_code,
            outcome="upstream_error",
            content={"error": exc.detail},
        )
    finally:
        limiter.release()
        upstream_in_flight.set(limiter.in_flight)

    usage = data.get("usage") or {}
    await tenant_store.adjust_budget(tenant, _usage_total(usage) - reservation)
    _record_usage(tenant, usage, generated=True)
    await _refresh_budget_gauge(tenant_store, tenant)
    await response_cache.set(tenant.key_hash, body, data)
    _count(200, start)
    _audit(tenant, outcome="ok", status=200, start=start, usage=usage)
    return JSONResponse(content=data)
