"""Deterministic multi-signal telemetry aggregation and anomaly detection.

Strict isolation invariant (ADR-005):
This module MUST NOT import or query FaultInjection or EvaluationGroundTruth.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import (
    Alert,
    BusinessProcess,
    IntegrationMessageRecord,
    ProcessTransaction,
    ScheduledJobRun,
    TelemetrySpan,
)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 2)


def _ewma(values: list[float], alpha: float = 0.35) -> float:
    if not values:
        return 0.0
    acc = values[0]
    for v in values[1:]:
        acc = alpha * v + (1.0 - alpha) * acc
    return round(acc, 2)


def _stddev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / len(values)
    return round(math.sqrt(var), 2)


def _robust_std_mad(sorted_vals: list[float]) -> float:
    """MAD-based dispersion estimator resistant to trailing historical spike poisoning."""
    if len(sorted_vals) < 3:
        return _stddev(sorted_vals)
    med = _percentile(sorted_vals, 50)
    devs = sorted(abs(v - med) for v in sorted_vals)
    mad = _percentile(devs, 50)
    return round(mad * 1.4826, 2)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def compute_telemetry_metrics(
    db: Session,
    organization_id: int,
    *,
    window_minutes: int = 15,
    service_name: str | None = None,
    bucket_seconds: int = 60,
    since_override: datetime | None = None,
    until_override: datetime | None = None,
) -> dict[str, Any]:
    """Compute throughput, p50/p95/p99 latency, EWMA, sample counts, and error rates."""
    now = _ensure_utc(until_override) if until_override is not None else datetime.now(UTC)
    since = (
        _ensure_utc(since_override)
        if since_override is not None
        else now - timedelta(minutes=max(1, window_minutes))
    )

    stmt = (
        select(TelemetrySpan)
        .where(
            TelemetrySpan.organization_id == organization_id,
            TelemetrySpan.started_at >= since,
            TelemetrySpan.started_at <= now,
        )
        .order_by(TelemetrySpan.started_at)
    )
    if service_name:
        stmt = stmt.where(TelemetrySpan.service_name == service_name)
    spans = db.scalars(stmt).all()

    by_service: dict[str, list[TelemetrySpan]] = defaultdict(list)
    buckets: dict[int, list[TelemetrySpan]] = defaultdict(list)
    all_durations_chrono: list[float] = []
    all_trace_ids: set[str] = set()
    all_errors = 0

    for sp in spans:
        by_service[sp.service_name].append(sp)
        all_trace_ids.add(sp.trace_id)
        dur = float(sp.duration_ms)
        all_durations_chrono.append(dur)
        if sp.status_code.upper() == "ERROR":
            all_errors += 1
        ts = _ensure_utc(sp.started_at).timestamp()
        b_key = int(ts // bucket_seconds) * bucket_seconds
        buckets[b_key].append(sp)

    tx_stmt = select(ProcessTransaction.id).where(
        ProcessTransaction.organization_id == organization_id,
        ProcessTransaction.started_at >= since,
        ProcessTransaction.started_at <= now,
    )
    tx_count = len(db.scalars(tx_stmt).all())

    all_durations = sorted(all_durations_chrono)
    total_spans = len(spans)
    independent_traces = len(all_trace_ids)
    effective_minutes = max((now - since).total_seconds() / 60.0, 0.25)
    error_rate = round(all_errors / total_spans, 4) if total_spans else 0.0
    throughput_rpm = round(independent_traces / effective_minutes, 2) if independent_traces else 0.0

    service_summaries: list[dict[str, Any]] = []
    for svc, svc_spans in sorted(by_service.items()):
        chrono_durs = [float(s.duration_ms) for s in svc_spans]
        durs = sorted(chrono_durs)
        svc_traces = {s.trace_id for s in svc_spans}
        errs = sum(1 for s in svc_spans if s.status_code.upper() == "ERROR")
        count = len(svc_spans)
        trace_cnt = len(svc_traces)
        err_r = round(errs / count, 4) if count else 0.0
        p95 = _percentile(durs, 95)
        status = "operational"
        if err_r >= 0.25 or p95 >= 1500.0:
            status = "critical"
        elif err_r >= 0.08 or p95 >= 400.0:
            status = "degraded"
        service_summaries.append(
            {
                "service_name": svc,
                "span_count": count,
                "independent_trace_count": trace_cnt,
                "error_count": errs,
                "error_rate": err_r,
                "success_rate": round(1.0 - err_r, 4),
                "throughput_rpm": round(trace_cnt / effective_minutes, 2),
                "mean_ms": round(sum(durs) / count, 2) if count else 0.0,
                "ewma_ms": _ewma(chrono_durs),
                "stddev_ms": _stddev(chrono_durs),
                "p50_ms": _percentile(durs, 50),
                "p95_ms": p95 if trace_cnt >= 3 or count >= 3 else _percentile(durs, 95),
                "p99_ms": _percentile(durs, 99) if trace_cnt >= 5 else None,
                "sample_sufficient": trace_cnt >= 3,
                "status": status,
            }
        )

    timeseries: list[dict[str, Any]] = []
    for b_ts in sorted(buckets.keys()):
        b_spans = buckets[b_ts]
        durs = sorted(float(s.duration_ms) for s in b_spans)
        errs = sum(1 for s in b_spans if s.status_code.upper() == "ERROR")
        cnt = len(b_spans)
        timeseries.append(
            {
                "timestamp": datetime.fromtimestamp(b_ts, tz=UTC).isoformat(),
                "request_count": len({s.trace_id for s in b_spans}),
                "span_count": cnt,
                "error_count": errs,
                "error_rate": round(errs / cnt, 4) if cnt else 0.0,
                "mean_ms": round(sum(durs) / cnt, 2) if cnt else 0.0,
                "p50_ms": _percentile(durs, 50),
                "p95_ms": _percentile(durs, 95),
            }
        )

    return {
        "window_minutes": window_minutes,
        "generated_at": now.isoformat(),
        "total_spans": total_spans,
        "independent_trace_count": independent_traces,
        "business_transaction_count": tx_count,
        "sample_sufficient_for_p95": independent_traces >= 3,
        "sample_sufficient_for_p99": independent_traces >= 5,
        "error_count": all_errors,
        "error_rate": error_rate,
        "success_rate": round(1.0 - error_rate, 4) if total_spans else 1.0,
        "throughput_rpm": throughput_rpm,
        "mean_ms": round(sum(all_durations) / total_spans, 2) if total_spans else 0.0,
        "ewma_ms": _ewma(all_durations_chrono),
        "stddev_ms": _stddev(all_durations_chrono),
        "p50_ms": _percentile(all_durations, 50),
        "p95_ms": _percentile(all_durations, 95),
        "p99_ms": _percentile(all_durations, 99) if independent_traces >= 5 else None,
        "services": service_summaries,
        "timeseries": timeseries,
    }


def detect_service_anomalies(
    db: Session,
    organization_id: int,
    *,
    recent_minutes: int = 2,
    baseline_minutes: int = 30,
    min_independent_traces: int = 2,
) -> list[dict[str, Any]]:
    """Multi-signal detection (EWMA, stddev, noise gate, jobs, integrations)."""
    t_start = time.perf_counter()
    now = datetime.now(UTC)
    recent_since = now - timedelta(minutes=max(1, recent_minutes))
    baseline_since = now - timedelta(minutes=max(recent_minutes + 2, baseline_minutes))
    midpoint = recent_since + (now - recent_since) / 2

    recent_spans = db.scalars(
        select(TelemetrySpan)
        .where(
            TelemetrySpan.organization_id == organization_id,
            TelemetrySpan.started_at >= recent_since,
        )
        .order_by(TelemetrySpan.started_at)
    ).all()

    baseline_spans = db.scalars(
        select(TelemetrySpan)
        .where(
            TelemetrySpan.organization_id == organization_id,
            TelemetrySpan.started_at >= baseline_since,
            TelemetrySpan.started_at < recent_since,
        )
        .order_by(TelemetrySpan.started_at)
    ).all()

    rec_by_svc: dict[str, list[TelemetrySpan]] = defaultdict(list)
    base_by_svc: dict[str, list[TelemetrySpan]] = defaultdict(list)
    for sp in recent_spans:
        rec_by_svc[sp.service_name].append(sp)
    for sp in baseline_spans:
        base_by_svc[sp.service_name].append(sp)

    anomalies: list[dict[str, Any]] = []
    for svc, r_spans in sorted(rec_by_svc.items()):
        r_traces = {s.trace_id for s in r_spans}
        # Anti-false-positive sufficiency gate: require minimum independent traces or spans
        if len(r_spans) < 3 or len(r_traces) < min_independent_traces:
            continue

        r_chrono = [float(s.duration_ms) for s in r_spans]
        r_durs = sorted(r_chrono)
        r_p95 = _percentile(r_durs, 95)
        r_mean = sum(r_durs) / len(r_durs)
        r_ewma = _ewma(r_chrono)
        r_errs = sum(1 for s in r_spans if s.status_code.upper() == "ERROR")
        r_err_rate = r_errs / len(r_spans)

        # Count how many half-windows exhibit degraded samples
        w1 = [s for s in r_spans if _ensure_utc(s.started_at) < midpoint]
        w2 = [s for s in r_spans if _ensure_utc(s.started_at) >= midpoint]
        sustained_windows = sum(
            1
            for win in (w1, w2)
            if win
            and (
                max(float(s.duration_ms) for s in win) >= 300.0
                or any(s.status_code.upper() == "ERROR" for s in win)
            )
        )

        b_spans = base_by_svc.get(svc, [])
        b_traces = {s.trace_id for s in b_spans}
        if len(b_spans) >= 3 and len(b_traces) >= 2:
            b_chrono = [float(s.duration_ms) for s in b_spans]
            b_durs = sorted(b_chrono)
            b_p50 = _percentile(b_durs, 50)
            b_std = _robust_std_mad(b_durs)
            b_err_rate = sum(1 for s in b_spans if s.status_code.upper() == "ERROR") / len(b_spans)
            b_rpm = len(b_traces) / max(baseline_minutes - recent_minutes, 1)
            lat_floor = 450.0
        else:
            r_p25 = _percentile(r_durs, 25)
            b_p50 = max(60.0, r_p25) if (len(r_durs) >= 6 and r_p25 >= 200.0) else 60.0
            b_std = 20.0
            b_err_rate = 0.02
            b_rpm = 12.0
            lat_floor = 450.0
            if svc == "api-gateway":
                lat_floor = 2500.0

        lat_threshold = max(b_p50 * 4.0, b_p50 + 4.0 * max(b_std, 15.0), lat_floor)
        anomalous_lat_traces = {s.trace_id for s in r_spans if float(s.duration_ms) > lat_threshold}
        if (r_p95 > lat_threshold or (r_ewma > lat_threshold and len(r_traces) >= 3)) and len(
            anomalous_lat_traces
        ) >= min_independent_traces:
            severity = "critical" if r_p95 > max(lat_threshold * 1.8, 900.0) else "high"
            anomalies.append(
                {
                    "fingerprint": f"latency_p95:{svc}",
                    "source_service": svc,
                    "metric_name": "p95_latency_ms",
                    "observed_value": round(r_p95, 2),
                    "threshold_value": round(lat_threshold, 2),
                    "baseline_value": round(b_p50, 2),
                    "mean_ms": round(r_mean, 2),
                    "ewma_ms": r_ewma,
                    "independent_trace_count": len(r_traces),
                    "sample_count": len(r_spans),
                    "severity": severity,
                    "title": (
                        f"Abnormal latency spike on {svc} "
                        f"(p95 {round(r_p95, 1)} ms, EWMA {r_ewma} ms)"
                    ),
                    "explanation": {
                        "signal_type": "latency",
                        "ewma_ms": r_ewma,
                        "baseline_median_ms": round(b_p50, 2),
                        "baseline_std_ms": round(b_std, 2),
                        "independent_trace_count": len(r_traces),
                        "anomalous_trace_count": len(anomalous_lat_traces),
                        "sustained_windows": sustained_windows,
                        "rationale": (
                            f"Observed p95={round(r_p95, 1)}ms across "
                            f"{len(anomalous_lat_traces)}/{len(r_traces)} traces "
                            f"exceed rolling threshold {round(lat_threshold, 1)}ms."
                        ),
                    },
                }
            )

        err_threshold = max(b_err_rate * 3.0, 0.15)
        err_traces = {s.trace_id for s in r_spans if s.status_code.upper() == "ERROR"}
        if (
            r_err_rate >= err_threshold
            and r_errs >= 2
            and len(err_traces) >= min_independent_traces
        ):
            severity = "critical" if r_err_rate >= 0.4 else "high"
            anomalies.append(
                {
                    "fingerprint": f"error_rate:{svc}",
                    "source_service": svc,
                    "metric_name": "http_error_rate",
                    "observed_value": round(r_err_rate, 4),
                    "threshold_value": round(err_threshold, 4),
                    "baseline_value": round(b_err_rate, 4),
                    "independent_trace_count": len(r_traces),
                    "sample_count": len(r_spans),
                    "severity": severity,
                    "title": f"Elevated error rate on {svc} ({round(r_err_rate * 100, 1)}%)",
                    "explanation": {
                        "signal_type": "error_rate",
                        "baseline_error_rate": round(b_err_rate, 4),
                        "independent_trace_count": len(r_traces),
                        "sustained_windows": sustained_windows,
                        "rationale": (
                            f"Error ratio {round(r_err_rate * 100, 1)}% "
                            f"({r_errs}/{len(r_spans)} spans) "
                            f"exceeds threshold {round(err_threshold * 100, 1)}%."
                        ),
                    },
                }
            )

        # Traffic surge anomaly (suppress false alerts when baseline RPM is noisy)
        r_rpm = len(r_traces) / max(recent_minutes, 1)
        surge_threshold = max(b_rpm * 3.5, 45.0)
        if len(b_traces) >= 6 and len(r_traces) >= 12 and r_rpm > surge_threshold:
            anomalies.append(
                {
                    "fingerprint": f"traffic_surge:{svc}",
                    "source_service": svc,
                    "metric_name": "throughput_rpm",
                    "observed_value": round(r_rpm, 2),
                    "threshold_value": round(surge_threshold, 2),
                    "baseline_value": round(b_rpm, 2),
                    "independent_trace_count": len(r_traces),
                    "sample_count": len(r_spans),
                    "severity": "medium",
                    "title": (
                        f"Traffic surge detected on {svc} "
                        f"({round(r_rpm, 1)} rpm vs {round(b_rpm, 1)} baseline)"
                    ),
                    "explanation": {
                        "signal_type": "traffic_surge",
                        "independent_trace_count": len(r_traces),
                        "rationale": (
                            f"Trace rate {round(r_rpm, 1)}/min exceeds 3.5x baseline "
                            f"{round(b_rpm, 1)}/min."
                        ),
                    },
                }
            )

    # Integration delivery & DLQ anomaly signal
    rec_msgs = db.scalars(
        select(IntegrationMessageRecord).where(
            IntegrationMessageRecord.organization_id == organization_id,
            IntegrationMessageRecord.updated_at >= recent_since,
        )
    ).all()
    if len(rec_msgs) >= 3:
        dlq_or_fail = [m for m in rec_msgs if m.status in {"DLQ", "FAILED"}]
        fail_ratio = len(dlq_or_fail) / len(rec_msgs)
        if len(dlq_or_fail) >= 2 and fail_ratio >= 0.25:
            anomalies.append(
                {
                    "fingerprint": "integration_dlq:integration-gateway",
                    "source_service": "integration-gateway",
                    "metric_name": "integration_failure_rate",
                    "observed_value": round(fail_ratio, 4),
                    "threshold_value": 0.25,
                    "baseline_value": 0.02,
                    "sample_count": len(rec_msgs),
                    "severity": "high" if fail_ratio < 0.6 else "critical",
                    "title": (
                        f"Integration delivery/DLQ failures elevated "
                        f"({len(dlq_or_fail)}/{len(rec_msgs)})"
                    ),
                    "explanation": {
                        "signal_type": "integration_dlq",
                        "dlq_count": len(dlq_or_fail),
                        "rationale": (
                            f"{len(dlq_or_fail)} integration messages entered DLQ/FAILED state."
                        ),
                    },
                }
            )

    # Scheduled job execution & duration anomaly signal
    rec_jobs = db.scalars(
        select(ScheduledJobRun).where(
            ScheduledJobRun.organization_id == organization_id,
            ScheduledJobRun.started_at >= recent_since,
        )
    ).all()
    if len(rec_jobs) >= 2:
        bad_jobs = [
            j
            for j in rec_jobs
            if j.status in {"FAILED", "DELAYED"} or (j.duration_ms or 0.0) >= 4000.0
        ]
        if bad_jobs:
            anomalies.append(
                {
                    "fingerprint": "job_anomaly:job-scheduler",
                    "source_service": "job-scheduler",
                    "metric_name": "job_anomaly_count",
                    "observed_value": float(len(bad_jobs)),
                    "threshold_value": 1.0,
                    "baseline_value": 0.0,
                    "sample_count": len(rec_jobs),
                    "severity": "high" if any(j.status == "FAILED" for j in bad_jobs) else "medium",
                    "title": f"Scheduled job anomaly: {len(bad_jobs)} failed or delayed batch runs",
                    "explanation": {
                        "signal_type": "scheduled_job",
                        "affected_job_codes": sorted({j.job_code for j in bad_jobs}),
                        "rationale": (
                            f"Detected {len(bad_jobs)} abnormal job executions in window."
                        ),
                    },
                }
            )

    # Business-process transaction failure anomaly (emitted if not already caught)
    proc_map = {
        p.id: p.code
        for p in db.scalars(
            select(BusinessProcess).where(BusinessProcess.organization_id == organization_id)
        ).all()
    }
    rec_txs = db.scalars(
        select(ProcessTransaction).where(
            ProcessTransaction.organization_id == organization_id,
            ProcessTransaction.started_at >= recent_since,
        )
    ).all()
    tx_by_proc: dict[str, list[ProcessTransaction]] = defaultdict(list)
    for tx in rec_txs:
        tx_by_proc[proc_map.get(tx.process_id, f"PROC_{tx.process_id}")].append(tx)
    proc_owner_map = {
        "ORDER_TO_CASH": "order-service",
        "PROCURE_TO_PAY": "procurement-service",
        "RECORD_TO_REPORT": "finance-service",
        "PLAN_TO_PRODUCE": "manufacturing-service",
    }
    for proc_code, txs in sorted(tx_by_proc.items()):
        if len(txs) < 3:
            continue
        failed_txs = [t for t in txs if t.status in {"FAILED", "COMPENSATED"}]
        fail_rate = len(failed_txs) / len(txs)
        if len(failed_txs) >= 2 and fail_rate >= 0.35:
            owner_svc = proc_owner_map.get(proc_code, "order-service")
            # Avoid duplicate incident flood if service error anomaly already caught it
            if any(
                a["source_service"] == owner_svc and a["metric_name"] == "http_error_rate"
                for a in anomalies
            ):
                continue
            anomalies.append(
                {
                    "fingerprint": f"process_failure:{proc_code}",
                    "source_service": owner_svc,
                    "metric_name": "process_failure_rate",
                    "observed_value": round(fail_rate, 4),
                    "threshold_value": 0.35,
                    "baseline_value": 0.05,
                    "sample_count": len(txs),
                    "severity": "critical" if fail_rate >= 0.6 else "high",
                    "title": (
                        f"Business process {proc_code} degradation "
                        f"({round(fail_rate * 100, 1)}% failed)"
                    ),
                    "explanation": {
                        "signal_type": "business_process",
                        "process_code": proc_code,
                        "failed_transactions": len(failed_txs),
                        "rationale": (
                            f"{len(failed_txs)}/{len(txs)} transactions in {proc_code} "
                            "failed or compensated."
                        ),
                    },
                }
            )

    _ = (time.perf_counter() - t_start) * 1000.0
    return anomalies


def upsert_alert_from_anomaly(
    db: Session,
    organization_id: int,
    anomaly: dict[str, Any],
) -> tuple[Alert, bool]:
    """Deduplicate open alerts by fingerprint; returns (alert, created)."""
    now = datetime.now(UTC)
    existing = db.scalar(
        select(Alert).where(
            Alert.organization_id == organization_id,
            Alert.fingerprint == anomaly["fingerprint"],
            Alert.status.in_(["open", "acknowledged"]),
        )
    )
    if existing is not None:
        existing.observed_value = float(anomaly["observed_value"])
        existing.threshold_value = float(anomaly["threshold_value"])
        existing.occurrence_count += 1
        existing.last_seen_at = now
        existing.evidence_json = anomaly
        db.commit()
        db.refresh(existing)
        return existing, False

    count = len(db.scalars(select(Alert.id).where(Alert.organization_id == organization_id)).all())
    alert = Alert(
        organization_id=organization_id,
        alert_key=f"ALT-{now.strftime('%Y%m%d')}-{count + 1:04d}",
        fingerprint=anomaly["fingerprint"],
        source_service=anomaly["source_service"],
        title=anomaly["title"],
        severity=anomaly["severity"],
        status="open",
        metric_name=anomaly["metric_name"],
        observed_value=float(anomaly["observed_value"]),
        threshold_value=float(anomaly["threshold_value"]),
        occurrence_count=1,
        evidence_json=anomaly,
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert, True
