"""cache.py: tenant isolation is the one property that must never regress -
a cache key collision across tenants would mean one customer's answer
served to another."""

from __future__ import annotations

import fakeredis
import pytest

from app.cache import ResponseCache


@pytest.fixture
def redis():
    return fakeredis.FakeAsyncRedis(decode_responses=True)


BODY = {"model": "palisade-small", "messages": [{"role": "user", "content": "hi"}]}


async def test_miss_then_hit(redis):
    cache = ResponseCache(redis)
    assert await cache.get("tenant-a", BODY) is None
    await cache.set("tenant-a", BODY, {"id": "1", "usage": {}})
    assert (await cache.get("tenant-a", BODY))["id"] == "1"


async def test_different_tenants_never_share_a_cache_entry(redis):
    cache = ResponseCache(redis)
    await cache.set("tenant-a", BODY, {"id": "from-a"})
    assert await cache.get("tenant-b", BODY) is None


async def test_streaming_flag_does_not_affect_the_cache_key(redis):
    cache = ResponseCache(redis)
    await cache.set("tenant-a", {**BODY, "stream": True}, {"id": "x"})
    assert (await cache.get("tenant-a", {**BODY, "stream": False}))["id"] == "x"


async def test_different_messages_are_different_cache_entries(redis):
    cache = ResponseCache(redis)
    await cache.set("tenant-a", BODY, {"id": "first"})
    other = {**BODY, "messages": [{"role": "user", "content": "bye"}]}
    assert await cache.get("tenant-a", other) is None


# Found by the close-out audit: the key used to be built from a fixed
# allowlist (model, messages, max_tokens, temperature, template kwargs), so
# two requests differing only in a sampling or output-shape field shared
# an entry - the same tenant got a cached answer to a different question.
@pytest.mark.parametrize(
    "field,value",
    [
        ("top_p", 0.1),
        ("stop", ["\n"]),
        ("seed", 7),
        ("presence_penalty", 1.5),
        ("frequency_penalty", 1.5),
        ("response_format", {"type": "json_object"}),
        ("tools", [{"type": "function", "function": {"name": "f"}}]),
        ("logit_bias", {"1": 5}),
    ],
)
async def test_any_output_affecting_field_changes_the_cache_key(redis, field, value):
    cache = ResponseCache(redis)
    await cache.set("tenant-a", BODY, {"id": "plain"})
    assert await cache.get("tenant-a", {**BODY, field: value}) is None


async def test_stream_options_do_not_affect_the_cache_key(redis):
    cache = ResponseCache(redis)
    await cache.set("tenant-a", BODY, {"id": "x"})
    streaming = {**BODY, "stream": True, "stream_options": {"include_usage": True}}
    assert (await cache.get("tenant-a", streaming))["id"] == "x"
