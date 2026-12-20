"""Comprehensive compiler, correctness, security, and AI assistant tests for PulseQL."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.pulseql.ast import (
    FilterGroup,
    FilterPredicate,
    PulseQLQuerySpec,
    PulseQLSecurityError,
    measure_expression_depth,
)
from ai.pulseql.compiler import compile_and_execute_pulseql
from backend.app.db.models import (
    Incident,
    Organization,
    PulseQLAuditLog,
    TelemetrySpan,
)


def _seed_sample_telemetry(db: Session) -> None:
    now = datetime.now(UTC)
    for i in range(6):
        db.add(
            TelemetrySpan(
                organization_id=1,
                trace_id=f"pql-trace-{i}",
                span_id=f"pql-span-{i}",
                service_name="payment-service" if i < 4 else "order-service",
                operation_name="POST /payments/authorize" if i < 4 else "POST /orders",
                status_code="ERROR" if i == 0 else "OK",
                duration_ms=650.0 + i * 20 if i < 4 else 55.0,
                attributes_json={"db.fault_delay_ms": 500.0} if i < 4 else {},
                started_at=now - timedelta(minutes=5, seconds=i * 10),
            )
        )
    db.commit()


def test_pulseql_spec_example_latency_anomalies(client: TestClient, migrated_db: Session) -> None:
    _seed_sample_telemetry(migrated_db)
    q = (
        "FIND latency anomalies WHERE service = payment-service "
        "DURING last 30 minutes GROUP BY service ORDER BY p95_latency DESC LIMIT 10"
    )
    resp = client.post("/api/v1/pulseql/execute", json={"query_text": q})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["entity"] == "metrics"
    assert data["row_count"] == 1
    assert data["rows"][0]["service"] == "payment-service"
    assert data["rows"][0]["p95_latency_ms"] >= 650.0


def test_pulseql_valid_entities_and_aggregations(client: TestClient, migrated_db: Session) -> None:
    _seed_sample_telemetry(migrated_db)
    for q in (
        "FIND services WHERE layer = application ORDER BY service ASC LIMIT 20",
        "FIND processes LIMIT 10",
        "FIND problems LIMIT 10",
        "FIND changes DURING last 24 hours LIMIT 10",
        "FIND runbooks WHERE requires_approval = true LIMIT 10",
        "FIND traces SELECT COUNT(*) AS total, AVG(duration_ms) AS mean_ms "
        "WHERE status = OK DURING last 60 minutes GROUP BY service LIMIT 10",
        "FIND logs WHERE service CONTAINS payment DURING last 60 minutes LIMIT 10",
    ):
        resp = client.post("/api/v1/pulseql/execute", json={"query_text": q})
        assert resp.status_code == 200, f"Query failed: {q} -> {resp.text}"


def test_pulseql_structured_ast_execution(client: TestClient, migrated_db: Session) -> None:
    _seed_sample_telemetry(migrated_db)
    spec = {
        "version": "1.0",
        "entity": "traces",
        "select_fields": ["trace_id", "service", "duration_ms"],
        "where": {
            "kind": "group",
            "logic": "AND",
            "children": [
                {"kind": "predicate", "field": "service", "op": "=", "value": "payment-service"},
                {"kind": "predicate", "field": "duration_ms", "op": ">=", "value": 600},
            ],
        },
        "time_window_minutes": 30,
        "order_by": "duration_ms",
        "order_dir": "DESC",
        "limit": 10,
    }
    resp = client.post("/api/v1/pulseql/execute", json={"spec": spec})
    assert resp.status_code == 200, resp.text
    assert resp.json()["row_count"] == 4


def test_pulseql_depth_five_allowed_and_depth_six_rejected(
    migrated_db: Session,
) -> None:
    # Build nested FilterGroup of depth 5 (group->group->group->group->predicate = 5)
    p = FilterPredicate(field="status", op="=", value="New")
    d5 = FilterGroup(
        logic="AND",
        children=[
            FilterGroup(
                logic="OR",
                children=[
                    FilterGroup(
                        logic="NOT",
                        children=[FilterGroup(logic="AND", children=[p])],
                    )
                ],
            )
        ],
    )
    assert measure_expression_depth(d5) == 5
    ok_res = compile_and_execute_pulseql(
        migrated_db,
        org_id=1,
        actor_email="admin@northstar.example",
        spec=PulseQLQuerySpec(entity="incidents", where=d5, limit=10),
    )
    assert "query_key" in ok_res

    # Depth 6 MUST be rejected cleanly
    d6 = FilterGroup(logic="AND", children=[d5])
    assert measure_expression_depth(d6) == 6
    with pytest.raises(PulseQLSecurityError, match="depth 6"):
        compile_and_execute_pulseql(
            migrated_db,
            org_id=1,
            actor_email="admin@northstar.example",
            spec=PulseQLQuerySpec(entity="incidents", where=d6, limit=10),
        )


def test_pulseql_predicate_complexity_cap_enforced(migrated_db: Session) -> None:
    preds = [FilterPredicate(field="service", op="!=", value=f"svc-{i}") for i in range(21)]
    with pytest.raises(PulseQLSecurityError, match="complexity limit"):
        compile_and_execute_pulseql(
            migrated_db,
            org_id=1,
            actor_email="admin@northstar.example",
            spec=PulseQLQuerySpec(
                entity="traces",
                where=FilterGroup(logic="AND", children=preds),
            ),
        )


@pytest.mark.parametrize(
    "bad_query",
    [
        "SELECT * FROM users",
        "DROP TABLE incidents",
        "FIND incidents WHERE status = 'New'; DROP TABLE incidents",
        "FIND incidents WHERE status = 'New' -- bypass comment",
        "FIND incidents WHERE status = 'New' /* block comment */",
        "FIND incidents WHERE status = 'New' UNION SELECT password_hash FROM users",
        "FIND incidents WHERE title = 'x' PRAGMA table_info(users)",
        "FIND traces WHERE operation_name = 'x' SLEEP(5)",
        "FIND traces WHERE operation_name = 'x' BENCHMARK(100000, MD5('a'))",
        "INSERT INTO audit_events VALUES (1, 'spoof')",
    ],
)
def test_pulseql_blocks_sql_injection_and_raw_sql(client: TestClient, bad_query: str) -> None:
    resp = client.post("/api/v1/pulseql/execute", json={"query_text": bad_query})
    assert resp.status_code == 422, f"Expected 422 for query: {bad_query}"


@pytest.mark.parametrize(
    "forbidden_entity",
    [
        "users",
        "auth_sessions",
        "fault_injections",
        "evaluation_ground_truth",
        "audit_events",
        "secret_tokens",
    ],
)
def test_pulseql_blocks_forbidden_and_ground_truth_entities(
    client: TestClient, forbidden_entity: str
) -> None:
    resp = client.post(
        "/api/v1/pulseql/execute",
        json={"query_text": f"FIND {forbidden_entity} LIMIT 10"},
    )
    assert resp.status_code == 422
    assert "BLOCKED" or "forbidden" or "allowlist" in resp.text.lower()


@pytest.mark.parametrize(
    "bad_spec_query",
    [
        "FIND incidents WHERE password_hash = 'abc' LIMIT 10",
        "FIND traces WHERE organization_id = 2 LIMIT 10",
        "FIND incidents ORDER BY secret_col DESC LIMIT 10",
        "FIND incidents DURING last 99999 minutes LIMIT 10",
        "FIND incidents LIMIT 10000",
        "FIND",
        "FIND incidents WHERE",
        "FIND traces WHERE duration_ms ~ 500",
    ],
)
def test_pulseql_blocks_disallowed_columns_windows_limits_and_syntax(
    client: TestClient, bad_spec_query: str
) -> None:
    resp = client.post("/api/v1/pulseql/execute", json={"query_text": bad_spec_query})
    assert resp.status_code == 422


def test_pulseql_enforces_tenant_isolation_and_logs_audit(
    client: TestClient, migrated_db: Session
) -> None:
    other_org = Organization(name="Other Corp", slug="other-corp", industry="Other")
    migrated_db.add(other_org)
    migrated_db.flush()
    migrated_db.add(
        Incident(
            organization_id=other_org.id,
            incident_key="INC-OTHER-999",
            title="Isolated Tenant Secret Incident",
            severity="critical",
            priority="P1",
            status="New",
            affected_service="payment-service",
        )
    )
    migrated_db.commit()

    resp = client.post(
        "/api/v1/pulseql/execute",
        json={"query_text": "FIND incidents LIMIT 50"},
    )
    assert resp.status_code == 200
    assert all(r["incident_key"] != "INC-OTHER-999" for r in resp.json()["rows"])

    # Trigger one blocked query and confirm PulseQLAuditLog captured both EXECUTED and BLOCKED
    client.post("/api/v1/pulseql/execute", json={"query_text": "FIND users LIMIT 5"})
    logs = migrated_db.scalars(select(PulseQLAuditLog)).all()
    statuses = {entry.status for entry in logs}
    assert "EXECUTED" in statuses
    assert "BLOCKED" in statuses


def test_ai_investigation_evidence_first_abstention_and_approval(
    client: TestClient, migrated_db: Session
) -> None:
    # 1. Abstention when zero operational telemetry matches query window
    abstain_resp = client.post(
        "/api/v1/ai/investigate",
        json={"question": "Why did manufacturing-service slow down in the last 10 minutes?"},
    )
    assert abstain_resp.status_code == 200, abstain_resp.text
    ab_data = abstain_resp.json()
    assert ab_data["ai_mode"] == "deterministic_rule_mapper"
    assert ab_data["abstained"] is True
    assert ab_data["abstention_reason"] is not None

    # 2. Seed degraded spans + inject sandbox fault -> evidence-first response + pending proposal
    _seed_sample_telemetry(migrated_db)
    client.post(
        "/api/v1/faults/inject",
        json={"target_service": "payment-service", "fault_type": "latency", "intensity": 400.0},
    )

    inv_resp = client.post(
        "/api/v1/ai/investigate",
        json={"question": "Investigate payment-service latency anomalies over the last 30 minutes"},
    )
    assert inv_resp.status_code == 200, inv_resp.text
    inv = inv_resp.json()
    assert inv["abstained"] is False
    assert len(inv["evidence_references"]) >= 1
    assert len(inv["observed_facts"]) >= 1
    assert inv["pending_action_proposal"] is not None
    prop_key = inv["pending_action_proposal"]["proposal_key"]

    # Active fault STILL present until human explicitly approves remediation proposal
    active_before = client.get("/api/v1/faults?active_only=true").json()
    assert any(f["target_service"] == "payment-service" for f in active_before)

    # Read-only / non-approver user cannot approve AI proposal
    ro_create = client.post(
        "/api/v1/auth/users",
        json={
            "email_synthetic": "ro_ai@northstar.example",
            "display_name": "RO User",
            "role": "Executive Read-Only User",
            "password": "ReadOnly-Pass-123!",
        },
    )
    assert ro_create.status_code == 201
    ro_tok = client.post(
        "/api/v1/auth/login",
        json={"email_synthetic": "ro_ai@northstar.example", "password": "ReadOnly-Pass-123!"},
    ).json()["access_token"]
    # Can query PulseQL read-only
    assert (
        client.post(
            "/api/v1/pulseql/execute",
            json={"query_text": "FIND incidents LIMIT 5"},
            headers={"Authorization": f"Bearer {ro_tok}"},
        ).status_code
        == 200
    )
    # Blocked from AI remediation approval (403)
    assert (
        client.post(
            f"/api/v1/ai/proposals/{prop_key}/decide",
            json={"decision": "APPROVE"},
            headers={"Authorization": f"Bearer {ro_tok}"},
        ).status_code
        == 403
    )

    # Admin / SRE approves -> executes sandbox clear & records approval audit
    dec = client.post(
        f"/api/v1/ai/proposals/{prop_key}/decide",
        json={"decision": "APPROVE"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "EXECUTED"

    active_after = client.get("/api/v1/faults?active_only=true").json()
    assert all(f["target_service"] != "payment-service" for f in active_after)
