"""End-to-end tests for simulation control, fault lifecycle, incident transitions, and RCA."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.db.models import FaultInjection, TelemetrySpan
from simulator.common.fault_hooks import (
    apply_db_fault_hook,
    clear_runtime_faults,
    list_runtime_faults,
    register_runtime_fault,
)


def test_simulation_control_endpoints_lifecycle(client: TestClient) -> None:
    start_resp = client.post(
        "/api/v1/simulation/start",
        json={
            "name": "Test O2C Run",
            "process_code": "ORDER_TO_CASH",
            "orders_per_minute": 12,
            "concurrency": 1,
            "duration_seconds": 30,
            "random_seed": 101,
        },
    )
    assert start_resp.status_code == 200
    run_key = start_resp.json()["run_key"]
    assert start_resp.json()["status"] == "RUNNING"

    pause_resp = client.post("/api/v1/simulation/pause")
    assert pause_resp.status_code == 200
    assert pause_resp.json()["status"] == "PAUSED"

    resume_resp = client.post("/api/v1/simulation/resume")
    assert resume_resp.status_code == 200
    assert resume_resp.json()["status"] == "RUNNING"

    stop_resp = client.post("/api/v1/simulation/stop")
    assert stop_resp.status_code == 200
    assert stop_resp.json()["status"] == "STOPPED"
    assert stop_resp.json()["run_key"] == run_key

    hist_resp = client.get("/api/v1/simulation/history")
    assert hist_resp.status_code == 200
    assert any(r["run_key"] == run_key for r in hist_resp.json())

    reset_resp = client.post("/api/v1/simulation/reset")
    assert reset_resp.status_code == 200


def test_fault_injection_lifecycle_and_auto_expiry(
    client: TestClient, migrated_db: Session
) -> None:
    cat = client.get("/api/v1/faults/catalog")
    assert cat.status_code == 200
    assert len(cat.json()["fault_types"]) >= 12

    inj = client.post(
        "/api/v1/faults/inject",
        json={
            "target_service": "payment-service",
            "fault_type": "db_operation_delay",
            "intensity": 350.0,
            "ttl_seconds": 60,
        },
    )
    assert inj.status_code == 200
    fault_id = inj.json()["fault"]["fault_id"]
    assert inj.json()["fault"]["active"] is True

    # Simulate expiry in DB and verify reconciliation marks auto_rolled_back=True
    row = migrated_db.query(FaultInjection).filter(FaultInjection.fault_id == fault_id).one()
    row.expires_at = datetime.now(UTC) - timedelta(seconds=5)
    migrated_db.commit()

    active_list = client.get("/api/v1/faults?active_only=true")
    assert active_list.status_code == 200
    assert all(f["fault_id"] != fault_id for f in active_list.json())

    all_list = client.get("/api/v1/faults?active_only=false")
    matched = [f for f in all_list.json() if f["fault_id"] == fault_id][0]
    assert matched["auto_rolled_back"] is True

    # Test manual deactivation & emergency reset
    inj2 = client.post(
        "/api/v1/faults/inject",
        json={
            "target_service": "warehouse-service",
            "fault_type": "warehouse_delay",
            "intensity": 200.0,
        },
    )
    fid2 = inj2.json()["fault"]["fault_id"]
    deact = client.post(f"/api/v1/faults/{fid2}/deactivate")
    assert deact.status_code == 200
    assert deact.json()["active"] is False

    reset_all = client.post("/api/v1/faults/reset-all")
    assert reset_all.status_code == 200


def test_incident_nine_state_lifecycle_and_validation(client: TestClient) -> None:
    created = client.post(
        "/api/v1/incidents",
        json={
            "title": "Synthetic payment latency test",
            "description": "Testing 9-state lifecycle transitions",
            "severity": "high",
            "priority": "P2",
            "affected_service": "payment-service",
        },
    )
    assert created.status_code == 200
    inc_key = created.json()["incident_key"]
    assert created.json()["status"] == "New"

    # Invalid jump New -> Resolved should be rejected (422)
    invalid = client.post(
        f"/api/v1/incidents/{inc_key}/transition",
        json={"to_status": "Resolved"},
    )
    assert invalid.status_code == 422

    for next_state in [
        "Acknowledged",
        "Triaged",
        "Assigned",
        "Investigating",
        "Mitigating",
        "Monitoring",
        "Resolved",
        "Closed",
    ]:
        resp = client.post(
            f"/api/v1/incidents/{inc_key}/transition",
            json={"to_status": next_state, "note": f"Moving to {next_state}"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == next_state

    c_resp = client.post(
        f"/api/v1/incidents/{inc_key}/comments",
        json={"author": "sre@northstar.sim", "body": "Verified recovery."},
    )
    assert c_resp.status_code == 200

    detail = client.get(f"/api/v1/incidents/{inc_key}")
    assert detail.status_code == 200
    assert len(detail.json()["timeline"]) >= 9
    assert len(detail.json()["comments"]) == 1


def test_payment_database_degradation_end_to_end_experiment(
    client: TestClient, migrated_db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Baseline -> DB delay fault -> anomaly -> incident -> RCA -> recover -> evaluate."""
    monkeypatch.setenv("SIMULATOR_FAULT_INJECTION_ENABLED", "true")
    monkeypatch.setenv("SIMULATOR_ENVIRONMENT_TAG", "local-sandbox")
    clear_runtime_faults()
    now = datetime.now(UTC)

    # 1. Seed realistic baseline spans (10-15 min ago)
    for i in range(6):
        migrated_db.add(
            TelemetrySpan(
                organization_id=1,
                trace_id=f"base-trace-{i:03d}",
                span_id=f"base-span-{i:03d}",
                parent_span_id=None,
                service_name="payment-service",
                operation_name="POST /payments/authorize",
                status_code="OK",
                duration_ms=42.0 + i,
                attributes_json={"http.method": "POST"},
                started_at=now - timedelta(minutes=12, seconds=i * 5),
            )
        )
    migrated_db.commit()

    # 2. Start isolated ground-truth experiment + inject payment DB delay
    exp = client.post(
        "/api/v1/experiments/start-with-fault",
        json={
            "scenario_code": "PAYMENT_DATABASE_DEGRADATION",
            "target_service": "payment-service",
            "fault_type": "db_operation_delay",
            "intensity": 50.0,
            "ttl_seconds": 120,
        },
    )
    assert exp.status_code == 200
    exp_id = exp.json()["experiment_id"]

    # Exercise the actual runtime DB delay hook in-process to verify it executes cleanly
    entry = register_runtime_fault(
        fault_id="FLT-INPROC-TEST",
        target_service="payment-service",
        fault_type="db_operation_delay",
        intensity=25.0,
        ttl_seconds=60,
    )
    assert len(list_runtime_faults("payment-service")) == 1
    apply_db_fault_hook("payment-service")
    clear_runtime_faults("payment-service")
    assert entry.fault_type == "db_operation_delay"

    # 3. Record degraded spans resulting from payment DB latency
    for i in range(5):
        migrated_db.add(
            TelemetrySpan(
                organization_id=1,
                trace_id=f"deg-trace-{i:03d}",
                span_id=f"deg-span-{i:03d}",
                parent_span_id=None,
                service_name="payment-service",
                operation_name="POST /payments/authorize",
                status_code="OK",
                duration_ms=620.0 + i * 20,
                attributes_json={"db.fault_delay_ms": 550.0},
                started_at=now - timedelta(seconds=20 - i),
            )
        )
    migrated_db.commit()

    # 4. Run anomaly detection & verify alert + incident + RCA (without reading ground truth)
    det = client.post("/api/v1/incidents/detect?recent_minutes=5")
    assert det.status_code == 200
    assert det.json()["anomalies_detected"] >= 1
    inc_key = det.json()["incident_keys"][0]

    inc_detail = client.get(f"/api/v1/incidents/{inc_key}")
    assert inc_detail.status_code == 200
    inc = inc_detail.json()["incident"]
    assert "ORDER_TO_CASH" in inc["affected_processes"]
    assert inc["rca_summary"]["suspected_causes"][0]["service"] == "payment-service"
    assert inc["rca_summary"]["suspected_causes"][0]["cause_category"] == "database_degradation"

    # 5. Recover fault -> insufficient recovery samples must return INSUFFICIENT_DATA first
    rec = client.post(f"/api/v1/experiments/{exp_id}/recover?incident_key={inc_key}")
    assert rec.status_code == 200

    ev_empty = client.post(f"/api/v1/experiments/{exp_id}/evaluate", json={"incident_key": inc_key})
    assert ev_empty.status_code == 200
    assert ev_empty.json()["verdict"] == "INSUFFICIENT_DATA"

    # 6. Record two consecutive healthy recovery windows -> PASS
    rec_base = datetime.now(UTC)
    for i in range(6):
        migrated_db.add(
            TelemetrySpan(
                organization_id=1,
                trace_id=f"rec-trace-{i:03d}",
                span_id=f"rec-span-{i:03d}",
                parent_span_id=None,
                service_name="payment-service",
                operation_name="POST /payments/authorize",
                status_code="OK",
                duration_ms=44.0 + i,
                attributes_json={"http.method": "POST"},
                started_at=rec_base + timedelta(seconds=i * 2 + 1),
            )
        )
    migrated_db.commit()

    ev = client.post(f"/api/v1/experiments/{exp_id}/evaluate", json={"incident_key": inc_key})
    assert ev.status_code == 200
    report = ev.json()
    assert report["top_1_root_cause_hit"] is True
    assert report["recovery_validation"]["sustained_recovery_confirmed"] is True
    assert report["recovery_validation"]["consecutive_healthy_windows"] >= 2
    assert report["verdict"] == "PASS"
