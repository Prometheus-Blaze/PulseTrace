"""PulseQL compiler query endpoints and evidence-first AI investigation endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ai.assistant import investigate_question, list_action_proposals
from ai.provider import get_ai_provider_status
from ai.pulseql.ast import PulseQLError, PulseQLQuerySpec
from ai.pulseql.compiler import ENTITY_METADATA, compile_and_execute_pulseql
from backend.app.api.deps import get_db, get_default_org
from backend.app.core.config import get_settings
from backend.app.core.rate_limiter import get_rate_limiter
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import (
    AIActionProposal,
    AuditEvent,
    FaultInjection,
    Organization,
    PulseQLAuditLog,
    User,
)
from backend.app.services.simulation_service import deactivate_fault, reset_all_faults

router = APIRouter(tags=["pulseql-ai"])


class PulseQLExecuteRequest(BaseModel):
    query_text: str | None = Field(default=None, max_length=2000)
    spec: PulseQLQuerySpec | None = None


class AIInvestigateRequest(BaseModel):
    question: str = Field(..., min_length=4, max_length=1000)
    incident_key: str | None = None


class ProposalDecisionRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]


@router.get("/pulseql/schema")
def get_pulseql_schema(_user: User = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "version": "1.0",
        "provider_status": get_ai_provider_status(),
        "entities": ENTITY_METADATA,
    }


@router.post("/pulseql/execute")
def execute_pulseql(
    payload: PulseQLExecuteRequest,
    user: User = Depends(require_permission("pulseql:query")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not payload.query_text and payload.spec is None:
        raise HTTPException(
            status_code=422, detail="Provide either 'query_text' or structured 'spec'."
        )
    limited, retry_s = get_rate_limiter().hit(
        f"pulseql:{org.id}:{user.id}",
        limit=get_settings().rate_limit_pulseql_per_min,
        window_seconds=60,
    )
    if limited:
        raise HTTPException(
            status_code=429,
            detail="PulseQL rate limit exceeded for this user; retry shortly.",
            headers={"Retry-After": str(retry_s)},
        )
    try:
        return compile_and_execute_pulseql(
            db,
            org_id=org.id,
            actor_email=user.email_synthetic,
            query_text=payload.query_text,
            spec=payload.spec,
        )
    except PulseQLError as exc:
        raise HTTPException(status_code=422, detail=f"[{exc.code}] {exc}") from exc


@router.get("/pulseql/history")
def list_pulseql_history(
    _user: User = Depends(require_permission("pulseql:query")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(PulseQLAuditLog)
        .where(PulseQLAuditLog.organization_id == org.id)
        .order_by(desc(PulseQLAuditLog.created_at))
        .limit(30)
    ).all()
    return [
        {
            "query_key": r.query_key,
            "actor_email": r.actor_email,
            "natural_language": r.natural_language,
            "compiled_ast": r.compiled_ast_json,
            "generated_sql": r.generated_sql,
            "row_count": r.row_count,
            "execution_ms": r.execution_ms,
            "ai_provider": r.ai_provider,
            "ai_tokens_used": r.ai_tokens_used,
            "ai_estimated_cost_usd": r.ai_estimated_cost_usd,
            "status": r.status,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/ai/investigate")
def ai_investigate(
    payload: AIInvestigateRequest,
    user: User = Depends(require_permission("ai:investigate")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    limited, retry_s = get_rate_limiter().hit(
        f"ai:{org.id}:{user.id}",
        limit=get_settings().rate_limit_ai_per_min,
        window_seconds=60,
    )
    if limited:
        raise HTTPException(
            status_code=429,
            detail="AI investigation rate limit exceeded; retry shortly.",
            headers={"Retry-After": str(retry_s)},
        )
    return investigate_question(
        db,
        org_id=org.id,
        actor_email=user.email_synthetic,
        question=payload.question,
        incident_key=payload.incident_key,
    )


@router.get("/ai/proposals")
def get_ai_proposals(
    _user: User = Depends(get_current_user),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_action_proposals(db, org.id)


@router.post("/ai/proposals/{proposal_key}/decide")
def decide_ai_proposal(
    proposal_key: str,
    payload: ProposalDecisionRequest,
    user: User = Depends(require_permission("ai:approve_action")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prop = db.scalar(
        select(AIActionProposal).where(
            AIActionProposal.organization_id == org.id,
            AIActionProposal.proposal_key == proposal_key,
        )
    )
    if prop is None:
        raise HTTPException(status_code=404, detail=f"Proposal {proposal_key} not found.")
    if prop.status != "PENDING_APPROVAL":
        raise HTTPException(
            status_code=422, detail=f"Proposal {proposal_key} already decided ('{prop.status}')."
        )

    prop.approved_by = user.email_synthetic
    prop.decided_at = datetime.now(UTC)

    if payload.decision == "REJECT":
        prop.status = "REJECTED"
        prop.execution_result_json = {"rejected_by": user.email_synthetic}
    else:
        prop.status = "EXECUTED"
        if prop.action_code == "CLEAR_SERVICE_FAULTS" and prop.target_service:
            active = db.scalars(
                select(FaultInjection).where(
                    FaultInjection.organization_id == org.id,
                    FaultInjection.target_service == prop.target_service,
                    FaultInjection.active.is_(True),
                )
            ).all()
            cleared = []
            for f in active:
                deactivate_fault(db, org.id, f.fault_id)
                cleared.append(f.fault_id)
            prop.execution_result_json = {
                "target_service": prop.target_service,
                "cleared_faults": cleared,
            }
        else:
            count = reset_all_faults(db, org.id)
            prop.execution_result_json = {"cleared_faults": count}

    db.add(
        AuditEvent(
            organization_id=org.id,
            actor_type="user",
            actor_id=user.email_synthetic,
            action=f"AI_PROPOSAL_{payload.decision}D",
            resource_type="ai_proposal",
            resource_id=proposal_key,
            details_json={"result": prop.execution_result_json},
        )
    )
    db.commit()
    db.refresh(prop)
    return {
        "proposal_key": prop.proposal_key,
        "status": prop.status,
        "approved_by": prop.approved_by,
        "execution_result": prop.execution_result_json,
        "decided_at": prop.decided_at.isoformat() if prop.decided_at else None,
    }
