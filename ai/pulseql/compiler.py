"""Deterministic PulseQL policy enforcer, query planner, and parameterised read-only executor."""

from __future__ import annotations

import math
import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, Integer, asc, desc, func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement

from ai.pulseql.ast import (
    FilterNode,
    FilterPredicate,
    PulseQLError,
    PulseQLQuerySpec,
    PulseQLSecurityError,
    PulseQLSyntaxError,
    extract_referenced_fields,
    validate_spec_complexity,
)
from ai.pulseql.parser import parse_pulseql
from backend.app.core.config import get_settings
from backend.app.core.self_telemetry import get_self_telemetry
from backend.app.db.models import (
    Alert,
    BusinessProcess,
    ChangeRequest,
    ConfigItem,
    Incident,
    IntegrationMessageRecord,
    ProblemRecord,
    ProcessTransaction,
    PulseQLAuditLog,
    RunbookDocument,
    ScheduledJobRun,
    TelemetryLogRecord,
    TelemetryMetricSample,
    TelemetrySpan,
)

# Closed entity & column allowlists. AuthSession, User credentials,
# FaultInjection, and EvaluationGroundTruth are deliberately absent (ADR-005).
FORBIDDEN_ENTITIES = frozenset(
    {
        "users",
        "user",
        "auth_sessions",
        "sessions",
        "fault_injections",
        "faults",
        "evaluation_ground_truth",
        "ground_truth",
        "audit_events",
        "audit",
    }
)


def _txn_join_table() -> Any:
    return ProcessTransaction.__table__.join(
        BusinessProcess.__table__,
        ProcessTransaction.process_id == BusinessProcess.id,
    )


ENTITY_CONFIG: dict[str, dict[str, Any]] = {
    "services": {
        "model": ConfigItem,
        "org_col": ConfigItem.organization_id,
        "time_col": ConfigItem.updated_at,
        "default_fields": ["service", "name", "ci_type", "layer", "criticality", "status"],
        "columns": {
            "service": ConfigItem.ci_key,
            "ci_key": ConfigItem.ci_key,
            "name": ConfigItem.name,
            "ci_type": ConfigItem.ci_type,
            "layer": ConfigItem.layer,
            "criticality": ConfigItem.criticality,
            "status": ConfigItem.status,
            "updated_at": ConfigItem.updated_at,
        },
        "default_order": "service",
    },
    "incidents": {
        "model": Incident,
        "org_col": Incident.organization_id,
        "time_col": Incident.created_at,
        "default_fields": [
            "incident_key",
            "title",
            "severity",
            "priority",
            "status",
            "service",
            "assigned_team",
            "problem_key",
            "related_change_key",
            "created_at",
        ],
        "columns": {
            "incident_key": Incident.incident_key,
            "title": Incident.title,
            "severity": Incident.severity,
            "priority": Incident.priority,
            "status": Incident.status,
            "service": Incident.affected_service,
            "affected_service": Incident.affected_service,
            "assigned_team": Incident.assigned_team,
            "assigned_to": Incident.assigned_to,
            "problem_key": Incident.problem_key,
            "related_change_key": Incident.related_change_key,
            "created_at": Incident.created_at,
            "resolved_at": Incident.resolved_at,
        },
        "default_order": "created_at",
    },
    "alerts": {
        "model": Alert,
        "org_col": Alert.organization_id,
        "time_col": Alert.last_seen_at,
        "default_fields": [
            "alert_key",
            "fingerprint",
            "service",
            "title",
            "severity",
            "status",
            "metric_name",
            "observed_value",
            "threshold_value",
            "occurrence_count",
            "last_seen_at",
        ],
        "columns": {
            "alert_key": Alert.alert_key,
            "fingerprint": Alert.fingerprint,
            "service": Alert.source_service,
            "source_service": Alert.source_service,
            "title": Alert.title,
            "severity": Alert.severity,
            "status": Alert.status,
            "metric_name": Alert.metric_name,
            "observed_value": Alert.observed_value,
            "threshold_value": Alert.threshold_value,
            "occurrence_count": Alert.occurrence_count,
            "first_seen_at": Alert.first_seen_at,
            "last_seen_at": Alert.last_seen_at,
        },
        "default_order": "last_seen_at",
    },
    "traces": {
        "model": TelemetrySpan,
        "org_col": TelemetrySpan.organization_id,
        "time_col": TelemetrySpan.started_at,
        "default_fields": [
            "trace_id",
            "span_id",
            "parent_span_id",
            "service",
            "operation_name",
            "status",
            "duration_ms",
            "started_at",
        ],
        "columns": {
            "trace_id": TelemetrySpan.trace_id,
            "span_id": TelemetrySpan.span_id,
            "parent_span_id": TelemetrySpan.parent_span_id,
            "service": TelemetrySpan.service_name,
            "service_name": TelemetrySpan.service_name,
            "operation_name": TelemetrySpan.operation_name,
            "status": TelemetrySpan.status_code,
            "status_code": TelemetrySpan.status_code,
            "duration_ms": TelemetrySpan.duration_ms,
            "started_at": TelemetrySpan.started_at,
        },
        "default_order": "started_at",
    },
    "logs": {
        "model": TelemetrySpan,
        "org_col": TelemetrySpan.organization_id,
        "time_col": TelemetrySpan.started_at,
        "default_fields": [
            "trace_id",
            "service",
            "operation_name",
            "status",
            "duration_ms",
            "started_at",
        ],
        "columns": {
            "trace_id": TelemetrySpan.trace_id,
            "service": TelemetrySpan.service_name,
            "service_name": TelemetrySpan.service_name,
            "operation_name": TelemetrySpan.operation_name,
            "status": TelemetrySpan.status_code,
            "status_code": TelemetrySpan.status_code,
            "duration_ms": TelemetrySpan.duration_ms,
            "started_at": TelemetrySpan.started_at,
        },
        "default_order": "started_at",
    },
    "metrics": {
        "model": TelemetrySpan,
        "org_col": TelemetrySpan.organization_id,
        "time_col": TelemetrySpan.started_at,
        "default_fields": [
            "service",
            "span_count",
            "error_count",
            "error_rate",
            "mean_latency_ms",
            "p50_latency_ms",
            "p95_latency_ms",
        ],
        "columns": {
            "service": TelemetrySpan.service_name,
            "service_name": TelemetrySpan.service_name,
            "duration_ms": TelemetrySpan.duration_ms,
            "status_code": TelemetrySpan.status_code,
            "status": TelemetrySpan.status_code,
            "started_at": TelemetrySpan.started_at,
        },
        "computed_order_fields": {
            "service",
            "span_count",
            "error_count",
            "error_rate",
            "mean_latency_ms",
            "p50_latency_ms",
            "p95_latency_ms",
            "p95_latency",
        },
        "default_order": "p95_latency_ms",
    },
    "processes": {
        "model": BusinessProcess,
        "org_col": BusinessProcess.organization_id,
        "time_col": None,
        "default_fields": ["code", "name", "template_type", "is_live", "sla_target_seconds"],
        "columns": {
            "code": BusinessProcess.code,
            "process_code": BusinessProcess.code,
            "name": BusinessProcess.name,
            "template_type": BusinessProcess.template_type,
            "is_live": BusinessProcess.is_live,
            "sla_target_seconds": BusinessProcess.sla_target_seconds,
        },
        "default_order": "code",
    },
    "transactions": {
        "model": ProcessTransaction,
        "from_clause": _txn_join_table,
        "org_col": ProcessTransaction.organization_id,
        "time_col": ProcessTransaction.started_at,
        "default_fields": [
            "transaction_key",
            "process_code",
            "order_id",
            "invoice_id",
            "trace_id",
            "status",
            "current_stage_code",
            "amount_cents",
            "started_at",
        ],
        "columns": {
            "transaction_key": ProcessTransaction.transaction_key,
            "process_code": BusinessProcess.code,
            "order_id": ProcessTransaction.order_id,
            "invoice_id": ProcessTransaction.invoice_id,
            "payment_id": ProcessTransaction.payment_id,
            "shipment_id": ProcessTransaction.shipment_id,
            "purchase_order_id": ProcessTransaction.purchase_order_id,
            "production_order_id": ProcessTransaction.production_order_id,
            "trace_id": ProcessTransaction.trace_id,
            "status": ProcessTransaction.status,
            "current_stage_code": ProcessTransaction.current_stage_code,
            "failure_reason": ProcessTransaction.failure_reason,
            "amount_cents": ProcessTransaction.amount_cents,
            "currency": ProcessTransaction.currency,
            "started_at": ProcessTransaction.started_at,
            "completed_at": ProcessTransaction.completed_at,
        },
        "default_order": "started_at",
    },
    "changes": {
        "model": ChangeRequest,
        "org_col": ChangeRequest.organization_id,
        "time_col": ChangeRequest.updated_at,
        "default_fields": [
            "change_key",
            "title",
            "category",
            "risk_level",
            "status",
            "service",
            "owner_email",
            "deployed_at",
            "updated_at",
        ],
        "columns": {
            "change_key": ChangeRequest.change_key,
            "title": ChangeRequest.title,
            "category": ChangeRequest.category,
            "risk_level": ChangeRequest.risk_level,
            "status": ChangeRequest.status,
            "service": ChangeRequest.target_service,
            "target_service": ChangeRequest.target_service,
            "owner_email": ChangeRequest.owner_email,
            "approver_email": ChangeRequest.approver_email,
            "deployed_at": ChangeRequest.deployed_at,
            "updated_at": ChangeRequest.updated_at,
        },
        "default_order": "updated_at",
    },
    "jobs": {
        "model": ScheduledJobRun,
        "org_col": ScheduledJobRun.organization_id,
        "time_col": ScheduledJobRun.started_at,
        "default_fields": [
            "job_run_id",
            "job_code",
            "job_name",
            "status",
            "duration_ms",
            "retry_count",
            "started_at",
        ],
        "columns": {
            "job_run_id": ScheduledJobRun.job_run_id,
            "job_code": ScheduledJobRun.job_code,
            "job_name": ScheduledJobRun.job_name,
            "status": ScheduledJobRun.status,
            "duration_ms": ScheduledJobRun.duration_ms,
            "retry_count": ScheduledJobRun.retry_count,
            "error_message": ScheduledJobRun.error_message,
            "started_at": ScheduledJobRun.started_at,
            "completed_at": ScheduledJobRun.completed_at,
        },
        "default_order": "started_at",
    },
    "integrations": {
        "model": IntegrationMessageRecord,
        "org_col": IntegrationMessageRecord.organization_id,
        "time_col": IntegrationMessageRecord.updated_at,
        "default_fields": [
            "message_id",
            "service",
            "target_service",
            "event_type",
            "business_key",
            "status",
            "attempt_count",
            "last_error",
            "updated_at",
        ],
        "columns": {
            "message_id": IntegrationMessageRecord.message_id,
            "correlation_id": IntegrationMessageRecord.correlation_id,
            "trace_id": IntegrationMessageRecord.trace_id,
            "service": IntegrationMessageRecord.source_service,
            "source_service": IntegrationMessageRecord.source_service,
            "target_service": IntegrationMessageRecord.target_service,
            "event_type": IntegrationMessageRecord.event_type,
            "business_key": IntegrationMessageRecord.business_key,
            "status": IntegrationMessageRecord.status,
            "attempt_count": IntegrationMessageRecord.attempt_count,
            "last_error": IntegrationMessageRecord.last_error,
            "updated_at": IntegrationMessageRecord.updated_at,
        },
        "default_order": "updated_at",
    },
    "problems": {
        "model": ProblemRecord,
        "org_col": ProblemRecord.organization_id,
        "time_col": ProblemRecord.updated_at,
        "default_fields": [
            "problem_key",
            "title",
            "status",
            "known_error_ref",
            "owner_team",
            "updated_at",
        ],
        "columns": {
            "problem_key": ProblemRecord.problem_key,
            "title": ProblemRecord.title,
            "status": ProblemRecord.status,
            "known_error_ref": ProblemRecord.known_error_ref,
            "owner_team": ProblemRecord.owner_team,
            "assignee": ProblemRecord.assignee,
            "updated_at": ProblemRecord.updated_at,
        },
        "default_order": "updated_at",
    },
    "runbooks": {
        "model": RunbookDocument,
        "org_col": RunbookDocument.organization_id,
        "time_col": RunbookDocument.updated_at,
        "default_fields": [
            "runbook_key",
            "title",
            "category",
            "version",
            "risk_level",
            "requires_approval",
            "service",
        ],
        "columns": {
            "runbook_key": RunbookDocument.runbook_key,
            "title": RunbookDocument.title,
            "category": RunbookDocument.category,
            "version": RunbookDocument.version,
            "risk_level": RunbookDocument.risk_level,
            "requires_approval": RunbookDocument.requires_approval,
            "service": RunbookDocument.target_service,
            "target_service": RunbookDocument.target_service,
            "updated_at": RunbookDocument.updated_at,
        },
        "default_order": "runbook_key",
    },
    "otlp_metrics": {
        "model": TelemetryMetricSample,
        "org_col": TelemetryMetricSample.organization_id,
        "time_col": TelemetryMetricSample.recorded_at,
        "default_fields": [
            "service",
            "metric_name",
            "metric_type",
            "unit",
            "value",
            "sample_count",
            "recorded_at",
        ],
        "columns": {
            "service": TelemetryMetricSample.service_name,
            "service_name": TelemetryMetricSample.service_name,
            "metric_name": TelemetryMetricSample.metric_name,
            "metric_type": TelemetryMetricSample.metric_type,
            "unit": TelemetryMetricSample.unit,
            "value": TelemetryMetricSample.value,
            "sample_count": TelemetryMetricSample.sample_count,
            "recorded_at": TelemetryMetricSample.recorded_at,
        },
        "default_order": "recorded_at",
    },
    "otlp_logs": {
        "model": TelemetryLogRecord,
        "org_col": TelemetryLogRecord.organization_id,
        "time_col": TelemetryLogRecord.observed_at,
        "default_fields": [
            "service",
            "severity_text",
            "severity_number",
            "trace_id",
            "span_id",
            "body",
            "observed_at",
        ],
        "columns": {
            "service": TelemetryLogRecord.service_name,
            "service_name": TelemetryLogRecord.service_name,
            "severity_text": TelemetryLogRecord.severity_text,
            "severity_number": TelemetryLogRecord.severity_number,
            "trace_id": TelemetryLogRecord.trace_id,
            "span_id": TelemetryLogRecord.span_id,
            "body": TelemetryLogRecord.body,
            "observed_at": TelemetryLogRecord.observed_at,
        },
        "default_order": "observed_at",
    },
}

ENTITY_METADATA: dict[str, dict[str, Any]] = {
    ent: {
        "columns": sorted(cfg["columns"].keys()),
        "default_fields": cfg["default_fields"],
        "supports_time_window": cfg["time_col"] is not None,
    }
    for ent, cfg in ENTITY_CONFIG.items()
}


def _coerce_typed_value(col: ColumnElement[Any], field: str, op: str, val: Any) -> Any:
    """Enforce static type compatibility across SQLite & PostgreSQL before execution."""
    col_type = getattr(col, "type", None)

    if op in {"IN", "NOT_IN"}:
        if not isinstance(val, list) or not val:
            raise PulseQLSyntaxError(f"Operator {op} requires a non-empty list operand.")
        return [_coerce_typed_value(col, field, "=", item) for item in val]

    if isinstance(val, list):
        raise PulseQLSyntaxError(f"Scalar operator '{op}' does not accept a list value.")

    if isinstance(col_type, (Integer, Float)):
        if op == "CONTAINS":
            raise PulseQLSyntaxError(f"Operator CONTAINS is invalid on numeric column '{field}'.")
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise PulseQLSyntaxError(
                f"Column '{field}' requires a numeric value, got {type(val).__name__}."
            )
        return int(val) if isinstance(col_type, Integer) and isinstance(val, int) else float(val)

    if isinstance(col_type, Boolean):
        if op not in {"=", "!="}:
            raise PulseQLSyntaxError(
                f"Boolean column '{field}' supports only '=' or '!=' operators."
            )
        if isinstance(val, bool):
            return val
        if isinstance(val, str) and val.lower() in {"true", "false"}:
            return val.lower() == "true"
        raise PulseQLSyntaxError(f"Column '{field}' requires a boolean operand.")

    if isinstance(col_type, DateTime):
        if op == "CONTAINS":
            raise PulseQLSyntaxError(f"Operator CONTAINS is invalid on timestamp column '{field}'.")
        if isinstance(val, datetime):
            return val if val.tzinfo else val.replace(tzinfo=UTC)
        if isinstance(val, str):
            try:
                dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
                return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
            except ValueError as exc:
                raise PulseQLSyntaxError(
                    f"Timestamp column '{field}' requires valid ISO-8601 datetime string."
                ) from exc
        raise PulseQLSyntaxError(f"Timestamp column '{field}' requires ISO-8601 string.")

    # String / Text column
    return str(val)


def _compile_filter_node(node: FilterNode, col_map: dict[str, ColumnElement[Any]]) -> Any:
    if isinstance(node, FilterPredicate):
        col = col_map.get(node.field)
        if col is None:
            raise PulseQLSecurityError(f"Column '{node.field}' is not in the closed allowlist.")
        val = _coerce_typed_value(col, node.field, node.op, node.value)
        if node.op == "=":
            return col == val
        if node.op == "!=":
            return col != val
        if node.op == ">":
            return col > val
        if node.op == ">=":
            return col >= val
        if node.op == "<":
            return col < val
        if node.op == "<=":
            return col <= val
        if node.op == "CONTAINS":
            return col.ilike(f"%{val}%")
        if node.op == "IN":
            return col.in_(val)
        if node.op == "NOT_IN":
            return ~col.in_(val)
        raise PulseQLSecurityError(f"Disallowed operator '{node.op}'.")

    from sqlalchemy import and_, not_, or_

    compiled_children = [_compile_filter_node(ch, col_map) for ch in node.children]
    if node.logic == "NOT":
        return not_(compiled_children[0])
    if node.logic == "OR":
        return or_(*compiled_children)
    return and_(*compiled_children)


def _render_sql_preview(stmt: Any, db: Session) -> str:
    dialect = (
        postgresql.dialect()
        if db.bind and db.bind.dialect.name == "postgresql"
        else sqlite.dialect()
    )
    return str(stmt.compile(dialect=dialect))


def _serialize_val(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.isoformat()
    return v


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


def _execute_metrics_query(
    db: Session,
    *,
    org_id: int,
    spec: PulseQLQuerySpec,
    cfg: dict[str, Any],
) -> tuple[list[dict[str, Any]], str]:
    col_map = cfg["columns"]
    now = datetime.now(UTC)
    since = now - timedelta(minutes=spec.time_window_minutes)
    stmt = select(
        TelemetrySpan.service_name,
        TelemetrySpan.duration_ms,
        TelemetrySpan.status_code,
    ).where(
        TelemetrySpan.organization_id == org_id,
        TelemetrySpan.started_at >= since,
    )
    if spec.where is not None:
        stmt = stmt.where(_compile_filter_node(spec.where, col_map))

    # Bound safety limit on underlying raw spans scanned in metric query
    stmt = stmt.limit(10000)
    sql_text = _render_sql_preview(stmt, db)
    raw_rows = db.execute(stmt).all()

    by_svc: dict[str, list[tuple[float, str]]] = defaultdict(list)
    for svc, dur, st_code in raw_rows:
        by_svc[str(svc)].append((float(dur), str(st_code)))

    computed: list[dict[str, Any]] = []
    for svc, entries in sorted(by_svc.items()):
        durs = sorted(d for d, _ in entries)
        errs = sum(1 for _, sc in entries if sc.upper() == "ERROR")
        cnt = len(entries)
        computed.append(
            {
                "service": svc,
                "span_count": cnt,
                "error_count": errs,
                "error_rate": round(errs / cnt, 4) if cnt else 0.0,
                "mean_latency_ms": round(sum(durs) / cnt, 2) if cnt else 0.0,
                "p50_latency_ms": _percentile(durs, 50),
                "p95_latency_ms": _percentile(durs, 95),
            }
        )

    order_field = spec.order_by or "p95_latency_ms"
    if order_field == "p95_latency":
        order_field = "p95_latency_ms"
    if order_field not in cfg["computed_order_fields"]:
        raise PulseQLSecurityError(f"Unsupported metric ORDER BY field '{order_field}'.")

    reverse = spec.order_dir == "DESC"
    computed.sort(key=lambda r: r.get(order_field, 0.0), reverse=reverse)
    return computed[: spec.limit], sql_text


def _record_pulseql_audit(
    db: Session,
    *,
    org_id: int,
    actor_email: str,
    natural_language: str | None,
    ast_json: dict[str, Any],
    generated_sql: str,
    row_count: int,
    execution_ms: float,
    ai_provider: str,
    ai_tokens_used: int,
    ai_cost_usd: float,
    status: str,
) -> str:
    qkey = f"PQL-{datetime.now(UTC).strftime('%H%M%S')}-{uuid.uuid4().hex[:5].upper()}"
    db.add(
        PulseQLAuditLog(
            organization_id=org_id,
            query_key=qkey,
            actor_email=actor_email,
            natural_language=natural_language,
            compiled_ast_json=ast_json,
            generated_sql=generated_sql[:2000],
            row_count=row_count,
            execution_ms=round(execution_ms, 2),
            ai_provider=ai_provider,
            ai_tokens_used=ai_tokens_used,
            ai_estimated_cost_usd=ai_cost_usd,
            status=status,
        )
    )
    db.commit()
    return qkey


def compile_and_execute_pulseql(
    db: Session,
    *,
    org_id: int,
    actor_email: str,
    query_text: str | None = None,
    spec: PulseQLQuerySpec | None = None,
    natural_language: str | None = None,
    ai_provider: str = "disabled",
    ai_tokens_used: int = 0,
    ai_cost_usd: float = 0.0,
) -> dict[str, Any]:
    """Validate, plan, enforce security policies, execute bound SQL, and audit."""
    settings = get_settings()
    t0 = time.perf_counter()

    try:
        parsed_spec = spec if spec is not None else parse_pulseql(query_text or "")
        entity = parsed_spec.entity.lower()
        if entity in FORBIDDEN_ENTITIES:
            raise PulseQLSecurityError(
                f"Access to restricted entity '{entity}' is forbidden in PulseQL."
            )
        if entity not in ENTITY_CONFIG:
            raise PulseQLSecurityError(
                f"Entity '{entity}' is not in the closed allowlist: {sorted(ENTITY_CONFIG.keys())}"
            )

        complexity = validate_spec_complexity(
            parsed_spec,
            max_depth=settings.pulseql_max_expression_depth,
            max_rows=settings.pulseql_max_rows,
        )
        cfg = ENTITY_CONFIG[entity]
        col_map: dict[str, ColumnElement[Any]] = cfg["columns"]

        # Closed column allowlist verification (unless computed metrics pseudo-columns)
        computed_aliases = cfg.get("computed_order_fields", set())
        for ref in extract_referenced_fields(parsed_spec):
            if ref not in col_map and ref not in computed_aliases:
                raise PulseQLSecurityError(
                    f"Column '{ref}' is outside the closed allowlist for entity '{entity}'."
                )

        if entity == "metrics":
            rows, generated_sql = _execute_metrics_query(
                db, org_id=org_id, spec=parsed_spec, cfg=cfg
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            qkey = _record_pulseql_audit(
                db,
                org_id=org_id,
                actor_email=actor_email,
                natural_language=natural_language,
                ast_json=parsed_spec.model_dump(),
                generated_sql=generated_sql,
                row_count=len(rows),
                execution_ms=elapsed_ms,
                ai_provider=ai_provider,
                ai_tokens_used=ai_tokens_used,
                ai_cost_usd=ai_cost_usd,
                status="EXECUTED",
            )
            return {
                "query_key": qkey,
                "entity": entity,
                "ast": parsed_spec.model_dump(),
                "complexity": complexity,
                "generated_sql": generated_sql,
                "row_count": len(rows),
                "execution_ms": round(elapsed_ms, 2),
                "rows": rows,
            }

        # Standard entity query compilation via SQLAlchemy Core bound parameters
        select_cols: list[Any] = []
        alias_map: dict[str, Any] = {}

        if parsed_spec.aggregations:
            for g in parsed_spec.group_by:
                c = col_map[g].label(g)
                select_cols.append(c)
                alias_map[g] = c
            for agg in parsed_spec.aggregations:
                lbl = agg.alias or f"{agg.func.lower()}_{agg.field if agg.field != '*' else 'all'}"
                if agg.func == "COUNT":
                    expr = (
                        func.count().label(lbl)
                        if agg.field == "*"
                        else func.count(col_map[agg.field]).label(lbl)
                    )
                elif agg.func == "AVG":
                    expr = func.avg(col_map[agg.field]).label(lbl)
                elif agg.func == "MAX":
                    expr = func.max(col_map[agg.field]).label(lbl)
                elif agg.func == "MIN":
                    expr = func.min(col_map[agg.field]).label(lbl)
                else:
                    raise PulseQLSecurityError(
                        f"Aggregation '{agg.func}' is supported only on entity 'metrics'."
                    )
                select_cols.append(expr)
                alias_map[lbl] = expr
        else:
            fields_to_select = parsed_spec.select_fields or cfg["default_fields"]
            for f in fields_to_select:
                c = col_map[f].label(f)
                select_cols.append(c)
                alias_map[f] = c

        stmt = select(*select_cols)
        if "from_clause" in cfg:
            stmt = stmt.select_from(cfg["from_clause"]())

        stmt = stmt.where(cfg["org_col"] == org_id)
        if cfg["time_col"] is not None:
            since = datetime.now(UTC) - timedelta(minutes=parsed_spec.time_window_minutes)
            stmt = stmt.where(cfg["time_col"] >= since)

        if parsed_spec.where is not None:
            stmt = stmt.where(_compile_filter_node(parsed_spec.where, col_map))

        if parsed_spec.group_by:
            stmt = stmt.group_by(*[col_map[g] for g in parsed_spec.group_by])

        if parsed_spec.order_by:
            order_col = alias_map.get(parsed_spec.order_by)
            if order_col is None:
                order_col = col_map.get(parsed_spec.order_by)
            if order_col is None:
                raise PulseQLSecurityError(f"Invalid ORDER BY field '{parsed_spec.order_by}'.")
            stmt = stmt.order_by(
                desc(order_col) if parsed_spec.order_dir == "DESC" else asc(order_col)
            )
        elif not parsed_spec.aggregations and cfg["default_order"] in col_map:
            stmt = stmt.order_by(desc(col_map[cfg["default_order"]]))

        capped_limit = min(parsed_spec.limit, settings.pulseql_max_rows)
        stmt = stmt.limit(capped_limit)
        generated_sql = _render_sql_preview(stmt, db)

        # Enforce timeout deadline on execution check
        deadline = time.monotonic() + float(settings.pulseql_query_timeout_seconds)
        raw_res = db.execute(stmt).mappings().all()
        if time.monotonic() > deadline:
            raise PulseQLError(
                "Query exceeded configured execution timeout.", code="PULSEQL_TIMEOUT"
            )

        rows = [{k: _serialize_val(v) for k, v in dict(r).items()} for r in raw_res]
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        get_self_telemetry().record_pulseql(elapsed_ms, blocked=False)
        qkey = _record_pulseql_audit(
            db,
            org_id=org_id,
            actor_email=actor_email,
            natural_language=natural_language,
            ast_json=parsed_spec.model_dump(),
            generated_sql=generated_sql,
            row_count=len(rows),
            execution_ms=elapsed_ms,
            ai_provider=ai_provider,
            ai_tokens_used=ai_tokens_used,
            ai_cost_usd=ai_cost_usd,
            status="EXECUTED",
        )
        return {
            "query_key": qkey,
            "entity": entity,
            "ast": parsed_spec.model_dump(),
            "complexity": complexity,
            "generated_sql": generated_sql,
            "row_count": len(rows),
            "execution_ms": round(elapsed_ms, 2),
            "rows": rows,
        }
    except PulseQLError as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        get_self_telemetry().record_pulseql(elapsed_ms, blocked=True)
        _record_pulseql_audit(
            db,
            org_id=org_id,
            actor_email=actor_email,
            natural_language=natural_language,
            ast_json=spec.model_dump() if spec is not None else {"raw_query": query_text or ""},
            generated_sql=f"BLOCKED: {exc}",
            row_count=0,
            execution_ms=elapsed_ms,
            ai_provider=ai_provider,
            ai_tokens_used=ai_tokens_used,
            ai_cost_usd=ai_cost_usd,
            status="BLOCKED",
        )
        raise
