"""Evidence-first AI investigation assistant with strict PulseQL gating and human approval."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ai.provider import _extract_service_mention, translate_nl_to_pulseql
from ai.pulseql.ast import FilterPredicate, PulseQLQuerySpec
from ai.pulseql.compiler import compile_and_execute_pulseql
from backend.app.db.models import AIActionProposal, AuditEvent


def investigate_question(
    db: Session,
    *,
    org_id: int,
    actor_email: str,
    question: str,
    incident_key: str | None = None,
) -> dict[str, Any]:
    """Run evidence-first investigation exclusively through validated PulseQL queries."""
    translation = translate_nl_to_pulseql(question)
    primary = compile_and_execute_pulseql(
        db,
        org_id=org_id,
        actor_email=actor_email,
        spec=translation.spec,
        natural_language=question,
        ai_provider=translation.provider,
        ai_tokens_used=translation.tokens_used,
        ai_cost_usd=translation.estimated_cost_usd,
    )

    svc = _extract_service_mention(question)
    window = translation.spec.time_window_minutes
    executed_queries = [
        {
            "query_key": primary["query_key"],
            "entity": primary["entity"],
            "row_count": primary["row_count"],
            "generated_sql": primary["generated_sql"],
        }
    ]

    evidence_refs: list[dict[str, Any]] = []
    observed_facts: list[str] = []
    derived_findings: list[str] = []
    hypotheses: list[str] = []

    def _add_ev(source_type: str, target: str, ts: str, measurement: str, interp: str) -> None:
        evidence_refs.append(
            {
                "evidence_id": f"EV-{len(evidence_refs) + 1:03d}",
                "source_type": source_type,
                "service_or_process": target,
                "timestamp": ts,
                "measurement": measurement,
                "interpretation": interp,
            }
        )

    now_iso = datetime.now(UTC).isoformat()
    for row in primary["rows"][:6]:
        if primary["entity"] == "metrics":
            _add_ev(
                "metrics",
                str(row.get("service", "unknown")),
                now_iso,
                (
                    f"p95={row.get('p95_latency_ms')}ms, "
                    f"err={row.get('error_rate')}, spans={row.get('span_count')}"
                ),
                "Aggregated service latency and error profile inside query window.",
            )
            observed_facts.append(
                f"{row.get('service')} measured p95={row.get('p95_latency_ms')}ms and "
                f"error_rate={row.get('error_rate')} over {row.get('span_count')} spans."
            )
        elif primary["entity"] == "incidents":
            _add_ev(
                "incidents",
                str(row.get("service", row.get("affected_service", "unknown"))),
                str(row.get("created_at", now_iso)),
                f"{row.get('incident_key')} ({row.get('severity')}, {row.get('status')})",
                str(row.get("title", "")),
            )
            observed_facts.append(
                f"Incident {row.get('incident_key')} ({row.get('status')}) "
                f"affects {row.get('service')}."
            )
        elif primary["entity"] == "changes":
            _add_ev(
                "changes",
                str(row.get("service", "unknown")),
                str(row.get("deployed_at") or row.get("updated_at") or now_iso),
                f"{row.get('change_key')} ({row.get('status')}, risk={row.get('risk_level')})",
                str(row.get("title", "")),
            )
            hypotheses.append(
                f"Change {row.get('change_key')} targets {row.get('service')}; "
                "inspect timestamps vs anomaly onset (correlation only)."
            )
        elif primary["entity"] == "integrations":
            _add_ev(
                "integrations",
                str(row.get("service", "integration-gateway")),
                str(row.get("updated_at", now_iso)),
                (
                    f"{row.get('message_id')} status={row.get('status')} "
                    f"attempts={row.get('attempt_count')}"
                ),
                str(row.get("last_error") or row.get("event_type")),
            )
            observed_facts.append(
                f"Integration {row.get('message_id')} ({row.get('event_type')}) "
                f"status={row.get('status')}."
            )
        elif primary["entity"] == "jobs":
            _add_ev(
                "jobs",
                "job-scheduler",
                str(row.get("started_at", now_iso)),
                (
                    f"{row.get('job_code')} status={row.get('status')} "
                    f"duration={row.get('duration_ms')}ms"
                ),
                str(row.get("error_message") or row.get("job_name")),
            )
            observed_facts.append(
                f"Job {row.get('job_code')} status={row.get('status')} "
                f"({row.get('duration_ms')}ms)."
            )
        elif primary["entity"] == "transactions":
            _add_ev(
                "transactions",
                str(row.get("process_code", "BUSINESS_PROCESS")),
                str(row.get("started_at", now_iso)),
                f"{row.get('transaction_key')} status={row.get('status')}",
                str(row.get("failure_reason") or f"Stage: {row.get('current_stage_code')}"),
            )
            observed_facts.append(
                f"Transaction {row.get('transaction_key')} "
                f"({row.get('process_code')}) is {row.get('status')}."
            )
        else:
            label = (
                row.get("alert_key")
                or row.get("problem_key")
                or row.get("trace_id")
                or row.get("service")
                or row.get("code")
                or "record"
            )
            detail = (
                row.get("title")
                or row.get("operation_name")
                or row.get("metric_name")
                or row.get("body")
                or row.get("status")
                or str(row)[:120]
            )
            _add_ev(
                primary["entity"],
                str(row.get("service") or row.get("code") or "enterprise"),
                str(
                    row.get("last_seen_at")
                    or row.get("started_at")
                    or row.get("updated_at")
                    or now_iso
                ),
                str(label),
                str(detail),
            )
            observed_facts.append(f"{primary['entity']} {label}: {detail}.")

    # Corroborate with recent ChangeRequests and Incidents via PulseQL if asking about degradation
    if svc and primary["entity"] != "changes":
        chg_res = compile_and_execute_pulseql(
            db,
            org_id=org_id,
            actor_email=actor_email,
            spec=PulseQLQuerySpec(
                entity="changes",
                where=FilterPredicate(field="service", op="=", value=svc),
                time_window_minutes=max(window, 120),
                limit=5,
            ),
            natural_language=f"corroborate changes for {svc}",
            ai_provider=translation.provider,
        )
        executed_queries.append(
            {
                "query_key": chg_res["query_key"],
                "entity": "changes",
                "row_count": chg_res["row_count"],
                "generated_sql": chg_res["generated_sql"],
            }
        )
        for chg in chg_res["rows"]:
            _add_ev(
                "changes",
                str(chg.get("service", svc)),
                str(chg.get("deployed_at") or chg.get("updated_at") or now_iso),
                f"{chg.get('change_key')} status={chg.get('status')}",
                str(chg.get("title", "")),
            )
            hypotheses.append(
                f"Recent change {chg.get('change_key')} ({chg.get('status')}) found for {svc}; "
                "verify temporal alignment before concluding causation."
            )

    total_rows = sum(q["row_count"] for q in executed_queries)
    abstained = len(evidence_refs) == 0
    abstention_reason = (
        f"Insufficient operational records found in the last {window} minutes; "
        "abstaining from causal claims."
        if abstained
        else None
    )

    # Create human-approval-gated mitigation proposal when degraded metrics/incidents are observed
    created_proposal: dict[str, Any] | None = None
    has_degradation = any(
        (r.get("p95_latency_ms", 0.0) >= 350.0 or r.get("error_rate", 0.0) >= 0.15)
        for r in primary["rows"]
        if primary["entity"] == "metrics"
    ) or (primary["entity"] == "incidents" and primary["row_count"] > 0)

    if has_degradation and svc:
        pkey = f"AIA-{datetime.now(UTC).strftime('%H%M%S')}-{uuid.uuid4().hex[:5].upper()}"
        prop = AIActionProposal(
            organization_id=org_id,
            proposal_key=pkey,
            incident_key=incident_key,
            action_code="CLEAR_SERVICE_FAULTS",
            target_service=svc,
            rationale=(
                f"Degraded telemetry or active incident evidence observed on {svc}; "
                "propose clearing sandbox fault injections pending human approval."
            ),
            status="PENDING_APPROVAL",
            proposed_by=actor_email,
        )
        db.add(prop)
        db.commit()
        db.refresh(prop)
        created_proposal = {
            "proposal_key": prop.proposal_key,
            "action_code": prop.action_code,
            "target_service": prop.target_service,
            "rationale": prop.rationale,
            "status": prop.status,
        }

    if not abstained:
        derived_findings.append(
            f"Collected {len(evidence_refs)} evidence items across "
            f"{len(executed_queries)} validated PulseQL queries."
        )

    db.add(
        AuditEvent(
            organization_id=org_id,
            actor_type="user",
            actor_id=actor_email,
            action="AI_INVESTIGATION_EXECUTED",
            resource_type="ai_assistant",
            resource_id=primary["query_key"],
            details_json={
                "question": question[:200],
                "ai_mode": translation.ai_mode,
                "abstained": abstained,
                "evidence_count": len(evidence_refs),
                "proposal_key": created_proposal["proposal_key"] if created_proposal else None,
            },
        )
    )
    db.commit()

    return {
        "question": question,
        "ai_mode": translation.ai_mode,
        "provider": translation.provider,
        "model_used": translation.model_used,
        "translator_note": translation.explanation,
        "tokens_used": translation.tokens_used,
        "estimated_cost_usd": translation.estimated_cost_usd,
        "abstained": abstained,
        "abstention_reason": abstention_reason,
        "compiled_spec": primary["ast"],
        "executed_queries": executed_queries,
        "total_rows_inspected": total_rows,
        "evidence_references": evidence_refs,
        "observed_facts": observed_facts,
        "derived_findings": derived_findings,
        "unverified_hypotheses": hypotheses,
        "suggested_next_steps": (
            [
                f"Expand time window beyond {window} minutes or trigger simulation traffic.",
            ]
            if abstained
            else [
                f"Inspect distributed trace spans for {svc or 'affected service'} self-time.",
                "Approve pending remediation proposal only after reviewing evidence above.",
            ]
        ),
        "pending_action_proposal": created_proposal,
    }


def list_action_proposals(db: Session, org_id: int) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(AIActionProposal)
        .where(AIActionProposal.organization_id == org_id)
        .order_by(desc(AIActionProposal.created_at))
        .limit(30)
    ).all()
    return [
        {
            "proposal_key": r.proposal_key,
            "incident_key": r.incident_key,
            "action_code": r.action_code,
            "target_service": r.target_service,
            "rationale": r.rationale,
            "status": r.status,
            "proposed_by": r.proposed_by,
            "approved_by": r.approved_by,
            "execution_result": r.execution_result_json,
            "created_at": r.created_at.isoformat(),
            "decided_at": r.decided_at.isoformat() if r.decided_at else None,
        }
        for r in rows
    ]
