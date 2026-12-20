"""Independent external OpenTelemetry producer (Track 5.2).

Deliberately contains ZERO imports from backend, simulator, analytics, evaluation, or ai.
Generates OTLP/HTTP JSON trace payloads via standard OpenTelemetry resource & span conventions
representing an external e-commerce pair (`ext-storefront` -> `ext-ledger-db`) and posts
them to PulseTrace's /api/v1/telemetry/otlp/v1/traces ingestion receiver.
"""

from __future__ import annotations

import argparse
import os
import secrets
import time
from datetime import UTC, datetime
from typing import Any

import httpx


def build_otlp_payload(
    *,
    service_front: str = "ext-storefront",
    service_back: str = "ext-ledger-service",
    degraded: bool = False,
    count: int = 4,
) -> dict[str, Any]:
    now_ns = int(datetime.now(UTC).timestamp() * 1_000_000_000)
    front_spans: list[dict[str, Any]] = []
    back_spans: list[dict[str, Any]] = []

    for i in range(count):
        trace_id = secrets.token_hex(16)
        root_span_id = secrets.token_hex(8)
        child_span_id = secrets.token_hex(8)

        child_ms = 680.0 if degraded else 38.0
        front_ms = child_ms + 18.0
        start_ns = now_ns + i * 200_000_000
        child_end_ns = start_ns + int(child_ms * 1_000_000)
        front_end_ns = start_ns + int(front_ms * 1_000_000)

        front_spans.append(
            {
                "traceId": trace_id,
                "spanId": root_span_id,
                "name": "POST /ext/checkout",
                "kind": 2,
                "startTimeUnixNano": str(start_ns),
                "endTimeUnixNano": str(front_end_ns),
                "attributes": [
                    {"key": "http.method", "value": {"stringValue": "POST"}},
                    {"key": "http.route", "value": {"stringValue": "/ext/checkout"}},
                ],
                "status": {"code": 1},
            }
        )
        back_attrs = [
            {"key": "db.system", "value": {"stringValue": "postgresql"}},
            {"key": "db.statement", "value": {"stringValue": "INSERT INTO ext_ledger ..."}},
        ]
        if degraded:
            back_attrs.append({"key": "db.fault_delay_ms", "value": {"doubleValue": 640.0}})
        back_spans.append(
            {
                "traceId": trace_id,
                "spanId": child_span_id,
                "parentSpanId": root_span_id,
                "name": "SQL INSERT ext_ledger",
                "kind": 3,
                "startTimeUnixNano": str(start_ns + 5_000_000),
                "endTimeUnixNano": str(child_end_ns),
                "attributes": back_attrs,
                "status": {"code": 2 if (degraded and i % 2 == 0) else 1},
            }
        )

    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": service_front}},
                        {
                            "key": "service.namespace",
                            "value": {"stringValue": "external-otel-demo"},
                        },
                        {"key": "telemetry.sdk.language", "value": {"stringValue": "python"}},
                    ]
                },
                "scopeSpans": [{"scope": {"name": "ext.storefront"}, "spans": front_spans}],
            },
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": service_back}},
                        {
                            "key": "service.namespace",
                            "value": {"stringValue": "external-otel-demo"},
                        },
                        {"key": "telemetry.sdk.language", "value": {"stringValue": "python"}},
                    ]
                },
                "scopeSpans": [{"scope": {"name": "ext.ledger"}, "spans": back_spans}],
            },
        ]
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Emit external OTLP/JSON traces to PulseTrace")
    parser.add_argument(
        "--endpoint",
        default=os.getenv(
            "PULSETRACE_OTLP_JSON_URL", "http://127.0.0.1:8000/api/v1/telemetry/otlp/v1/traces"
        ),
    )
    parser.add_argument("--count", type=int, default=4)
    parser.add_argument("--degraded", action="store_true")
    args = parser.parse_args()

    payload = build_otlp_payload(degraded=args.degraded, count=args.count)
    resp = httpx.post(args.endpoint, json=payload, timeout=5.0)
    resp.raise_for_status()
    print(f"[{time.strftime('%H:%M:%S')}] OTLP JSON export result: {resp.json()}")


if __name__ == "__main__":
    main()
