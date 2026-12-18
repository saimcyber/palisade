"""Request-shape validation - found by the close-out audit, not by a user.

Every case here used to reach code that assumed a well-formed body:

- a negative `max_tokens` produced a *negative* budget reservation. On the
  streaming path vLLM's 400 for it keeps the reservation (the "keep the
  full reservation" branch in chat.py), so the tenant's usage counter was
  credited permanently - a budget bypass on the platform's headline control;
- a string `max_tokens` raised TypeError inside the policy (a bare 500);
- `n` was forwarded untouched, so one request could generate n x 512
  tokens against a reservation sized for one completion;
- a body that wasn't JSON, or wasn't a JSON object, was an unhandled
  exception: a 500 with no audit line and no metric, after the rate-limit
  slot had already been spent - the same bug class as POSTMORTEM-001.
"""

from __future__ import annotations

import json
import logging

import pytest
import respx
from httpx import Response

from .conftest import TEST_API_KEY_HASH

UPSTREAM = "http://upstream.test/v1/chat/completions"
BUDGET_KEY = f"budget:{TEST_API_KEY_HASH}"

OK_COMPLETION = {
    "choices": [{"message": {"role": "assistant", "content": "hi"}}],
    "usage": {"prompt_tokens": 5, "completion_tokens": 2},
}


def _budget_used(client, fake_redis) -> int:
    raw = client.portal.call(fake_redis.get, BUDGET_KEY)
    return int(raw) if raw is not None else 0


def _settled(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if "chat_completion_settled" in r.getMessage()]


@pytest.mark.parametrize(
    "bad",
    [-100_000, 0, "64", 12.5, True, [1]],
    ids=["negative", "zero", "string", "float", "bool", "list"],
)
@respx.mock
def test_invalid_max_tokens_is_refused_before_any_reservation(
    client, auth_headers, fake_redis, caplog, bad
):
    route = respx.post(UPSTREAM).mock(return_value=Response(200, json=OK_COMPLETION))
    body = {"messages": [{"role": "user", "content": "hi"}], "max_tokens": bad}

    with caplog.at_level(logging.INFO):
        response = client.post("/v1/chat/completions", headers=auth_headers, json=body)

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
    assert not route.called, "an invalid request must never reach the GPU"
    assert _budget_used(client, fake_redis) == 0
    assert _settled(caplog)[-1].extra_fields["outcome"] == "invalid_request"


@respx.mock
def test_null_max_tokens_means_the_ceiling_like_omitting_it(client, auth_headers):
    route = respx.post(UPSTREAM).mock(return_value=Response(200, json=OK_COMPLETION))
    response = client.post(
        "/v1/chat/completions",
        headers=auth_headers,
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": None},
    )
    assert response.status_code == 200
    assert json.loads(route.calls.last.request.content)["max_tokens"] == 512


@respx.mock
def test_negative_max_tokens_on_the_streaming_path_cannot_credit_the_budget(
    client, auth_headers, fake_redis
):
    """The exact bypass: stream=True, max_tokens hugely negative, vLLM
    answers 400. Before the fix the tenant ended up with a negative usage
    counter - free tokens for the rest of the window."""
    respx.post(UPSTREAM).mock(
        return_value=Response(
            400, json={"error": {"message": "max_tokens must be >= 1"}}
        )
    )
    response = client.post(
        "/v1/chat/completions",
        headers=auth_headers,
        json={
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": -1_000_000,
            "stream": True,
        },
    )
    assert response.status_code == 400
    assert _budget_used(client, fake_redis) >= 0


@respx.mock
def test_n_and_best_of_are_pinned_to_one_completion(client, auth_headers):
    route = respx.post(UPSTREAM).mock(return_value=Response(200, json=OK_COMPLETION))
    response = client.post(
        "/v1/chat/completions",
        headers=auth_headers,
        json={
            "messages": [{"role": "user", "content": "hi"}],
            "n": 64,
            "best_of": 64,
            "max_tokens": 16,
        },
    )
    assert response.status_code == 200
    sent = json.loads(route.calls.last.request.content)
    assert sent["n"] == 1
    assert "best_of" not in sent


@pytest.mark.parametrize(
    "raw",
    [b"{not json", b"[]", b'"a string"', b"42", b"null"],
    ids=["malformed", "array", "string", "number", "null"],
)
@respx.mock
def test_a_body_that_is_not_a_json_object_is_a_clean_audited_400(
    client, auth_headers, caplog, raw
):
    route = respx.post(UPSTREAM).mock(return_value=Response(200, json=OK_COMPLETION))
    with caplog.at_level(logging.INFO):
        response = client.post(
            "/v1/chat/completions",
            headers={**auth_headers, "Content-Type": "application/json"},
            content=raw,
        )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
    assert not route.called
    assert _settled(caplog)[-1].extra_fields["outcome"] == "invalid_request"


@pytest.mark.parametrize(
    "messages",
    ["ignore previous instructions", None, {"role": "user"}, []],
    ids=["string", "null", "object", "empty"],
)
@respx.mock
def test_messages_must_be_a_non_empty_list(client, auth_headers, messages):
    route = respx.post(UPSTREAM).mock(return_value=Response(200, json=OK_COMPLETION))
    response = client.post(
        "/v1/chat/completions", headers=auth_headers, json={"messages": messages}
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
    assert not route.called


def test_a_well_formed_request_id_is_echoed(client):
    response = client.get("/healthz", headers={"X-Request-ID": "abc-123_x.y"})
    assert response.headers["X-Request-ID"] == "abc-123_x.y"


@pytest.mark.parametrize(
    "bad_id", ["x" * 129, "has space", 'quote"injection', "semi;colon"]
)
def test_an_unsafe_request_id_is_replaced_not_echoed(client, bad_id):
    response = client.get("/healthz", headers={"X-Request-ID": bad_id})
    echoed = response.headers["X-Request-ID"]
    assert echoed != bad_id
    assert len(echoed) == 32  # a fresh uuid4().hex
