"""Post-hoc experiment evaluation comparing RCA findings against isolated ground truth."""

from __future__ import annotations

import random
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics.detector import compute_telemetry_metrics
from backend.app.db.models import EvaluationGroundTruth, Incident, TelemetrySpan


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _bootstrap_ci(
    values: list[float], *, seed: int = 42, iterations: int = 200
) -> dict[str, list[float]] | None:
    """Compute deterministic 95% bootstrap confidence intervals for mean and p95 latency."""
    if len(values) < 5:
        return None
    rng = random.Random(seed)
    n = len(values)
    means: list[float] = []
    p95s: list[float] = []
    for _ in range(iterations):
        sample = sorted(rng.choice(values) for _ in range(n))
        means.append(sum(sample) / n)
        p95s.append(sample[int(0.95 * (n - 1))])
    means.sort()
    p95s.sort()
    lo = int(0.025 * (iterations - 1))
    hi = int(0.975 * (iterations - 1))
    return {
        "mean_ms_95_ci": [round(means[lo], 2), round(means[hi], 2)],
        "p95_ms_95_ci": [round(p95s[lo], 2), round(p95s[hi], 2)],
    }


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


def _evaluate_recovery_windows(
    spans: list[TelemetrySpan],
    *,
    baseline_p95: float,
    baseline_err_rate: float,
    min_recovery_traces: int = 2,
) -> dict[str, Any]:
    """Verify at least two consecutive healthy recovery windows and sample sufficiency."""
    ordered = sorted(spans, key=lambda s: _ensure_utc(s.started_at))
    trace_ids = {s.trace_id for s in ordered}
    span_count = len(ordered)
    trace_count = len(trace_ids)

    if trace_count < min_recovery_traces or span_count < max(2, min_recovery_traces):
        return {
            "sample_sufficient": False,
            "consecutive_healthy_windows": 0,
            "sustained_recovery_confirmed": False,
            "independent_trace_count": trace_count,
            "span_count": span_count,
            "window_checks": [],
        }

    # Split recovery observations into two consecutive chronological halves
    t0 = _ensure_utc(ordered[0].started_at).timestamp()
    t1 = _ensure_utc(ordered[-1].started_at).timestamp()
    if t1 - t0 >= 2.0:
        mid_ts = (t0 + t1) / 2.0
        win1 = [s for s in ordered if _ensure_utc(s.started_at).timestamp() <= mid_ts]
        win2 = [s for s in ordered if _ensure_utc(s.started_at).timestamp() > mid_ts]
    else:
        mid_idx = max(1, len(ordered) // 2)
        win1 = ordered[:mid_idx]
        win2 = ordered[mid_idx:]

    lat_ceiling = max(baseline_p95 * 2.5, 300.0)
    err_ceiling = max(baseline_err_rate + 0.1, 0.15)
    window_checks: list[dict[str, Any]] = []
    healthy_streak = 0
    for idx, win in enumerate((win1, win2), start=1):
        w_traces = len({s.trace_id for s in win})
        if w_traces == 0:
            window_checks.append(
                {"window": idx, "trace_count": 0, "healthy": False, "reason": "empty_window"}
            )
            healthy_streak = 0
            continue
        w_durs = sorted(float(s.duration_ms) for s in win)
        w_p95 = w_durs[int(0.95 * (len(w_durs) - 1))]
        w_err = sum(1 for s in win if s.status_code.upper() == "ERROR") / len(win)
        is_healthy = w_p95 <= lat_ceiling and w_err <= err_ceiling
        window_checks.append(
            {
                "window": idx,
                "trace_count": w_traces,
                "p95_ms": round(w_p95, 2),
                "error_rate": round(w_err, 4),
                "healthy": is_healthy,
            }
        )
        healthy_streak = (healthy_streak + 1) if is_healthy else 0

    return {
        "sample_sufficient": True,
        "consecutive_healthy_windows": healthy_streak,
        "sustained_recovery_confirmed": healthy_streak >= 2,
        "independent_trace_count": trace_count,
        "span_count": span_count,
        "window_checks": window_checks,
    }


def evaluate_experiment(
    db: Session,
    organization_id: int,
    *,
    experiment_id: str,
    incident_key: str | None = None,
    min_recovery_traces: int = 2,
    seed: int = 42,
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

    now = datetime.now(UTC)
    recovery_since = gt.fault_removed_at or now
    recovery_metrics = compute_telemetry_metrics(
        db,
        organization_id,
        window_minutes=2,
        service_name=gt.injected_service,
        since_override=recovery_since,
    )
    recovery_spans = db.scalars(
        select(TelemetrySpan)
        .where(
            TelemetrySpan.organization_id == organization_id,
            TelemetrySpan.service_name == gt.injected_service,
            TelemetrySpan.started_at >= _ensure_utc(recovery_since),
        )
        .order_by(TelemetrySpan.started_at)
    ).all()

    baseline_p95 = float(gt.baseline_metrics_json.get("p95_ms", 0.0))
    baseline_err = float(gt.baseline_metrics_json.get("error_rate", 0.0))
    recovered_p95 = float(recovery_metrics.get("p95_ms", 0.0))

    rec_check = _evaluate_recovery_windows(
        recovery_spans,
        baseline_p95=baseline_p95,
        baseline_err_rate=baseline_err,
        min_recovery_traces=min_recovery_traces,
    )
    rec_ci = _bootstrap_ci(
        [float(s.duration_ms) for s in recovery_spans],
        seed=seed,
    )

    detection_latency_s: float | None = None
    if incident and gt.fault_injected_at:
        inc_ts = _ensure_utc(incident.created_at)
        inj_ts = _ensure_utc(gt.fault_injected_at)
        detection_latency_s = round(max(0.0, (inc_ts - inj_ts).total_seconds()), 2)

    if gt.fault_removed_at is None or not rec_check["sample_sufficient"]:
        verdict = "INSUFFICIENT_DATA"
    elif incident is not None and top1_hit and rec_check["sustained_recovery_confirmed"]:
        verdict = "PASS"
    elif incident is not None and (top3_hit or rec_check["sustained_recovery_confirmed"]):
        verdict = "PARTIAL"
    else:
        verdict = "FAIL"

    report = {
        "experiment_id": gt.experiment_id,
        "scenario_code": gt.scenario_code,
        "evaluated_at": datetime.now(UTC).isoformat(),
        "ground_truth": {
            "injected_service": gt.injected_service,
            "injected_fault_type": gt.injected_fault_type,
            "injected_params": gt.injected_params_json,
            "fault_injected_at": gt.fault_injected_at.isoformat() if gt.fault_injected_at else None,
            "fault_removed_at": gt.fault_removed_at.isoformat() if gt.fault_removed_at else None,
        },
        "incident_key": inc_key,
        "incident_status": incident.status if incident else None,
        "detection_latency_s": detection_latency_s,
        "top_1_root_cause_hit": top1_hit,
        "top_3_root_cause_hit": top3_hit,
        "ranked_candidates": candidates,
        "affected_processes": rca.get("affected_processes", []),
        "observed_business_impact": rca.get("observed_business_impact", []),
        "affected_transactions_count": len(rca.get("affected_transactions", [])),
        "sample_trace_ids": rca.get("sample_trace_ids", []),
        "baseline_metrics": gt.baseline_metrics_json,
        "post_recovery_metrics": {
            "p50_ms": recovery_metrics.get("p50_ms", 0.0),
            "p95_ms": recovered_p95,
            "error_rate": recovery_metrics.get("error_rate", 0.0),
            "span_count": recovery_metrics.get("total_spans", 0),
            "independent_trace_count": rec_check["independent_trace_count"],
            "confidence_intervals": rec_ci,
        },
        "recovery_validation": rec_check,
        "latency_delta_vs_baseline_ms": round(recovered_p95 - baseline_p95, 2),
        "verdict": verdict,
    }

    gt.status = "COMPLETED"
    gt.completed_at = datetime.now(UTC)
    gt.incident_key = inc_key
    gt.evaluation_report_json = report
    db.commit()
    db.refresh(gt)
    return report
