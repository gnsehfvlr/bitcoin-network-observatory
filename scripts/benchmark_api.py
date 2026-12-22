"""Measure this running local API; save observations with environment and dataset size."""
from __future__ import annotations

import asyncio
import json
import platform
import statistics
import time
from pathlib import Path

import httpx


async def measure(client: httpx.AsyncClient, path: str, repetitions: int = 20) -> dict:
    readings = []
    errors = 0
    for _ in range(repetitions):
        start = time.perf_counter()
        try:
            response = await client.get(path)
            response.raise_for_status()
            readings.append((time.perf_counter() - start) * 1000)
        except (httpx.HTTPError, ValueError):
            errors += 1
    ordered = sorted(readings)
    return {"path": path, "requests": repetitions, "successes": len(ordered), "errors": errors,
            "median_ms": round(statistics.median(ordered), 2) if ordered else None,
            "p95_ms": round(ordered[max(0, int(len(ordered) * 0.95) - 1)], 2) if ordered else None}


async def main():
    root = "http://127.0.0.1:8120"
    async with httpx.AsyncClient(base_url=root, timeout=30) as client:
        status = (await client.get("/api/status")).json()
        sequential = [await measure(client, path) for path in
                      ("/api/overview", "/api/blocks?limit=60", "/api/pools", "/api/nodes",
                       "/api/decentralization", "/api/economics")]
        start = time.perf_counter()
        responses = await asyncio.gather(*(client.get("/api/overview") for _ in range(10)), return_exceptions=True)
        concurrent_ms = (time.perf_counter() - start) * 1000
        concurrent_ok = sum(isinstance(response, httpx.Response) and response.status_code == 200
                            for response in responses)
    result = {"measured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "host": {"system": platform.system(), "python": platform.python_version(),
                       "machine": platform.machine()},
              "dataset": {"indexed_block_count": status["indexed_block_count"],
                          "indexed_start_height": status["indexed_start_height"],
                          "indexed_end_height": status["indexed_end_height"]},
              "sequential": sequential,
              "concurrent_overview": {"requests": 10, "successes": concurrent_ok,
                                      "elapsed_ms": round(concurrent_ms, 2)},
              "scope": "Local HTTP process only; no browser rendering or public deployment latency measured"}
    output = Path("docs/performance-live.json")
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
