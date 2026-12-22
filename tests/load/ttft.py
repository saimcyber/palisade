#!/usr/bin/env python3
"""Time to first token through the real Ingress, one streaming request at a time.

k6 reports a request's whole duration and cannot see inside an SSE stream,
so docs/SLO.md's time-to-first-token row is measured here instead. Every
prompt is unique, so no response comes from the cache.

Usage: python3 tests/load/ttft.py [requests]     (needs make gitops running)
"""

import json
import os
import sys
import time
import urllib.request

URL = os.environ.get("BASE_URL", "http://localhost:8080") + "/v1/chat/completions"
KEY_FILE = os.path.expanduser("~/.config/palisade/demo-tenant-a-key")


def one_request(key, number):
    body = {
        "model": "palisade-small",
        "stream": True,
        "max_tokens": 64,
        "messages": [
            {
                "role": "user",
                "content": f"Probe {time.time_ns()}: name {number} uses of a paperclip.",
            }
        ],
    }
    request = urllib.request.Request(
        URL,
        json.dumps(body).encode(),
        {
            "Host": "palisade.local",
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
    )
    start = time.perf_counter()
    first = None
    with urllib.request.urlopen(request, timeout=60) as response:
        for line in response:
            if first is None and line.startswith(b"data: {"):
                choices = json.loads(line[6:]).get("choices")
                if choices and choices[0].get("delta", {}).get("content"):
                    first = time.perf_counter() - start
    if first is None:
        raise SystemExit("a stream ended without any content")
    return first, time.perf_counter() - start


def percentile(values, p):
    ordered = sorted(values)
    return ordered[max(0, -(-len(ordered) * p // 100) - 1)]


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    with open(KEY_FILE, encoding="utf-8") as f:
        key = f.read().strip()
    results = [one_request(key, i + 2) for i in range(count)]
    print(f"{count} streaming requests, sequential, max_tokens 64")
    for name, values in zip(
        ("time to first content token", "whole stream"), zip(*results)
    ):
        print(
            f"{name:28} p50 {percentile(values, 50) * 1000:5.0f} ms"
            f"   p95 {percentile(values, 95) * 1000:5.0f} ms"
            f"   max {max(values) * 1000:5.0f} ms"
        )


if __name__ == "__main__":
    main()
