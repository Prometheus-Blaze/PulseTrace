"""Tests for Track 5: Operational Analytics, CSV export, and External OTel Interoperability."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.db.models import BusinessProcess, Incident, ProcessTransaction, TelemetrySpan
from scripts.external_otel_producer import build_otlp_payload


def test_operational_analytics_summary_filters_and_csv_export(
    client: TestClient, migrated_db: Session
) -> None:
    now = datetime.now(UTC)
    migrated_db.add(
        Incident(
            organization_id=1,
            incident_key="INC-ANA-001",
            title="Synthetic payment analytics incident",
            severity="critical",
            priority="P1",
            status="Resolved",
            affected_service="payment-service",
            assigned_team="payments-eng",
            acknowledged_at=now - timedelta(minutes=8),
            resolved_at=now - timedelta(minutes=2),
            created_at=now - timedelta(minutes=10),
        )
    )
    o2c = migrated_db.query(BusinessProcess).filter(BusinessProcess.code == "ORDER_TO_CASH").one()
    migrated_db.add(
        ProcessTransaction(
            organization_id=1,
            process_id=o2c.id,
            transaction_key="ANA-TX-001",
            status="COMPLETED",
            started_at=now - timedelta(minutes=5),
            completed_at=now - timedelta(minutes=4),
        )
    )
    migrated_db.add(
        TelemetrySpan(
            organization_id=1,
            trace_id="ana-trace-001",
            span_id="ana-span-001",
            service_name="payment-service",
            operation_name="POST /payments",
            status_code="OK",
            duration_ms=48.0,
            attributes_json={},
            started_at=now - timedelta(minutes=3),
        )
    )
    migrated_db.commit()

    resp = client.get(
        "/api/v1/analytics/summary?window_days=30&business_unit=COMMERCE&severity=critical"
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["incident_kpis"]["total_incidents"] >= 1
    assert data["incident_kpis"]["mtta_seconds"] is not None
    assert data["incident_kpis"]["mttr_seconds"] is not None
    assert "mttd_seconds" in data["metric_definitions"]
    assert data["process_kpis"]["total_transactions"] >= 1

    csv_resp = client.get("/api/v1/analytics/export.csv?window_days=30")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "Section,Key,Metric,Value" in csv_resp.text
    assert "IncidentKPI,ALL,mttr_seconds" in csv_resp.text


def test_external_otel_producer_isolation_and_generic_detection(
    client: TestClient,
) -> None:
    import ast

    root = Path(__file__).resolve().parent.parent.parent
    producer_src = (root / "scripts" / "external_otel_producer.py").read_text(encoding="utf-8")
    tree = ast.parse(producer_src)
    forbidden_roots = {"backend", "simulator", "analytics", "evaluation", "ai"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in forbidden_roots
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in forbidden_roots

    # 1. Baseline healthy external OTLP JSON ingestion
    healthy = build_otlp_payload(degraded=False, count=4)
    r_ok = client.post("/api/v1/telemetry/otlp/v1/traces", json=healthy)
    assert r_ok.status_code == 202
    assert r_ok.json()["accepted"] == 8

    # 2. Degraded external downstream traces ingested via OTLP/HTTP JSON
    degraded = build_otlp_payload(degraded=True, count=4)
    r_deg = client.post("/api/v1/telemetry/otlp/v1/traces", json=degraded)
    assert r_deg.status_code == 202
    assert r_deg.json()["accepted"] == 8

    # 3. Also verify standard /ingest normalizes service.name from resource_attributes
    r_res = client.post(
        "/api/v1/telemetry/ingest",
        json={
            "resource_attributes": {
                "service.name": "ext-inventory-probe",
                "service.version": "0.2",
            },
            "spans": [
                {
                    "trace_id": "11112222333344445555666677778888",
                    "span_id": "aaaabbbbccccdddd",
                    "operation_name": "GET /probe",
                    "status_code": "STATUS_CODE_OK",
                    "duration_ms": 22.0,
                    "started_at": datetime.now(UTC).isoformat(),
                }
            ],
        },
    )
    assert r_res.status_code == 202

    # 4. Generic detector and RCA identify external service with zero app-specific rules
    det = client.post("/api/v1/incidents/detect?recent_minutes=5")
    assert det.status_code == 200
    assert det.json()["anomalies_detected"] >= 1

    incidents = client.get("/api/v1/incidents").json()
    ext_inc = next((i for i in incidents if i["affected_service"] == "ext-ledger-service"), None)
    assert ext_inc is not None
    assert ext_inc["rca_summary"]["suspected_causes"][0]["service"] == "ext-ledger-service"

    spans = client.get("/api/v1/telemetry/spans?service_name=ext-inventory-probe").json()
    assert len(spans) == 1
    assert spans[0]["attributes"]["service.version"] == "0.2"
