"""Isolated self-observability telemetry store for the PulseTrace control plane.

Strictly separated from Northstar enterprise `telemetry_spans` so internal API latency,
auth failures, or worker errors never contaminate Northstar anomaly detection or RCA.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(round((pct / 100.0) * (len(ordered) - 1))))
    return round(ordered[idx], 2)


class SelfTelemetryStore:
    """Thread-safe bounded ring-buffer collector for PulseTrace internal operations."""

    def __init__(self, max_samples: int = 1000) -> None:
        self._lock = threading.Lock()
        self._started_at = datetime.now(UTC)
        self._max_samples = max_samples
        self._api_latencies_ms: deque[float] = deque(maxlen=max_samples)
        self._api_requests_total = 0
        self._api_errors_5xx = 0
        self._api_errors_4xx = 0
        self._db_latencies_ms: deque[float] = deque(maxlen=max_samples)
        self._detection_latencies_ms: deque[float] = deque(maxlen=250)
        self._rca_latencies_ms: deque[float] = deque(maxlen=250)
        self._pulseql_latencies_ms: deque[float] = deque(maxlen=250)
        self._pulseql_executions = 0
        self._pulseql_blocked = 0
        self._auth_failures = 0
        self._ai_calls = 0
        self._ai_failures = 0
        self._telemetry_received = 0
        self._telemetry_exported = 0
        self._telemetry_dropped = 0
        self._bg_worker_failures = 0
        self._queue_backlog = 0
        self._recent_internal_events: deque[dict[str, Any]] = deque(maxlen=50)
        self._endpoint_stats: dict[str, list[float]] = {}

    def record_api_request(self, path: str, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self._api_requests_total += 1
            self._api_latencies_ms.append(duration_ms)
            if status_code >= 500:
                self._api_errors_5xx += 1
            elif status_code >= 400:
                self._api_errors_4xx += 1
            bucket = self._endpoint_stats.setdefault(path, [])
            bucket.append(duration_ms)
            if len(bucket) > 100:
                del bucket[:-100]

    def record_db_query(self, duration_ms: float) -> None:
        with self._lock:
            self._db_latencies_ms.append(duration_ms)

    def record_detection(self, duration_ms: float) -> None:
        with self._lock:
            self._detection_latencies_ms.append(duration_ms)

    def record_rca(self, duration_ms: float) -> None:
        with self._lock:
            self._rca_latencies_ms.append(duration_ms)

    def record_pulseql(self, duration_ms: float, *, blocked: bool = False) -> None:
        with self._lock:
            self._pulseql_executions += 1
            if blocked:
                self._pulseql_blocked += 1
            self._pulseql_latencies_ms.append(duration_ms)

    def record_auth_failure(self, reason: str = "invalid_credentials") -> None:
        with self._lock:
            self._auth_failures += 1
            self._recent_internal_events.appendleft(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "component": "auth",
                    "severity": "WARN",
                    "message": f"Authentication failure: {reason}",
                }
            )

    def record_telemetry_ingest(
        self, *, received: int = 0, exported: int = 0, dropped: int = 0, backlog: int = 0
    ) -> None:
        with self._lock:
            self._telemetry_received += received
            self._telemetry_exported += exported
            self._telemetry_dropped += dropped
            self._queue_backlog = backlog

    def record_ai_call(self, *, failed: bool = False) -> None:
        with self._lock:
            self._ai_calls += 1
            if failed:
                self._ai_failures += 1

    def record_worker_failure(self, component: str, message: str) -> None:
        with self._lock:
            self._bg_worker_failures += 1
            self._recent_internal_events.appendleft(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "component": component,
                    "severity": "ERROR",
                    "message": message,
                }
            )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            api_vals = list(self._api_latencies_ms)
            db_vals = list(self._db_latencies_ms)
            det_vals = list(self._detection_latencies_ms)
            rca_vals = list(self._rca_latencies_ms)
            pql_vals = list(self._pulseql_latencies_ms)
            err_rate = (
                round(self._api_errors_5xx / self._api_requests_total, 4)
                if self._api_requests_total
                else 0.0
            )
            top_endpoints = sorted(
                (
                    {
                        "path": path,
                        "requests": len(vals),
                        "p50_ms": _percentile(vals, 50),
                        "p95_ms": _percentile(vals, 95),
                    }
                    for path, vals in self._endpoint_stats.items()
                ),
                key=lambda x: x["p95_ms"],
                reverse=True,
            )[:12]
            return {
                "uptime_seconds": round(
                    (datetime.now(UTC) - self._started_at).total_seconds(), 1
                ),
                "api": {
                    "total_requests": self._api_requests_total,
                    "errors_4xx": self._api_errors_4xx,
                    "errors_5xx": self._api_errors_5xx,
                    "error_rate_5xx": err_rate,
                    "p50_ms": _percentile(api_vals, 50),
                    "p95_ms": _percentile(api_vals, 95),
                    "p99_ms": _percentile(api_vals, 99),
                    "top_endpoints": top_endpoints,
                },
                "database": {
                    "sample_count": len(db_vals),
                    "p50_ms": _percentile(db_vals, 50),
                    "p95_ms": _percentile(db_vals, 95),
                },
                "telemetry_pipeline": {
                    "received": self._telemetry_received,
                    "exported": self._telemetry_exported,
                    "dropped": self._telemetry_dropped,
                    "queue_backlog": self._queue_backlog,
                },
                "intelligence": {
                    "detection_runs": len(det_vals),
                    "detection_p95_ms": _percentile(det_vals, 95),
                    "rca_runs": len(rca_vals),
                    "rca_p95_ms": _percentile(rca_vals, 95),
                    "pulseql_executions": self._pulseql_executions,
                    "pulseql_blocked": self._pulseql_blocked,
                    "pulseql_p95_ms": _percentile(pql_vals, 95),
                },
                "security_and_ai": {
                    "auth_failures": self._auth_failures,
                    "ai_calls": self._ai_calls,
                    "ai_failures": self._ai_failures,
                    "background_worker_failures": self._bg_worker_failures,
                },
                "recent_internal_events": list(self._recent_internal_events)[:20],
                "captured_at": datetime.now(UTC).isoformat(),
            }


_self_telemetry = SelfTelemetryStore()


def get_self_telemetry() -> SelfTelemetryStore:
    return _self_telemetry


def measure_db_ping(fn: Any) -> float:
    t0 = time.perf_counter()
    fn()
    ms = round((time.perf_counter() - t0) * 1000, 2)
    _self_telemetry.record_db_query(ms)
    return ms
