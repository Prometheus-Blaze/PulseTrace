"""Operational & Executive Analytics service (Track 5.1).

Computes all reliability, incident response, change-failure, SLO/SLA, business-process,
integration, and job metrics directly from persisted operational tables with explicit
metric definitions and zero fabricated baselines or comparison improvements.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics.detector import compute_telemetry_metrics
from backend.app.db.models import (
    Alert,
    BusinessProcess,
    BusinessUnit,
    ChangeRequest,
    ConfigItem,
    Incident,
    IntegrationMessageRecord,
    ProcessTransaction,
    ScheduledJobRun,
    Team,
)
from backend.app.services.slo_service import evaluate_slos


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


METRIC_DEFINITIONS: dict[str, str] = {
    "mttd_seconds": (
        "Mean (incident.created_at - linked_alert.first_seen_at) seconds "
        "across alert-correlated incidents."
    ),
    "mtta_seconds": (
        "Mean (incident.acknowledged_at - incident.created_at) seconds "
        "across acknowledged incidents."
    ),
    "mttr_seconds": (
        "Mean (incident.resolved_at - incident.created_at) seconds across resolved incidents."
    ),
    "incident_recurrence_rate": (
        "Share of incidents targeting a service with >1 incident or a recurring problem_key."
    ),
    "change_failure_rate": (
        "(RolledBack + Deployed incident-linked changes) / Total Deployed/RolledBack changes."
    ),
    "slo_attainment_pct": "Share of evaluated SLO objectives currently meeting target threshold.",
    "sla_compliance_pct": (
        "Share of evaluated contractual SLA objectives currently meeting target threshold."
    ),
    "business_process_completion_rate_pct": (
        "(COMPLETED ProcessTransactions / Total ProcessTransactions) * 100."
    ),
    "integration_success_rate_pct": (
        "(DELIVERED + ACKNOWLEDGED IntegrationMessageRecords / Total) * 100."
    ),
    "job_execution_success_rate_pct": (
        "(SUCCEEDED ScheduledJobRuns / Total ScheduledJobRuns) * 100."
    ),
}


def compute_operational_analytics(
    db: Session,
    org_id: int,
    *,
    window_days: int = 30,
    business_unit: str | None = None,
    process_code: str | None = None,
    service_name: str | None = None,
    team_code: str | None = None,
    severity: str | None = None,
    owner: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    since = now - timedelta(days=max(1, window_days))

    # Build BU/Team -> allowed CI services filter map
    bu_map = {
        b.code: b
        for b in db.scalars(
            select(BusinessUnit).where(BusinessUnit.organization_id == org_id)
        ).all()
    }
    team_map = {
        t.code: t for t in db.scalars(select(Team).where(Team.organization_id == org_id)).all()
    }
    cis = db.scalars(select(ConfigItem).where(ConfigItem.organization_id == org_id)).all()

    allowed_services: set[str] | None = None
    if business_unit and business_unit in bu_map:
        bu_id = bu_map[business_unit].id
        allowed_services = {c.ci_key for c in cis if c.business_unit_id == bu_id}
    if team_code and team_code in team_map:
        tid = team_map[team_code].id
        t_svcs = {c.ci_key for c in cis if c.owner_team_id == tid}
        allowed_services = t_svcs if allowed_services is None else (allowed_services & t_svcs)
    if service_name:
        allowed_services = (
            {service_name} if allowed_services is None else (allowed_services & {service_name})
        )

    # 1. Incidents
    inc_stmt = select(Incident).where(
        Incident.organization_id == org_id,
        Incident.created_at >= since,
    )
    if severity:
        inc_stmt = inc_stmt.where(Incident.severity == severity)
    if owner:
        inc_stmt = inc_stmt.where(Incident.assigned_to == owner)
    if team_code:
        inc_stmt = inc_stmt.where(Incident.assigned_team == team_code)
    incidents = db.scalars(inc_stmt).all()
    if allowed_services is not None:
        incidents = [i for i in incidents if i.affected_service in allowed_services]

    alerts = db.scalars(
        select(Alert).where(
            Alert.organization_id == org_id,
            Alert.first_seen_at >= since,
        )
    ).all()
    alert_by_inc: dict[int, list[Alert]] = defaultdict(list)
    for a in alerts:
        if a.incident_id is not None:
            alert_by_inc[a.incident_id].append(a)

    mttd_vals: list[float] = []
    mtta_vals: list[float] = []
    mttr_vals: list[float] = []
    sev_dist: dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    svc_inc_counts: dict[str, int] = defaultdict(int)
    team_workload_map: dict[str, dict[str, int]] = defaultdict(
        lambda: {"open": 0, "resolved": 0, "total": 0}
    )

    for inc in incidents:
        sev_dist[inc.severity] = sev_dist.get(inc.severity, 0) + 1
        svc_inc_counts[inc.affected_service] += 1
        t_key = inc.assigned_team or "unassigned"
        team_workload_map[t_key]["total"] += 1
        if inc.status in {"Resolved", "Closed"}:
            team_workload_map[t_key]["resolved"] += 1
        else:
            team_workload_map[t_key]["open"] += 1

        c_ts = _ensure_utc(inc.created_at)
        linked_alerts = alert_by_inc.get(inc.id, [])
        if linked_alerts:
            earliest_alert = min(_ensure_utc(a.first_seen_at) for a in linked_alerts)
            mttd_vals.append(max(0.0, (c_ts - earliest_alert).total_seconds()))
        if inc.acknowledged_at is not None:
            mtta_vals.append(max(0.0, (_ensure_utc(inc.acknowledged_at) - c_ts).total_seconds()))
        if inc.resolved_at is not None:
            mttr_vals.append(max(0.0, (_ensure_utc(inc.resolved_at) - c_ts).total_seconds()))

    recurring_cnt = sum(
        1 for i in incidents if bool(i.problem_key) or svc_inc_counts.get(i.affected_service, 0) > 1
    )
    recurrence_rate = round(recurring_cnt / len(incidents), 4) if incidents else 0.0

    # 2. Changes & Change Failure Rate
    chg_stmt = select(ChangeRequest).where(
        ChangeRequest.organization_id == org_id,
        ChangeRequest.created_at >= since,
        ChangeRequest.status.in_(["Deployed", "RolledBack"]),
    )
    changes = db.scalars(chg_stmt).all()
    if allowed_services is not None:
        changes = [c for c in changes if c.target_service in allowed_services]
    if owner:
        changes = [c for c in changes if c.owner_email == owner]
    failed_changes = sum(
        1 for c in changes if c.status == "RolledBack" or bool(c.linked_incident_keys_json)
    )
    cfr = round(failed_changes / len(changes), 4) if changes else 0.0

    # 3. Telemetry Availability & Latency Trends
    telemetry = compute_telemetry_metrics(
        db,
        org_id,
        window_minutes=min(window_days * 1440, 1440),
        service_name=service_name,
        bucket_seconds=300 if window_days >= 1 else 60,
    )
    svc_perf = telemetry["services"]
    if allowed_services is not None:
        svc_perf = [s for s in svc_perf if s["service_name"] in allowed_services]

    # 4. Business Processes
    processes = db.scalars(
        select(BusinessProcess).where(BusinessProcess.organization_id == org_id)
    ).all()
    proc_by_id = {p.id: p for p in processes}
    if business_unit and business_unit in bu_map:
        bu_id = bu_map[business_unit].id
        allowed_proc_ids = {p.id for p in processes if p.business_unit_id == bu_id}
    else:
        allowed_proc_ids = set(proc_by_id.keys())
    if process_code:
        allowed_proc_ids = {
            p.id for p in processes if p.code == process_code and p.id in allowed_proc_ids
        }

    txs = db.scalars(
        select(ProcessTransaction).where(
            ProcessTransaction.organization_id == org_id,
            ProcessTransaction.started_at >= since,
        )
    ).all()
    txs = [t for t in txs if t.process_id in allowed_proc_ids]
    proc_stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "completed": 0, "failed": 0, "compensated": 0}
    )
    for tx in txs:
        code = (
            proc_by_id[tx.process_id].code
            if tx.process_id in proc_by_id
            else f"PROC_{tx.process_id}"
        )
        proc_stats[code]["total"] += 1
        if tx.status == "COMPLETED":
            proc_stats[code]["completed"] += 1
        elif tx.status == "FAILED":
            proc_stats[code]["failed"] += 1
        elif tx.status == "COMPENSATED":
            proc_stats[code]["compensated"] += 1

    total_tx = len(txs)
    completed_tx = sum(1 for t in txs if t.status == "COMPLETED")
    failed_tx = sum(1 for t in txs if t.status in {"FAILED", "COMPENSATED"})

    # 5. Integrations & Scheduled Jobs
    msgs = db.scalars(
        select(IntegrationMessageRecord).where(
            IntegrationMessageRecord.organization_id == org_id,
            IntegrationMessageRecord.created_at >= since,
        )
    ).all()
    if allowed_services is not None:
        msgs = [
            m
            for m in msgs
            if m.source_service in allowed_services or m.target_service in allowed_services
        ]
    msg_ok = sum(1 for m in msgs if m.status in {"DELIVERED", "ACKNOWLEDGED"})
    msg_dlq = sum(1 for m in msgs if m.status in {"DLQ", "FAILED"})

    jobs = db.scalars(
        select(ScheduledJobRun).where(
            ScheduledJobRun.organization_id == org_id,
            ScheduledJobRun.started_at >= since,
        )
    ).all()
    jobs_ok = sum(1 for j in jobs if j.status == "SUCCEEDED")
    jobs_fail = sum(1 for j in jobs if j.status == "FAILED")
    job_durs = [float(j.duration_ms) for j in jobs if j.duration_ms is not None]

    # 6. SLOs & SLAs
    all_slos = evaluate_slos(db, org_id)
    if service_name:
        all_slos = [s for s in all_slos if s["target_service"] in {None, service_name}]
    if process_code:
        all_slos = [s for s in all_slos if s["process_code"] in {None, process_code}]

    eval_slos_only = [s for s in all_slos if s["objective_type"] == "SLO" and s["met"] is not None]
    eval_slas_only = [s for s in all_slos if s["objective_type"] == "SLA" and s["met"] is not None]

    return {
        "generated_at": now.isoformat(),
        "filters": {
            "window_days": window_days,
            "business_unit": business_unit,
            "process_code": process_code,
            "service_name": service_name,
            "team_code": team_code,
            "severity": severity,
            "owner": owner,
        },
        "metric_definitions": METRIC_DEFINITIONS,
        "incident_kpis": {
            "total_incidents": len(incidents),
            "open_incidents": sum(1 for i in incidents if i.status not in {"Resolved", "Closed"}),
            "resolved_incidents": sum(1 for i in incidents if i.status in {"Resolved", "Closed"}),
            "mttd_seconds": round(sum(mttd_vals) / len(mttd_vals), 2) if mttd_vals else None,
            "mtta_seconds": round(sum(mtta_vals) / len(mtta_vals), 2) if mtta_vals else None,
            "mttr_seconds": round(sum(mttr_vals) / len(mttr_vals), 2) if mttr_vals else None,
            "incident_recurrence_rate": recurrence_rate,
            "severity_distribution": sev_dist,
            "team_workload": [
                {"team": t, **counts} for t, counts in sorted(team_workload_map.items())
            ],
        },
        "slo_sla_summary": {
            "slo_attainment_pct": round(
                (sum(1 for s in eval_slos_only if s["met"]) / len(eval_slos_only)) * 100.0, 2
            )
            if eval_slos_only
            else None,
            "sla_compliance_pct": round(
                (sum(1 for s in eval_slas_only if s["met"]) / len(eval_slas_only)) * 100.0, 2
            )
            if eval_slas_only
            else None,
            "breached_count": sum(1 for s in all_slos if s["breached"]),
            "objectives": all_slos,
        },
        "change_kpis": {
            "total_deployments": len(changes),
            "failed_deployments": failed_changes,
            "change_failure_rate": cfr,
        },
        "service_performance": {
            "overall_success_rate_pct": round(telemetry["success_rate"] * 100.0, 2),
            "overall_p95_ms": telemetry["p95_ms"],
            "services": svc_perf,
            "latency_trends": telemetry["timeseries"],
        },
        "process_kpis": {
            "total_transactions": total_tx,
            "completed_transactions": completed_tx,
            "failed_or_compensated_transactions": failed_tx,
            "business_process_completion_rate_pct": round((completed_tx / total_tx) * 100.0, 2)
            if total_tx
            else None,
            "transaction_failure_rate_pct": round((failed_tx / total_tx) * 100.0, 2)
            if total_tx
            else None,
            "by_process": [
                {
                    "process_code": code,
                    **st,
                    "completion_rate_pct": round((st["completed"] / st["total"]) * 100.0, 2)
                    if st["total"]
                    else 0.0,
                }
                for code, st in sorted(proc_stats.items())
            ],
        },
        "integration_kpis": {
            "total_messages": len(msgs),
            "delivered_count": msg_ok,
            "dlq_or_failed_count": msg_dlq,
            "integration_success_rate_pct": round((msg_ok / len(msgs)) * 100.0, 2)
            if msgs
            else None,
        },
        "job_kpis": {
            "total_runs": len(jobs),
            "succeeded_count": jobs_ok,
            "failed_count": jobs_fail,
            "job_execution_success_rate_pct": round((jobs_ok / len(jobs)) * 100.0, 2)
            if jobs
            else None,
            "avg_duration_ms": round(sum(job_durs) / len(job_durs), 2) if job_durs else None,
        },
    }


def export_analytics_csv(summary: dict[str, Any]) -> str:
    """Serialize operational summary tables cleanly into downloadable RFC-4180 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Section", "Key", "Metric", "Value", "Target/Extra"])

    ik = summary["incident_kpis"]
    for k in (
        "total_incidents",
        "open_incidents",
        "resolved_incidents",
        "mttd_seconds",
        "mtta_seconds",
        "mttr_seconds",
        "incident_recurrence_rate",
    ):
        writer.writerow(["IncidentKPI", "ALL", k, ik[k], ""])

    ck = summary["change_kpis"]
    writer.writerow(["ChangeKPI", "ALL", "total_deployments", ck["total_deployments"], ""])
    writer.writerow(["ChangeKPI", "ALL", "change_failure_rate", ck["change_failure_rate"], ""])

    for s in summary["slo_sla_summary"]["objectives"]:
        writer.writerow(
            [
                s["objective_type"],
                s["slo_key"],
                s["metric_name"],
                s["actual_value"],
                f"target={s['target_value']} met={s['met']}",
            ]
        )

    for svc in summary["service_performance"]["services"]:
        writer.writerow(
            [
                "Service",
                svc["service_name"],
                "p95_ms",
                svc["p95_ms"],
                f"avail_pct={round(svc['success_rate'] * 100, 2)} spans={svc['span_count']}",
            ]
        )

    for proc in summary["process_kpis"]["by_process"]:
        writer.writerow(
            [
                "BusinessProcess",
                proc["process_code"],
                "completion_rate_pct",
                proc["completion_rate_pct"],
                f"total={proc['total']} failed={proc['failed']}",
            ]
        )
    return buf.getvalue()
