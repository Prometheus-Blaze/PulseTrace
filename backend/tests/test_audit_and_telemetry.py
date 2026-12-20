from datetime import UTC, datetime

from fastapi.testclient import TestClient


def test_audit_log_is_append_only_via_api(client: TestClient) -> None:
    events = client.get("/api/v1/audit/events")
    assert events.status_code == 200
    assert any(ev["action"] == "organization.seeded" for ev in events.json())

    assert client.delete("/api/v1/audit/events").status_code == 405
    assert client.put("/api/v1/audit/events", json={}).status_code == 405
    assert client.patch("/api/v1/audit/events", json={}).status_code == 405


def test_telemetry_ingest_and_trace_lookup(client: TestClient) -> None:
    trace_id = "abcdef0123456789abcdef0123456789"
    now = datetime.now(UTC).isoformat()
    resp = client.post(
        "/api/v1/telemetry/ingest",
        json={
            "spans": [
                {
                    "trace_id": trace_id,
                    "span_id": "1111222233334444",
                    "parent_span_id": None,
                    "service_name": "api-gateway",
                    "operation_name": "POST /orders",
                    "status_code": "OK",
                    "duration_ms": 48.2,
                    "attributes": {"http.status_code": 201},
                    "started_at": now,
                },
                {
                    "trace_id": trace_id,
                    "span_id": "5555666677778888",
                    "parent_span_id": "1111222233334444",
                    "service_name": "payment-service",
                    "operation_name": "payment.authorize",
                    "status_code": "OK",
                    "duration_ms": 11.1,
                    "attributes": {},
                    "started_at": now,
                },
            ]
        },
    )
    assert resp.status_code == 202
    assert resp.json() == {"accepted": 2}

    fetched = client.get(f"/api/v1/telemetry/traces/{trace_id}")
    assert fetched.status_code == 200
    assert len(fetched.json()) == 2
    assert {s["service_name"] for s in fetched.json()} == {"api-gateway", "payment-service"}
