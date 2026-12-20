"""Authentication, scrypt hashing, session lifecycle, and 11-role RBAC enforcement tests."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.rbac import ALL_ROLES, verify_password
from backend.app.db.models import AuditEvent, User


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email_synthetic": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_unauthenticated_access_blocked_and_bootstrap_lifecycle(
    anon_client: TestClient, migrated_db: Session
) -> None:
    assert anon_client.get("/api/v1/health").status_code == 200
    status_resp = anon_client.get("/api/v1/auth/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["bootstrap_required"] is True
    assert status_resp.json()["supported_roles"] == ALL_ROLES
    assert len(ALL_ROLES) == 11

    # Protected operational endpoints reject unauthenticated callers
    for path in (
        "/api/v1/incidents",
        "/api/v1/simulation/status",
        "/api/v1/faults",
        "/api/v1/audit/events",
        "/api/v1/auth/me",
    ):
        assert anon_client.get(path).status_code == 401

    assert anon_client.post("/api/v1/simulation/start", json={}).status_code == 401
    assert anon_client.post("/api/v1/faults/reset-all").status_code == 401

    # Seeded users must NOT have hardcoded/plaintext default passwords
    seeded_admin = migrated_db.scalar(
        select(User).where(User.email_synthetic == "admin@northstar.example")
    )
    assert seeded_admin is not None
    assert seeded_admin.password_hash is None

    # Bootstrap sets scrypt password hash and issues session token
    boot = anon_client.post(
        "/api/v1/auth/bootstrap",
        json={
            "email_synthetic": "admin@northstar.example",
            "password": "Northstar-Bootstrap-842!",
        },
    )
    assert boot.status_code == 201, boot.text
    admin_token = boot.json()["access_token"]
    assert boot.json()["user"]["role"] == "Enterprise Administrator"

    migrated_db.refresh(seeded_admin)
    assert seeded_admin.password_hash is not None
    assert seeded_admin.password_hash.startswith("scrypt$")
    assert "Northstar-Bootstrap-842!" not in seeded_admin.password_hash
    assert verify_password("Northstar-Bootstrap-842!", seeded_admin.password_hash)

    # Second bootstrap attempt is blocked cleanly
    second = anon_client.post(
        "/api/v1/auth/bootstrap",
        json={
            "email_synthetic": "admin@northstar.example",
            "password": "Another-Password-999!",
        },
    )
    assert second.status_code == 409

    # Wrong password records failure audit and returns 401
    bad = anon_client.post(
        "/api/v1/auth/login",
        json={"email_synthetic": "admin@northstar.example", "password": "wrong-password"},
    )
    assert bad.status_code == 401
    failed_audit = migrated_db.scalar(select(AuditEvent).where(AuditEvent.action == "LOGIN_FAILED"))
    assert failed_audit is not None

    # Logout revokes session token immediately
    me_ok = anon_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_token}"})
    assert me_ok.status_code == 200
    lo = anon_client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {admin_token}"})
    assert lo.status_code == 200
    me_revoked = anon_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert me_revoked.status_code == 401


def test_eleven_role_rbac_boundaries_and_audit(client: TestClient, migrated_db: Session) -> None:
    # Provision passwords for all 11 enterprise roles via Enterprise Administrator
    role_tokens: dict[str, str] = {}
    for idx, role in enumerate(ALL_ROLES):
        email = f"role_{idx}@northstar.example"
        pw = f"Role-Pass-{idx}-Secure!"
        up = client.post(
            "/api/v1/auth/users",
            json={
                "email_synthetic": email,
                "display_name": f"Synthetic {role}",
                "role": role,
                "password": pw,
            },
        )
        assert up.status_code == 201, up.text
        assert up.json()["role"] == role
        role_tokens[role] = _login(client, email, pw)

    # Executive Read-Only User: allowed read, blocked from mutations and audit logs
    exec_headers = {"Authorization": f"Bearer {role_tokens['Executive Read-Only User']}"}
    assert client.get("/api/v1/incidents", headers=exec_headers).status_code == 200
    assert client.get("/api/v1/audit/events", headers=exec_headers).status_code == 403
    assert client.post("/api/v1/simulation/start", json={}, headers=exec_headers).status_code == 403
    assert client.post("/api/v1/faults/reset-all", headers=exec_headers).status_code == 403
    assert client.post("/api/v1/incidents/detect", headers=exec_headers).status_code == 403
    assert client.get("/api/v1/auth/users", headers=exec_headers).status_code == 403

    # Compliance Auditor: allowed audit read, blocked from operational fault/simulation writes
    auditor_headers = {"Authorization": f"Bearer {role_tokens['Compliance Auditor']}"}
    assert client.get("/api/v1/audit/events", headers=auditor_headers).status_code == 200
    assert (
        client.post("/api/v1/simulation/start", json={}, headers=auditor_headers).status_code == 403
    )
    assert client.post("/api/v1/faults/reset-all", headers=auditor_headers).status_code == 403

    # SRE Engineer: allowed fault reset & simulation/incidents write, blocked from user management
    sre_headers = {"Authorization": f"Bearer {role_tokens['SRE Engineer']}"}
    assert client.post("/api/v1/faults/reset-all", headers=sre_headers).status_code == 200
    assert client.get("/api/v1/auth/users", headers=sre_headers).status_code == 403

    # Database Administrator: allowed fault reset, blocked from simulation start & user management
    dba_headers = {"Authorization": f"Bearer {role_tokens['Database Administrator']}"}
    assert client.post("/api/v1/faults/reset-all", headers=dba_headers).status_code == 200
    assert client.post("/api/v1/simulation/start", json={}, headers=dba_headers).status_code == 403
    assert client.get("/api/v1/auth/users", headers=dba_headers).status_code == 403

    # Admin updates role and deactivates user -> audited and enforced
    users = client.get("/api/v1/auth/users").json()
    target_user = next(u for u in users if u["email_synthetic"] == "role_10@northstar.example")
    patch_resp = client.patch(
        f"/api/v1/auth/users/{target_user['id']}",
        json={"role": "Compliance Auditor", "is_active": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["role"] == "Compliance Auditor"
    assert patch_resp.json()["is_active"] is False

    # Existing session of deactivated user is rejected immediately
    assert client.get("/api/v1/auth/me", headers=exec_headers).status_code == 401

    perm_audit = migrated_db.scalar(
        select(AuditEvent).where(AuditEvent.action == "PERMISSION_CHANGED")
    )
    assert perm_audit is not None
