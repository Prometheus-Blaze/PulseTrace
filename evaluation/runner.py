"""Post-hoc experiment evaluation comparing RCA findings against isolated ground truth."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics.detector import compute_telemetry_metrics
from backend.app.db.models import EvaluationGroundTruth, Incident


def record_experiment_start(
    db: Session,
    organization_id: int,
    *,
    experiment_id: str,
    scenario_code: str,
    injected_service: str,
    injected_fault_type: str,
    injected_params: dict[str, Any],
    baseline_metrics: dict[str, Any],
) -> EvaluationGroundTruth:
    row = EvaluationGroundTruth(
        organization_id=organization_id,
        experiment_id=experiment_id,
        scenario_code=scenario_code,
        injected_service=injected_service,
        injected_fault_type=injected_fault_type,
        injected_params_json=injected_params,
        baseline_metrics_json=baseline_metrics,
        status="RUNNING",
        started_at=datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def mark_fault_injected(
    db: Session, organization_id: int, experiment_id: str
) -> EvaluationGroundTruth | None:
    row = db.scalar(
        select(EvaluationGroundTruth).where(
            EvaluationGroundTruth.organization_id == organization_id,
            EvaluationGroundTruth.experiment_id == experiment_id,
        )
    )
    if row is None:
        return None
    row.fault_injected_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    return row


def mark_fault_removed(
    db: Session, organization_id: int, experiment_id: str, *, incident_key: str | None = None
) -> EvaluationGroundTruth | None:
    row = db.scalar(
        select(EvaluationGroundTruth).where(
            EvaluationGroundTruth.organization_id == organization_id,
            EvaluationGroundTruth.experiment_id == experiment_id,
        )
    )
    if row is None:
        return None
    row.fault_removed_at = datetime.now(UTC)
    if incident_key:
        row.incident_key = incident_key
    db.commit()
    db.refresh(row)
    return row


def evaluate_experiment(
    db: Session,
    organization_id: int,
    *,
    experiment_id: str,
    incident_key: str | None = None,
) -> dict[str, Any]:
    """Compare PulseTrace's independent RCA & recovery telemetry against isolated ground truth."""
    gt = db.scalar(
        select(EvaluationGroundTruth).where(
            EvaluationGroundTruth.organization_id == organization_id,
            EvaluationGroundTruth.experiment_id == experiment_id,
        )
    )
    if gt is None:
        raise ValueError(f"Experiment {experiment_id} not found.")

    inc_key = incident_key or gt.incident_key
    incident = (
        db.scalar(
            select(Incident).where(
                Incident.organization_id == organization_id,
                Incident.incident_key == inc_key,
            )
        )
        if inc_key
        else None
    )

    rca = (incident.rca_summary_json or {}) if incident else {}
    candidates = rca.get("suspected_causes", [])
    top1_service = candidates[0]["service"] if candidates else None
    top3_services = [c["service"] for c in candidates[:3]]

    top1_hit = top1_service == gt.injected_service
    top3_hit = gt.injected_service in top3_services

    recovery_metrics = compute_telemetry_metrics(
        db,
        organization_id,
        window_minutes=2,
        service_name=gt.injected_service,
        since_override=gt.fault_removed_at,
    )
    baseline_p95 = float(gt.baseline_metrics_json.get("p95_ms", 0.0))
    recovered_p95 = float(recovery_metrics.get("p95_ms", 0.0))

    detection_latency_s: float | None = None
    if incident and gt.fault_injected_at:
        inc_ts = (
            incident.created_at.replace(tzinfo=UTC)
            if incident.created_at.tzinfo is None
            else incident.created_at
        )
        inj_ts = (
            gt.fault_injected_at.replace(tzinfo=UTC)
            if gt.fault_injected_at.tzinfo is None
            else gt.fault_injected_at
        )
        detection_latency_s = round(max(0.0, (inc_ts - inj_ts).total_seconds()), 2)

    report = {
        "experiment_id": gt.experiment_id,
        "scenario_code": gt.scenario_code,
        "evaluated_at": datetime.now(UTC).isoformat(),
        "ground_truth": {
            "injected_service": gt.injected_service,
            "injected_fault_type": gt.injected_fault_type,
            "injected_params": gt.injected_params_json,
            "fault_injected_at": gt.fault_injected_at.isoformat()
            if gt.fault_injected_at
            else None,
            "fault_removed_at": gt.fault_removed_at.isoformat() if gt.fault_removed_at else None,
        },
        "incident_key": inc_key,
        "incident_status": incident.status if incident else None,
        "detection_latency_s": detection_latency_s,
        "top_1_root_cause_hit": top1_hit,
        "top_3_root_cause_hit": top3_hit,
        "ranked_candidates": candidates,
        "affected_processes": rca.get("affected_processes", []),
        "affected_transactions_count": len(rca.get("affected_transactions", [])),
        "sample_trace_ids": rca.get("sample_trace_ids", []),
        "baseline_metrics": gt.baseline_metrics_json,
        "post_recovery_metrics": {
            "p50_ms": recovery_metrics.get("p50_ms", 0.0),
            "p95_ms": recovered_p95,
            "error_rate": recovery_metrics.get("error_rate", 0.0),
            "span_count": recovery_metrics.get("total_spans", 0),
        },
        "latency_delta_vs_baseline_ms": round(recovered_p95 - baseline_p95, 2),
        "verdict": "PASS" if (incident is not None and top1_hit) else "PARTIAL",
    }

    gt.status = "COMPLETED"
    gt.completed_at = datetime.now(UTC)
    gt.incident_key = inc_key
    gt.evaluation_report_json = report
    db.commit()
    db.refresh(gt)
    return report
