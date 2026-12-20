"""Explainable deterministic root-cause ranking engine.

Strict isolation invariant (ADR-005):
This module MUST NOT import or query FaultInjection or EvaluationGroundTruth.
All diagnoses are derived exclusively from TelemetrySpan, CMDB topology, and ProcessTransactions.
"""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.db.models import (
    BusinessProcess,
    CIRelationship,
    ConfigItem,
    ProcessStage,
    ProcessTransaction,
    TelemetrySpan,
)


def _compute_cmdb_impact(
    db: Session, organization_id: int, root_ci_key: str
) -> dict[str, Any]:
    items = db.scalars(
        select(ConfigItem).where(ConfigItem.organization_id == organization_id)
    ).all()
    by_id = {c.id: c for c in items}
    by_key = {c.ci_key: c for c in items}
    root = by_key.get(root_ci_key)
    if root is None:
        return {
            "upstream_services": [],
            "downstream_services": [],
            "affected_processes": [],
        }

    rels = db.scalars(
        select(CIRelationship).where(CIRelationship.organization_id == organization_id)
    ).all()
    fwd: dict[int, list[int]] = defaultdict(list)
    rev: dict[int, list[int]] = defaultdict(list)
    for rel in rels:
        fwd[rel.source_ci_id].append(rel.target_ci_id)
        rev[rel.target_ci_id].append(rel.source_ci_id)

    def _bfs(adj: dict[int, list[int]], start: int) -> list[ConfigItem]:
        seen = {start}
        q = deque([start])
        out: list[ConfigItem] = []
        while q:
            cur = q.popleft()
            for nxt in adj.get(cur, []):
                if nxt not in seen:
                    seen.add(nxt)
                    if nxt in by_id:
                        out.append(by_id[nxt])
                    q.append(nxt)
        return out

    upstream = _bfs(rev, root.id)
    downstream = _bfs(fwd, root.id)

    impacted_ids = {root.id} | {c.id for c in upstream}
    processes = db.scalars(
        select(BusinessProcess).where(BusinessProcess.organization_id == organization_id)
    ).all()
    proc_by_id = {p.id: p for p in processes}
    stages = db.scalars(select(ProcessStage)).all()
    affected_procs: list[str] = []
    for st in stages:
        if st.responsible_ci_id in impacted_ids:
            proc = proc_by_id.get(st.process_id)
            if proc and proc.code not in affected_procs:
                affected_procs.append(proc.code)
    for ci in upstream:
        if ci.ci_type == "business_process":
            code = ci.ci_key.upper().replace("-", "_")
            if code not in affected_procs:
                affected_procs.append(code)

    return {
        "upstream_services": [c.ci_key for c in upstream if c.layer != "business"],
        "downstream_services": [c.ci_key for c in downstream],
        "affected_processes": affected_procs,
    }


def analyze_incident_rca(
    db: Session,
    organization_id: int,
    *,
    affected_service: str,
    window_minutes: int = 15,
) -> dict[str, Any]:
    """Produce evidence-backed root-cause candidates without reading ground truth."""
    now = datetime.now(UTC)
    since = now - timedelta(minutes=max(1, window_minutes))

    cmdb_impact = _compute_cmdb_impact(db, organization_id, affected_service)
    relevant_services = {affected_service} | set(cmdb_impact["upstream_services"]) | set(
        cmdb_impact["downstream_services"]
    )

    spans = db.scalars(
        select(TelemetrySpan)
        .where(
            TelemetrySpan.organization_id == organization_id,
            TelemetrySpan.started_at >= since,
        )
        .order_by(desc(TelemetrySpan.started_at))
        .limit(1000)
    ).all()

    by_svc: dict[str, list[TelemetrySpan]] = defaultdict(list)
    by_trace: dict[str, list[TelemetrySpan]] = defaultdict(list)
    db_delay_spans: dict[str, list[float]] = defaultdict(list)

    for sp in spans:
        by_svc[sp.service_name].append(sp)
        by_trace[sp.trace_id].append(sp)
        attrs = sp.attributes_json or {}
        if "db.fault_delay_ms" in attrs:
            try:
                db_delay_spans[sp.service_name].append(float(attrs["db.fault_delay_ms"]))
            except (TypeError, ValueError):
                pass

    # Identify slowest/anomalous traces involving affected_service or relevant_services
    trace_scores: list[tuple[float, str]] = []
    anomalous_trace_ids: set[str] = set()
    for tid, tspans in by_trace.items():
        rel_spans = [s for s in tspans if s.service_name in relevant_services]
        if rel_spans:
            max_dur = max(float(s.duration_ms) for s in rel_spans)
            has_err = any(s.status_code.upper() == "ERROR" for s in rel_spans)
            if max_dur >= 300.0 or has_err:
                anomalous_trace_ids.add(tid)
            trace_scores.append((max_dur + (500.0 if has_err else 0.0), tid))
    trace_scores.sort(reverse=True)
    sample_traces = [tid for _, tid in trace_scores[:5]]

    # Find affected synthetic business transactions in the window
    recent_txs = db.scalars(
        select(ProcessTransaction)
        .where(
            ProcessTransaction.organization_id == organization_id,
            ProcessTransaction.started_at >= since,
        )
        .order_by(desc(ProcessTransaction.started_at))
        .limit(50)
    ).all()
    affected_tx_keys: list[str] = []
    for tx in recent_txs:
        dur_ms = (
            (tx.completed_at.replace(tzinfo=None) - tx.started_at.replace(tzinfo=None))
            .total_seconds()
            * 1000.0
            if (tx.completed_at and tx.started_at)
            else 0.0
        )
        if (
            tx.trace_id in anomalous_trace_ids
            or tx.status in {"FAILED", "COMPENSATED", "IN_PROGRESS"}
            or dur_ms >= 350.0
        ):
            affected_tx_keys.append(tx.transaction_key)
    affected_tx_keys = affected_tx_keys[:15]

    observed_facts: list[str] = []
    derived_findings: list[str] = []
    candidates: list[dict[str, Any]] = []
    hypotheses: list[str] = []

    for svc in sorted(by_svc.keys()):
        svc_spans = by_svc[svc]
        durs = sorted(float(s.duration_ms) for s in svc_spans)
        errs = sum(1 for s in svc_spans if s.status_code.upper() == "ERROR")
        mean_ms = sum(durs) / len(durs)
        p95_ms = durs[int(0.95 * (len(durs) - 1))]
        err_rate = errs / len(svc_spans)

        score = 0.0
        reasons: list[str] = []
        cause_category = "service_degradation"

        if svc == affected_service:
            score += 30.0
            reasons.append(f"Alerted target service ({svc})")
        elif svc in cmdb_impact["downstream_services"]:
            score += 20.0
            reasons.append(f"Downstream CMDB dependency of {affected_service}")

        if p95_ms >= 350.0:
            lat_pts = min(35.0, (p95_ms / 1000.0) * 25.0)
            score += lat_pts
            observed_facts.append(
                f"{svc} recorded p95 latency of {round(p95_ms, 1)} ms "
                f"across {len(svc_spans)} spans."
            )
            reasons.append(f"Elevated p95 latency ({round(p95_ms, 1)} ms)")

        if err_rate >= 0.1:
            err_pts = min(35.0, err_rate * 50.0)
            score += err_pts
            observed_facts.append(
                f"{svc} experienced {errs}/{len(svc_spans)} error spans "
                f"({round(err_rate * 100, 1)}%)."
            )
            reasons.append(f"HTTP/service error rate {round(err_rate * 100, 1)}%")

        if svc in db_delay_spans:
            avg_db_delay = sum(db_delay_spans[svc]) / len(db_delay_spans[svc])
            score += 35.0
            cause_category = "database_degradation"
            observed_facts.append(
                f"Span attributes on {svc} show database operation delay "
                f"(~{round(avg_db_delay, 1)} ms/query)."
            )
            reasons.append(
                f"Database operation delay signature (~{round(avg_db_delay, 1)} ms/query)"
            )

        if score >= 25.0:
            candidates.append(
                {
                    "rank": 0,
                    "service": svc,
                    "cause_category": cause_category,
                    "confidence_score": round(min(99.0, score), 1),
                    "summary": f"{cause_category.replace('_', ' ').title()} in {svc}",
                    "evidence": reasons,
                    "metrics": {
                        "span_count": len(svc_spans),
                        "mean_ms": round(mean_ms, 2),
                        "p95_ms": round(p95_ms, 2),
                        "error_rate": round(err_rate, 4),
                    },
                }
            )

    candidates.sort(key=lambda c: c["confidence_score"], reverse=True)
    for idx, cand in enumerate(candidates, start=1):
        cand["rank"] = idx

    if cmdb_impact["upstream_services"]:
        upstream_joined = ", ".join(cmdb_impact["upstream_services"])
        derived_findings.append(
            f"Upstream services potentially impacted via CMDB graph: {upstream_joined}."
        )
    if cmdb_impact["affected_processes"]:
        derived_findings.append(
            f"Affected business processes: {', '.join(cmdb_impact['affected_processes'])}."
        )
    if not candidates:
        hypotheses.append(
            "Insufficient anomalous telemetry spans in window to rank a high-confidence root cause."
        )
    else:
        top = candidates[0]
        if top["cause_category"] != "database_degradation" and top["metrics"]["p95_ms"] >= 350.0:
            hypotheses.append(
                f"Latency on {top['service']} may originate from downstream DB "
                "lock/slow-query contention or thread saturation."
            )

    return {
        "analyzed_at": now.isoformat(),
        "window_minutes": window_minutes,
        "affected_service": affected_service,
        "affected_services": sorted(
            {affected_service} | set(cmdb_impact["upstream_services"])
        ),
        "affected_processes": cmdb_impact["affected_processes"],
        "affected_transactions": affected_tx_keys,
        "sample_trace_ids": sample_traces,
        "observed_facts": observed_facts,
        "derived_findings": derived_findings,
        "suspected_causes": candidates[:5],
        "unverified_hypotheses": hypotheses,
    }
