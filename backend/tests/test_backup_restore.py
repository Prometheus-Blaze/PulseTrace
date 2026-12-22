"""Runtime verification of online SQLite backup, SHA-256 manifest, restore, and retention."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.models import AuditEvent, Organization, TelemetrySpan
from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine
from backend.app.services.retention_service import apply_retention_policy
from scripts.backup_restore import backup_sqlite_db, verify_and_restore_sqlite_db


def test_sqlite_backup_restore_integrity_and_tamper_detection(tmp_path: Path) -> None:
    src_db = tmp_path / "source.db"
    eng = create_db_engine(f"sqlite:///{src_db.as_posix()}")
    Base.metadata.create_all(eng)
    factory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as s:
        seed_northstar(s)
    eng.dispose()

    bak_info = backup_sqlite_db(src_db, tmp_path / "backups")
    assert bak_info["integrity_check"].lower() == "ok"
    bak_file = Path(bak_info["backup_file"])
    manifest_file = Path(bak_info["manifest_file"])
    assert bak_file.exists() and manifest_file.exists()

    # Valid restore matches row counts identically
    restored = tmp_path / "restored.db"
    res = verify_and_restore_sqlite_db(bak_file, manifest_file, restored)
    assert res["sha256_verified"] is True
    assert res["integrity_check"].lower() == "ok"
    assert res["tables_verified"] >= 10

    # Tampering with backup file must be rejected by SHA-256 manifest verification
    tampered_bak = tmp_path / "tampered.db"
    tampered_bak.write_bytes(bak_file.read_bytes() + b"corrupt")
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        verify_and_restore_sqlite_db(tampered_bak, manifest_file, tmp_path / "bad.db")

    # Confirm restored DB is readable via SQLite directly
    con = sqlite3.connect(str(restored))
    try:
        org_cnt = con.execute("SELECT COUNT(*) FROM organizations").fetchone()[0]
        assert org_cnt == 1
    finally:
        con.close()


def test_retention_policy_dry_run_and_preserves_immutable_audit(tmp_path: Path) -> None:
    db_file = tmp_path / "ret.db"
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(eng)
    factory = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    old_ts = datetime.now(UTC) - timedelta(days=120)
    with factory() as s:
        seed_northstar(s)
        org = s.scalar(select(Organization))
        assert org is not None
        s.add(
            TelemetrySpan(
                organization_id=org.id,
                trace_id="old-tr",
                span_id="old-sp",
                service_name="payment-service",
                operation_name="GET /old",
                status_code="OK",
                duration_ms=12.0,
                attributes_json={},
                started_at=old_ts,
            )
        )
        s.add(
            AuditEvent(
                organization_id=org.id,
                actor_type="system",
                actor_id="test",
                action="OLD_AUDIT",
                resource_type="test",
                resource_id="1",
                details_json={},
                occurred_at=old_ts,
            )
        )
        s.commit()

        dry = apply_retention_policy(s, org.id, dry_run=True)
        assert dry["tables"]["telemetry_spans"]["eligible_rows"] == 1
        assert dry["tables"]["telemetry_spans"]["deleted_rows"] == 0

        applied = apply_retention_policy(s, org.id, dry_run=False)
        assert applied["tables"]["telemetry_spans"]["deleted_rows"] == 1
        # Immutable audit events are preserved regardless of age
        aud_cnt = len(
            s.scalars(select(AuditEvent).where(AuditEvent.organization_id == org.id)).all()
        )
        assert aud_cnt >= 1
    eng.dispose()
