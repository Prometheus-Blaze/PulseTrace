"""OTLP/HTTP JSON + Protobuf conformance & official OpenTelemetry SDK tests (Track 3)."""

from __future__ import annotations

import base64
import json
import socket
import threading
import time
from datetime import UTC, datetime

import pytest
import uvicorn
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.db.session import create_db_engine, get_db
from backend.app.main import create_app
from scripts.independent_otel_app import run_independent_workload


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_otlp_json_conformance_hex_base64_enums_unknown_fields_and_errors(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify OTLP/HTTP JSON field encoding, Content-Type, payload bounds, and error codes."""
    trace_raw = bytes.fromhex("5b8aa5a2d2c872e8321cf37308d69df2")
    span_raw = bytes.fromhex("1122334455667788")
    now_ns = int(datetime.now(UTC).timestamp() * 1_000_000_000)

    # 1. Standard hex + base64 IDs + string enums + nested AnyValue + unknown fields tolerated
    otlp_payload = {
        "resourceSpans": [
            {
                "futureTopField": {"ignored": True},
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "ext-conformance-svc"}},
                        {
                            "key": "tags",
                            "value": {
                                "arrayValue": {
                                    "values": [{"stringValue": "blue"}, {"intValue": "42"}]
                                }
                            },
                        },
                    ]
                },
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": trace_raw.hex(),
                                "spanId": span_raw.hex(),
                                "name": "HTTP GET /healthz",
                                "kind": "SPAN_KIND_SERVER",
                                "startTimeUnixNano": str(now_ns),
                                "endTimeUnixNano": str(now_ns + 45_000_000),
                                "attributes": [
                                    {"key": "http.status_code", "value": {"intValue": 200}},
                                    {"key": "unknownAttr", "value": {"boolValue": True}},
                                ],
                                "status": {"code": "STATUS_CODE_OK"},
                                "unexpectedSpanField": 999,
                            },
                            {
                                # Base64 encoded traceId / spanId / parentSpanId per protobuf-JSON
                                "traceId": base64.b64encode(trace_raw).decode("ascii"),
                                "spanId": base64.b64encode(
                                    bytes.fromhex("99aabbccddeeff00")
                                ).decode("ascii"),
                                "parentSpanId": base64.b64encode(span_raw).decode("ascii"),
                                "name": "DB SELECT orders",
                                "kind": 3,
                                "startTimeUnixNano": now_ns + 5_000_000,
                                "endTimeUnixNano": now_ns + 40_000_000,
                                "status": {"code": "STATUS_CODE_ERROR"},
                            },
                        ]
                    }
                ],
            }
        ]
    }
    res = client.post(
        "/api/v1/telemetry/otlp/v1/traces",
        content=json.dumps(otlp_payload),
        headers={"Content-Type": "application/json"},
    )
    assert res.status_code == 202
    body = res.json()
    assert body["accepted"] == 2
    assert body["format"] == "otlp_json_v1"
    assert "partialSuccess" in body

    tr = client.get(f"/api/v1/telemetry/traces/{trace_raw.hex()}")
    assert tr.status_code == 200
    spans = tr.json()
    assert len(spans) == 2
    assert {s["parent_span_id"] for s in spans} == {None, span_raw.hex()}
    assert {s["status_code"] for s in spans} == {"OK", "ERROR"}

    # 2. Metrics JSON ingestion & retrieval
    met_res = client.post(
        "/api/v1/telemetry/otlp/v1/metrics",
        json={
            "resourceMetrics": [
                {
                    "resource": {
                        "attributes": [
                            {"key": "service.name", "value": {"stringValue": "ext-conformance-svc"}}
                        ]
                    },
                    "scopeMetrics": [
                        {
                            "metrics": [
                                {
                                    "name": "ext.requests.total",
                                    "unit": "1",
                                    "sum": {
                                        "dataPoints": [{"asInt": "15", "timeUnixNano": str(now_ns)}]
                                    },
                                }
                            ]
                        }
                    ],
                }
            ]
        },
    )
    assert met_res.status_code == 202
    assert met_res.json()["accepted"] == 1
    got_m = client.get("/api/v1/telemetry/otlp-metrics?service_name=ext-conformance-svc")
    assert got_m.status_code == 200
    assert got_m.json()[0]["value"] == 15.0

    # 3. Unsupported Content-Type -> 415
    bad_ct = client.post(
        "/api/v1/telemetry/otlp/v1/traces",
        content="raw text",
        headers={"Content-Type": "text/plain"},
    )
    assert bad_ct.status_code == 415

    # 4. Malformed JSON -> 400
    bad_json = client.post(
        "/api/v1/telemetry/otlp/v1/traces",
        content="{broken_json",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400

    # 5. Oversized payload -> 413
    monkeypatch.setenv("OTLP_MAX_PAYLOAD_BYTES", "1024")
    get_settings.cache_clear()
    try:
        too_big = client.post(
            "/api/v1/telemetry/otlp/v1/traces",
            content="x" * 2048,
            headers={"Content-Type": "application/json"},
        )
        assert too_big.status_code == 413
    finally:
        monkeypatch.delenv("OTLP_MAX_PAYLOAD_BYTES", raising=False)
        get_settings.cache_clear()

    # 6. Optional Ingest Token enforcement -> 401 without token, 202 with token
    monkeypatch.setenv("PULSETRACE_INGEST_TOKEN", "pt-ingest-secret-token")
    get_settings.cache_clear()
    try:
        unauth_ing = client.post("/api/v1/telemetry/otlp/v1/traces", json={"resourceSpans": []})
        assert unauth_ing.status_code == 401
        auth_ing = client.post(
            "/api/v1/telemetry/otlp/v1/traces",
            json={"resourceSpans": []},
            headers={"X-PulseTrace-Ingest-Token": "pt-ingest-secret-token"},
        )
        assert auth_ing.status_code == 202
    finally:
        monkeypatch.delenv("PULSETRACE_INGEST_TOKEN", raising=False)
        get_settings.cache_clear()


def test_independent_official_opentelemetry_sdk_end_to_end(tmp_path) -> None:
    """Exercise official OpenTelemetry SDK HTTP/Protobuf exporters live against PulseTrace."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy.orm import sessionmaker

    from backend.app.db.seed import seed_northstar

    db_url = f"sqlite:///{(tmp_path / 'otel_sdk_live.db').as_posix()}"
    root = Path(__file__).resolve().parent.parent.parent
    cfg = Config(str(root / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "backend" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    eng = create_db_engine(db_url)
    factory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as seed_db:
        seed_northstar(seed_db)

    app = create_app()

    def _db_dep():
        with factory() as s:
            yield s

    app.dependency_overrides[get_db] = _db_dep
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    try:
        base_url = f"http://127.0.0.1:{port}"
        for _ in range(40):
            try:
                import httpx

                if httpx.get(f"{base_url}/api/v1/health", timeout=0.5).status_code == 200:
                    break
            except Exception:
                time.sleep(0.1)

        import httpx

        boot = httpx.post(
            f"{base_url}/api/v1/auth/bootstrap",
            json={
                "email_synthetic": "admin@northstar.example",
                "password": "Otel-Test-Password-947!",
            },
            timeout=5.0,
        )
        assert boot.status_code == 201
        hdrs = {"Authorization": f"Bearer {boot.json()['access_token']}"}

        # Run official OpenTelemetry SDK (Traces + Metrics + Logs in Protobuf wire format)
        summary = run_independent_workload(
            base_url=base_url,
            service_name="ext-catalog-api",
            count=4,
            degraded=True,
        )
        assert summary["traces_emitted"] == 4
        last_tid = str(summary["last_trace_id"])
        assert len(last_tid) == 32

        # Verify spans received via official OTLPSpanExporter protobuf
        trace_spans = httpx.get(
            f"{base_url}/api/v1/telemetry/traces/{last_tid}", headers=hdrs, timeout=5.0
        ).json()
        assert len(trace_spans) == 2
        assert all(sp["service_name"] == "ext-catalog-api" for sp in trace_spans)

        # Verify metrics received via official OTLPMetricExporter protobuf
        metrics_rows = httpx.get(
            f"{base_url}/api/v1/telemetry/otlp-metrics?service_name=ext-catalog-api",
            headers=hdrs,
            timeout=5.0,
        ).json()
        metric_names = {m["metric_name"] for m in metrics_rows}
        assert "http.server.request.count" in metric_names
        assert "http.server.duration" in metric_names

        # Verify trace-correlated logs received via official OTLPLogExporter protobuf
        log_rows = httpx.get(
            f"{base_url}/api/v1/telemetry/logs?service_name=ext-catalog-api",
            headers=hdrs,
            timeout=5.0,
        ).json()
        assert len(log_rows) == 4
        assert any(lr["severity_text"] == "ERROR" and lr["trace_id"] for lr in log_rows)

        # Generic incident detection on unconfigured external service works without custom rules
        det = httpx.post(
            f"{base_url}/api/v1/incidents/detect?recent_minutes=5",
            headers=hdrs,
            timeout=5.0,
        )
        assert det.status_code == 200
        det_data = det.json()
        assert det_data["anomalies_detected"] >= 1
        assert len(det_data["incident_keys"]) >= 1
    finally:
        server.should_exit = True
        thread.join(timeout=3.0)
        app.dependency_overrides.clear()
        eng.dispose()
