"""Deterministic telemetry aggregation and anomaly detection.

Strict isolation invariant (ADR-005):
This module MUST NOT import or query FaultInjection or EvaluationGroundTruth.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.db.models import Alert, TelemetrySpan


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
) -> dict[str, Any]:
    """Compute real throughput, p50/p95/p99 latency, error rate, and time-series buckets."""
    now = datetime.now(UTC)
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
        )
        .order_by(TelemetrySpan.started_at)
    )
    if service_name:
        stmt = stmt.where(TelemetrySpan.service_name == service_name)
    spans = db.scalars(stmt).all()

    by_service: dict[str, list[TelemetrySpan]] = defaultdict(list)
    buckets: dict[int, list[TelemetrySpan]] = defaultdict(list)
    all_durations: list[float] = []
    all_errors = 0

    for sp in spans:
        by_service[sp.service_name].append(sp)
        dur = float(sp.duration_ms)
        all_durations.append(dur)
        if sp.status_code.upper() == "ERROR":
            all_errors += 1
        ts = _ensure_utc(sp.started_at).timestamp()
        b_key = int(ts // bucket_seconds) * bucket_seconds
        buckets[b_key].append(sp)

    all_durations.sort()
    total_spans = len(spans)
    error_rate = round(all_errors / total_spans, 4) if total_spans else 0.0
    throughput_rpm = round(total_spans / max(window_minutes, 1), 2)

    service_summaries: list[dict[str, Any]] = []
    for svc, svc_spans in sorted(by_service.items()):
        durs = sorted(float(s.duration_ms) for s in svc_spans)
        errs = sum(1 for s in svc_spans if s.status_code.upper() == "ERROR")
        count = len(svc_spans)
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
                "error_count": errs,
                "error_rate": err_r,
                "success_rate": round(1.0 - err_r, 4),
                "throughput_rpm": round(count / max(window_minutes, 1), 2),
                "mean_ms": round(sum(durs) / count, 2) if count else 0.0,
                "p50_ms": _percentile(durs, 50),
                "p95_ms": p95,
                "p99_ms": _percentile(durs, 99) if count >= 5 else None,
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
                "request_count": cnt,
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
        "error_count": all_errors,
        "error_rate": error_rate,
        "success_rate": round(1.0 - error_rate, 4) if total_spans else 1.0,
        "throughput_rpm": throughput_rpm,
        "mean_ms": round(sum(all_durations) / total_spans, 2) if total_spans else 0.0,
        "p50_ms": _percentile(all_durations, 50),
        "p95_ms": _percentile(all_durations, 95),
        "p99_ms": _percentile(all_durations, 99) if total_spans >= 5 else None,
        "services": service_summaries,
        "timeseries": timeseries,
    }


def detect_service_anomalies(
    db: Session,
    organization_id: int,
    *,
    recent_minutes: int = 2,
    baseline_minutes: int = 30,
) -> list[dict[str, Any]]:
    """Compare recent telemetry against rolling baseline to flag latency/error anomalies."""
    now = datetime.now(UTC)
    recent_since = now - timedelta(minutes=max(1, recent_minutes))
    baseline_since = now - timedelta(minutes=max(recent_minutes + 2, baseline_minutes))

    recent_spans = db.scalars(
        select(TelemetrySpan)
        .where(
            TelemetrySpan.organization_id == organization_id,
            TelemetrySpan.started_at >= recent_since,
        )
        .order_by(desc(TelemetrySpan.started_at))
    ).all()

    baseline_spans = db.scalars(
        select(TelemetrySpan).where(
            TelemetrySpan.organization_id == organization_id,
            TelemetrySpan.started_at >= baseline_since,
            TelemetrySpan.started_at < recent_since,
        )
    ).all()

    rec_by_svc: dict[str, list[TelemetrySpan]] = defaultdict(list)
    base_by_svc: dict[str, list[TelemetrySpan]] = defaultdict(list)
    for sp in recent_spans:
        rec_by_svc[sp.service_name].append(sp)
    for sp in baseline_spans:
        base_by_svc[sp.service_name].append(sp)

    anomalies: list[dict[str, Any]] = []
    for svc, r_spans in sorted(rec_by_svc.items()):
        if len(r_spans) < 3:
            continue
        r_durs = sorted(float(s.duration_ms) for s in r_spans)
        r_p95 = _percentile(r_durs, 95)
        r_mean = sum(r_durs) / len(r_durs)
        r_errs = sum(1 for s in r_spans if s.status_code.upper() == "ERROR")
        r_err_rate = r_errs / len(r_spans)

        b_spans = base_by_svc.get(svc, [])
        if len(b_spans) >= 3:
            b_durs = sorted(float(s.duration_ms) for s in b_spans)
            b_p50 = _percentile(b_durs, 50)
            b_err_rate = sum(1 for s in b_spans if s.status_code.upper() == "ERROR") / len(b_spans)
        else:
            b_p50 = 60.0
            b_err_rate = 0.02

        lat_threshold = max(b_p50 * 4.5, 300.0)
        if r_p95 > lat_threshold:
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
                    "sample_count": len(r_spans),
                    "severity": severity,
                    "title": f"Abnormal latency spike on {svc} (p95 {round(r_p95, 1)} ms)",
                }
            )

        err_threshold = max(b_err_rate * 3.0, 0.15)
        if r_err_rate >= err_threshold and r_errs >= 2:
            severity = "critical" if r_err_rate >= 0.4 else "high"
            anomalies.append(
                {
                    "fingerprint": f"error_rate:{svc}",
                    "source_service": svc,
                    "metric_name": "http_error_rate",
                    "observed_value": round(r_err_rate, 4),
                    "threshold_value": round(err_threshold, 4),
                    "baseline_value": round(b_err_rate, 4),
                    "sample_count": len(r_spans),
                    "severity": severity,
                    "title": f"Elevated error rate on {svc} ({round(r_err_rate * 100, 1)}%)",
                }
            )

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
