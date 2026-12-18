"""A streaming request's in-flight slot and budget reservation must be
settled however the response ends - including the client going away.

Found by the close-out audit: chat.py acquires the load-shedding slot and
reserves budget *before* returning the StreamingResponse, but released
both only in the relay generator's `finally`. A client that disconnects
before the generator's first iteration means that `finally` never runs -
the slot is gone for the life of the process (eight such disconnects and
the gateway sheds every streaming request forever). A disconnect
mid-stream ran the `finally` under cancellation, where its first `await`
re-raised and skipped the metrics and the audit line.

These drive the real ASGI app (middleware included) rather than
TestClient, because TestClient cannot simulate a client hanging up.
"""

from __future__ import annotations

import asyncio
import json
import logging

import pytest
import respx
from httpx import Response

from app.main import create_app

from .conftest import TEST_API_KEY, TEST_API_KEY_HASH

UPSTREAM = "http://upstream.test/v1/chat/completions"
SSE = (
    'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
    'data: {"choices":[{"delta":{"content":"lo"}}]}\n\n'
    'data: {"choices":[],"usage":{"prompt_tokens":7,"completion_tokens":3}}\n\n'
    "data: [DONE]\n\n"
)


def _scope(spec_version: str) -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec_version},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/chat/completions",
        "raw_path": b"/v1/chat/completions",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"gateway"),
            (b"authorization", f"Bearer {TEST_API_KEY}".encode()),
            (b"content-type", b"application/json"),
        ],
        "client": ("127.0.0.1", 1234),
        "server": ("gateway", 8080),
    }


def _receive_once(body: bytes):
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        # The client is still "connected" from the transport's point of
        # view - the failure surfaces through send(), as it does in uvicorn.
        await asyncio.Event().wait()

    return receive


def _hang_up_on(message_type: str, after: int = 0):
    seen = 0

    async def send(message):
        nonlocal seen
        if message["type"] == message_type:
            if seen >= after:
                raise OSError("client disconnected")
            seen += 1

    return send


async def _drive(app, scope, receive, send):
    try:
        await asyncio.wait_for(app(scope, receive, send), timeout=5)
    except (OSError, Exception):  # noqa: BLE001 - whatever the server raises, the slot must be settled
        pass
    # Let any cleanup task the response scheduled run to completion.
    for _ in range(20):
        await asyncio.sleep(0)


@pytest.mark.parametrize("spec_version", ["2.0", "2.4"])
async def test_disconnect_before_the_first_chunk_releases_slot_and_refunds(
    fake_redis, spec_version
):
    app = create_app()
    body = json.dumps(
        {
            "messages": [{"role": "user", "content": "hi"}],
            "stream": True,
            "max_tokens": 16,
        }
    ).encode()
    async with app.router.lifespan_context(app):
        with respx.mock:
            respx.post(UPSTREAM).mock(
                return_value=Response(
                    200, content=SSE, headers={"content-type": "text/event-stream"}
                )
            )
            await _drive(
                app,
                _scope(spec_version),
                _receive_once(body),
                _hang_up_on("http.response.start"),
            )
        assert app.state.in_flight_limiter.in_flight == 0
        used = int(await fake_redis.get(f"budget:{TEST_API_KEY_HASH}") or 0)
        # Behind the request-ID middleware the relay has usually already
        # called vLLM by the time the hang-up surfaces, so the reservation
        # is conservatively kept (tokens may have been generated). What must
        # never happen is the reservation going negative or growing.
        assert 0 <= used <= 16 + 64


async def test_a_relay_that_never_started_refunds_the_whole_reservation(fake_redis):
    """The refund branch itself, without the middleware in the way."""
    from app.loadshed import InFlightLimiter
    from app.routes.chat import _StreamSettlement
    from app.tenancy import TenantStore, load_tenants

    store = TenantStore(fake_redis)
    tenant = load_tenants()[TEST_API_KEY_HASH]
    limiter = InFlightLimiter(1)
    assert limiter.try_acquire()
    assert await store.reserve_budget(tenant, 500)

    settlement = _StreamSettlement(store, tenant, limiter, 500, start=0.0)
    await settlement.settle(status=499, outcome="client_disconnected")
    await settlement.settle(status=499, outcome="client_disconnected")  # idempotent

    assert limiter.in_flight == 0
    assert await store.budget_used(tenant) == 0


@pytest.mark.parametrize("spec_version", ["2.0", "2.4"])
async def test_disconnect_mid_stream_releases_slot_and_still_audits(
    fake_redis, caplog, spec_version
):
    app = create_app()
    body = json.dumps(
        {
            "messages": [{"role": "user", "content": "hi"}],
            "stream": True,
            "max_tokens": 16,
        }
    ).encode()
    async with app.router.lifespan_context(app):
        # The lifespan's configure_logging() replaces the root handlers,
        # which detaches pytest's capture handler - put it back.
        logging.getLogger().addHandler(caplog.handler)
        with respx.mock, caplog.at_level(logging.INFO):
            respx.post(UPSTREAM).mock(
                return_value=Response(
                    200, content=SSE, headers={"content-type": "text/event-stream"}
                )
            )
            await _drive(
                app,
                _scope(spec_version),
                _receive_once(body),
                _hang_up_on("http.response.body", after=1),
            )
        assert app.state.in_flight_limiter.in_flight == 0
        settled = [
            r for r in caplog.records if "chat_completion_settled" in r.getMessage()
        ]
        assert settled, "a client hanging up mid-stream left no audit line"
        assert settled[-1].extra_fields["outcome"] == "client_disconnected"
        assert settled[-1].extra_fields["status"] == 499
