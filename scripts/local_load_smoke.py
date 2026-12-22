"""Lightweight local Python httpx smoke benchmark (runs on 8 GB Windows without k6/Locust)."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import platform
import time

import httpx


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round((pct / 100.0) * (len(ordered) - 1))))
    return round(ordered[idx], 2)


def run_smoke(base_url: str, requests_total: int, concurrency: int) -> dict:
    endpoints = ["/api/v1/health"]
    tok = os.getenv("LOAD_TEST_TOKEN", "").strip()
    headers = {"Authorization": f"Bearer {tok}"} if tok else {}
    if tok:
        endpoints.extend(["/api/v1/telemetry/metrics?window_minutes=15", "/api/v1/incidents"])

    latencies: list[float] = []
    errors = 0
    t_start = time.perf_counter()

    def _one(i: int) -> tuple[float, bool]:
        url = f"{base_url.rstrip('/')}{endpoints[i % len(endpoints)]}"
        t0 = time.perf_counter()
        try:
            r = httpx.get(url, headers=headers, timeout=5.0)
            return (time.perf_counter() - t0) * 1000.0, r.status_code >= 400
        except Exception:
            return (time.perf_counter() - t0) * 1000.0, True

    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        for ms, failed in pool.map(_one, range(requests_total)):
            latencies.append(ms)
            if failed:
                errors += 1

    wall_s = max(time.perf_counter() - t_start, 1e-4)
    return {
        "tool": "python-httpx-local-smoke",
        "note": "Locust/k6 profiles are provided in infra/load/ for external/CI hosts.",
        "host": f"{platform.system()} {platform.release()} (CPUs={os.cpu_count()})",
        "base_url": base_url,
        "requests_total": requests_total,
        "concurrency": concurrency,
        "errors": errors,
        "error_rate": round(errors / max(requests_total, 1), 4),
        "wall_seconds": round(wall_s, 3),
        "throughput_rps": round(requests_total / wall_s, 2),
        "p50_ms": _percentile(latencies, 50),
        "p95_ms": _percentile(latencies, 95),
        "p99_ms": _percentile(latencies, 99),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--requests", type=int, default=60)
    p.add_argument("--concurrency", type=int, default=6)
    args = p.parse_args()
    print(json.dumps(run_smoke(args.base_url, args.requests, args.concurrency), indent=2))


if __name__ == "__main__":
    main()
