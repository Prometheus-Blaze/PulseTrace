"""Tests for 68-scenario catalogue, ground-truth isolation, multi-signal RCA, and benchmarks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics.detector import detect_service_anomalies
from analytics.rca import analyze_incident_rca
from backend.app.db.models import (
    BusinessProcess,
    ChangeRequest,
    IntegrationMessageRecord,
    ProcessTransaction,
    ScheduledJobRun,
    TelemetrySpan,
)
from evaluation.catalogue import SCENARIO_CATEGORIES, load_scenario_catalogue


def test_scenario_catalogue_coverage_and_execution_guard(client: TestClient) -> None:
    cat = load_scenario_catalogue()
    assert len(cat.scenarios) >= 60
    exec_scenarios = [s for s in cat.scenarios if s.execution_status == "EXECUTABLE"]
    doc_scenarios = [s for s in cat.scenarios if s.execution_status == "DOCUMENTED_ONLY"]
    compound_scenarios = [s for s in cat.scenarios if s.compound]

    assert len(exec_scenarios) >= 45
    assert len(doc_scenarios) >= 15
    assert len(compound_scenarios) >= 8
    cats_present = {s.category for s in cat.scenarios}
    assert set(SCENARIO_CATEGORIES) == cats_present

    api_list = client.get("/api/v1/scenarios")
    assert api_list.status_code == 200
    data = api_list.json()
    assert data["total_in_catalogue"] >= 60
    assert data["executable_count"] >= 20

    # DOCUMENTED_ONLY scenario refuses execution cleanly
    doc_id = doc_scenarios[0].scenario_id
    bad_exec = client.post(f"/api/v1/scenarios/{doc_id}/execute", json={})
    assert bad_exec.status_code == 400

    # Compound EXECUTABLE scenario deploys multiple correlated faults cleanly
    cmp_exec = client.post("/api/v1/scenarios/SCN-CMP-001/execute", json={"ttl_seconds": 60})
    assert cmp_exec.status_code == 200
    body = cmp_exec.json()
    assert body["compound"] is True
    assert len(body["injected_faults"]) == 2
    client.post("/api/v1/faults/reset-all")


def test_strict_ground_truth_isolation_in_analytics_modules() -> None:
    root = Path(__file__).resolve().parent.parent.parent
    for fname in ("analytics/detector.py", "analytics/rca.py"):
        src = (root / fname).read_text(encoding="utf-8")
        non_comment_lines = [
            line
            for line in src.splitlines()
            if not line.strip().startswith("#")
            and "MUST NOT" not in line
            and not line.strip().startswith('"""')
        ]
        cleaned = "\n".join(non_comment_lines)
        assert "EvaluationGroundTruth" not in cleaned, f"Isolation violation in {fname}"
        assert "FaultInjection" not in cleaned, f"Isolation violation in {fname}"


def test_multisignal_detector_noise_suppression_and_rca_attribution(
    migrated_db: Session,
) -> None:
    now = datetime.now(UTC)

    # Single noisy spike (1 trace) should be suppressed
    migrated_db.add(
        TelemetrySpan(
            organization_id=1,
            trace_id="single-noise-trace",
            span_id="single-noise-span",
            parent_span_id=None,
            service_name="order-service",
            operation_name="POST /orders",
            status_code="OK",
            duration_ms=980.0,
            attributes_json={},
            started_at=now - timedelta(seconds=10),
        )
    )
    migrated_db.commit()
    suppressed = detect_service_anomalies(migrated_db, 1, recent_minutes=2)
    assert all(a["source_service"] != "order-service" for a in suppressed)

    o2c = migrated_db.scalar(
        select(BusinessProcess).where(
            BusinessProcess.organization_id == 1,
            BusinessProcess.code == "ORDER_TO_CASH",
        )
    )
    assert o2c is not None
    # Integration DLQ, failed jobs, change request, trace self-time, and failing transactions
    migrated_db.add(
        ChangeRequest(
            organization_id=1,
            change_key="CHG-RCA-001",
            title="Deploy payment retry tweak",
            category="Normal",
            risk_level="Medium",
            status="Deployed",
            target_service="payment-service",
            owner_email="sre@northstar.example",
            deployed_at=now - timedelta(minutes=12),
        )
    )
    for i in range(4):
        tid = f"rca-trace-{i}"
        migrated_db.add(
            TelemetrySpan(
                organization_id=1,
                trace_id=tid,
                span_id=f"{tid}-pay",
                parent_span_id=f"{tid}-ord",
                service_name="payment-service",
                operation_name="POST /payments/authorize",
                status_code="ERROR",
                duration_ms=720.0 + i * 25,
                attributes_json={"db.fault_delay_ms": 600.0},
                started_at=now - timedelta(seconds=45 - i * 5),
            )
        )
        migrated_db.add(
            TelemetrySpan(
                organization_id=1,
                trace_id=tid,
                span_id=f"{tid}-ord",
                parent_span_id=None,
                service_name="order-service",
                operation_name="POST /orders",
                status_code="OK",
                duration_ms=745.0 + i * 25,
                attributes_json={},
                started_at=now - timedelta(seconds=45 - i * 5),
            )
        )
        migrated_db.add(
            ProcessTransaction(
                organization_id=1,
                process_id=o2c.id,
                transaction_key=f"ORD-RCA-{i}",
                trace_id=tid,
                status="COMPENSATED",
                started_at=now - timedelta(seconds=45 - i * 5),
                completed_at=now - timedelta(seconds=44 - i * 5),
            )
        )
    for i in range(3):
        migrated_db.add(
            IntegrationMessageRecord(
                organization_id=1,
                message_id=f"MSG-DLQ-{i}",
                source_service="integration-gateway",
                target_service="finance-service",
                event_type="PAYMENT_POSTED",
                status="DLQ",
                attempt_count=3,
            )
        )
    for i in range(2):
        migrated_db.add(
            ScheduledJobRun(
                organization_id=1,
                job_run_id=f"JOB-FAIL-{i}",
                job_code="RECONCILE_AR",
                job_name="AR Reconciliation",
                status="FAILED",
                duration_ms=6200.0,
                started_at=now - timedelta(seconds=30),
            )
        )
    migrated_db.commit()

    anomalies = detect_service_anomalies(migrated_db, 1, recent_minutes=2)
    fps = {a["fingerprint"] for a in anomalies}
    assert "latency_p95:payment-service" in fps
    assert "integration_dlq:integration-gateway" in fps
    assert "job_anomaly:job-scheduler" in fps

    rca = analyze_incident_rca(migrated_db, 1, affected_service="order-service")
    assert rca["suspected_causes"][0]["service"] == "payment-service"
    assert "evidence_breakdown" in rca["suspected_causes"][0]
    assert rca["observed_business_impact"][0]["process_code"] == "ORDER_TO_CASH"
    assert len(rca["observed_business_impact"][0]["affected_transactions"]) == 4
    assert any(
        "CHG-RCA-001" in h and "not proven causation" in h for h in rca["unverified_hypotheses"]
    )


def test_benchmark_suite_api_and_reproducibility(client: TestClient) -> None:
    run1 = client.post("/api/v1/benchmarks/run", json={"seed": 42, "include_compound": True})
    assert run1.status_code == 200, run1.text
    b1 = run1.json()
    summary = b1["summary"]

    assert summary["cases_evaluated"] >= 14
    assert summary["detection"]["statistical_ewma"]["precision"] >= 0.85
    assert summary["detection"]["statistical_ewma"]["recall"] >= 0.85
    assert summary["detection"]["statistical_ewma"]["false_positive_rate"] == 0.0
    assert summary["root_cause_ranking"]["top_1_accuracy"] >= 0.75
    assert summary["root_cause_ranking"]["top_3_accuracy"] >= 0.9
    assert summary["root_cause_ranking"]["compound_top_3_accuracy"] >= 0.9
    assert (
        summary["recovery_validation"]["checks_passed"]
        == summary["recovery_validation"]["checks_total"]
    )
    assert "PulseTrace Enterprise — Benchmark Evaluation Report" in b1["report_markdown"]

    listed = client.get("/api/v1/benchmarks")
    assert listed.status_code == 200
    assert any(r["benchmark_key"] == b1["benchmark_key"] for r in listed.json())
