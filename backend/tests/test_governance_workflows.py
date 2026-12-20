"""Governance workflow tests: Problems, Changes, Allowlisted Runbooks, and SLO/SLAs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.db.models import BusinessProcess, ProcessTransaction, TelemetrySpan


def _user_headers(client: TestClient, email: str, role: str, password: str) -> dict[str, str]:
    up = client.post(
        "/api/v1/auth/users",
        json={
            "email_synthetic": email,
            "display_name": role,
            "role": role,
            "password": password,
        },
    )
    assert up.status_code == 201, up.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email_synthetic": email, "password": password},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_problem_management_links_recurring_incidents(client: TestClient) -> None:
    # Seeded problems exist
    listed = client.get("/api/v1/problems")
    assert listed.status_code == 200
    assert any(p["problem_key"] == "PRB-0001" for p in listed.json())

    # Create two separate incidents and link both under a single problem record
    inc1 = client.post(
        "/api/v1/incidents",
        json={
            "title": "Inventory DB Timeout #1",
            "severity": "high",
            "priority": "P2",
            "affected_service": "inventory-service",
        },
    ).json()["incident_key"]
    inc2 = client.post(
        "/api/v1/incidents",
        json={
            "title": "Inventory DB Timeout #2",
            "severity": "high",
            "priority": "P2",
            "affected_service": "inventory-service",
        },
    ).json()["incident_key"]

    prob = client.post(
        "/api/v1/problems",
        json={
            "title": "Recurring Inventory Lock Contention",
            "root_cause_summary": "Unindexed SKU row contention",
            "known_error_ref": "KE-INV-009",
            "workaround": "Restart inventory workers",
            "corrective_action": "Add SKU+warehouse covering index",
            "affected_services": ["inventory-service"],
            "affected_processes": ["ORDER_TO_CASH"],
            "linked_incident_keys": [inc1],
        },
    )
    assert prob.status_code == 200, prob.text
    pkey = prob.json()["problem_key"]
    assert prob.json()["recurrence_count"] == 1

    # Link second incident and mark Resolved
    upd = client.patch(
        f"/api/v1/problems/{pkey}",
        json={"status": "Resolved", "link_incident_keys": [inc2]},
    )
    assert upd.status_code == 200
    assert upd.json()["recurrence_count"] == 2
    assert upd.json()["status"] == "Resolved"

    # Both incidents carry bidirectional problem_key link
    d1 = client.get(f"/api/v1/incidents/{inc1}").json()["incident"]
    d2 = client.get(f"/api/v1/incidents/{inc2}").json()["incident"]
    assert d1["problem_key"] == pkey
    assert d2["problem_key"] == pkey


def test_change_approval_rbac_deployment_and_rollback(client: TestClient) -> None:
    app_headers = _user_headers(
        client, "app_owner_test@northstar.example", "Application Owner", "App-Pass-789!"
    )
    chg_mgr_headers = _user_headers(
        client, "chg_mgr_test@northstar.example", "Change Manager", "Chg-Pass-789!"
    )

    chg = client.post(
        "/api/v1/changes",
        json={
            "title": "Tune Payment Timeout Pool",
            "category": "Normal",
            "risk_level": "High",
            "target_service": "payment-service",
            "implementation_plan": "Adjust pool maxWait to 1200ms",
            "validation_plan": "Check p95 latency",
            "rollback_plan": "Restore 500ms default",
        },
        headers=app_headers,
    )
    assert chg.status_code == 200, chg.text
    ckey = chg.json()["change_key"]
    assert chg.json()["status"] == "Requested"

    # Unapproved deployment blocked cleanly
    early_deploy = client.post(f"/api/v1/changes/{ckey}/deploy", json={}, headers=app_headers)
    assert early_deploy.status_code == 422

    # Application Owner lacks changes:approve permission
    unauth_approve = client.post(f"/api/v1/changes/{ckey}/approve", headers=app_headers)
    assert unauth_approve.status_code == 403

    # Change Manager approves, then owner deploys & rolls back cleanly
    appr = client.post(f"/api/v1/changes/{ckey}/approve", headers=chg_mgr_headers)
    assert appr.status_code == 200
    assert appr.json()["status"] == "Approved"

    dep = client.post(f"/api/v1/changes/{ckey}/deploy", json={}, headers=app_headers)
    assert dep.status_code == 200
    assert dep.json()["status"] == "Deployed"
    assert dep.json()["deployed_at"] is not None

    rb = client.post(f"/api/v1/changes/{ckey}/rollback", headers=app_headers)
    assert rb.status_code == 200
    assert rb.json()["status"] == "RolledBack"


def test_runbook_allowlist_and_approval_execution(client: TestClient) -> None:
    # Reject arbitrary shell or unknown runbook action code
    unsafe = client.post(
        "/api/v1/runbooks",
        json={
            "title": "Unsafe Shell Command Runbook",
            "steps": [{"step": 1, "action_code": "EXEC_SHELL_RM_RF"}],
        },
    )
    assert unsafe.status_code == 422

    actions = client.get("/api/v1/runbooks/actions")
    assert actions.status_code == 200
    assert "CLEAR_SERVICE_FAULTS" in actions.json()["allowlisted_actions"]

    # Requires approval runbook pauses at PendingApproval until authorized approver approves
    app_headers = _user_headers(
        client, "app_rbk@northstar.example", "Application Owner", "App-Rbk-Pass-12!"
    )
    dba_headers = _user_headers(
        client, "dba_rbk@northstar.example", "Database Administrator", "Dba-Rbk-Pass-12!"
    )
    ic_headers = _user_headers(
        client, "ic_rbk@northstar.example", "Incident Commander", "Ic-Rbk-Pass-12!"
    )

    # Inject a fault so RBK-0001 has real effect clearing payment-service fault
    client.post(
        "/api/v1/faults/inject",
        json={"target_service": "payment-service", "fault_type": "latency", "intensity": 400.0},
    )

    exec_req = client.post(
        "/api/v1/runbooks/RBK-0001/execute",
        json={},
        headers=dba_headers,
    )
    assert exec_req.status_code == 200, exec_req.text
    ex_key = exec_req.json()["execution_key"]
    assert exec_req.json()["status"] == "PendingApproval"

    # Application Owner lacks ai:approve_action permission -> 403
    bad_appr = client.post(
        f"/api/v1/runbooks/executions/{ex_key}/approve",
        headers=app_headers,
    )
    assert bad_appr.status_code == 403

    # Incident Commander approves -> allowlisted steps run & clear payment fault
    good_appr = client.post(
        f"/api/v1/runbooks/executions/{ex_key}/approve",
        headers=ic_headers,
    )
    assert good_appr.status_code == 200, good_appr.text
    assert good_appr.json()["status"] == "Completed"
    assert len(good_appr.json()["step_results"]) == 3

    active_faults = client.get("/api/v1/faults?active_only=true").json()
    assert all(f["target_service"] != "payment-service" for f in active_faults)


def test_slo_and_sla_calculation_with_error_budget(
    client: TestClient, migrated_db: Session
) -> None:
    now = datetime.now(UTC)
    for i in range(10):
        migrated_db.add(
            TelemetrySpan(
                organization_id=1,
                trace_id=f"slo-trace-{i}",
                span_id=f"slo-span-{i}",
                service_name="payment-service",
                operation_name="POST /payments/authorize",
                status_code="ERROR" if i == 0 else "OK",
                duration_ms=100.0 if i > 0 else 450.0,
                attributes_json={},
                started_at=now - timedelta(minutes=5),
            )
        )
    o2c = migrated_db.query(BusinessProcess).filter(BusinessProcess.code == "ORDER_TO_CASH").one()
    for i in range(5):
        migrated_db.add(
            ProcessTransaction(
                organization_id=1,
                process_id=o2c.id,
                transaction_key=f"SLO-ORD-{i}",
                status="COMPLETED" if i < 4 else "FAILED",
                started_at=now - timedelta(minutes=4),
                completed_at=now - timedelta(minutes=3),
            )
        )
    migrated_db.commit()

    slos = client.get("/api/v1/slos")
    assert slos.status_code == 200
    items = {s["slo_key"]: s for s in slos.json()}
    assert "SLO-AVAIL-PAY" in items
    assert items["SLO-AVAIL-PAY"]["objective_type"] == "SLO"
    assert items["SLO-AVAIL-PAY"]["actual_value"] == 90.0
    assert items["SLO-AVAIL-PAY"]["breached"] is True
    assert items["SLA-PROC-O2C"]["objective_type"] == "SLA"
    assert items["SLA-PROC-O2C"]["actual_value"] == 80.0

    # Create custom SLO and reject unsupported metric
    bad = client.post(
        "/api/v1/slos",
        json={"name": "Bad Metric", "metric_name": "drop_table", "target_value": 99.0},
    )
    assert bad.status_code == 422

    created = client.post(
        "/api/v1/slos",
        json={
            "name": "Warehouse P95 Budget",
            "objective_type": "SLO",
            "target_service": "warehouse-service",
            "metric_name": "p95_latency_ms",
            "target_value": 300.0,
        },
    )
    assert created.status_code == 200
    assert created.json()["metric_name"] == "p95_latency_ms"
