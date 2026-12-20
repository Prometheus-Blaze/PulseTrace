"""Opt-in PostgreSQL integration tests (skipped automatically when POSTGRES_TEST_URL is unset)."""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine
from simulator.common.service_db import get_service_engine, init_service_tables
from simulator.services.procurement_service.main import ProcurementBase, _seed_suppliers

POSTGRES_TEST_URL = os.environ.get("POSTGRES_TEST_URL", "").strip()
ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.mark.postgres
@pytest.mark.skipif(
    not POSTGRES_TEST_URL, reason="POSTGRES_TEST_URL not set; skipping Postgres test."
)
def test_postgres_migrations_seed_and_isolated_service_schemas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Alembic migrations + Northstar seed + isolated schema creation on PostgreSQL."""
    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", POSTGRES_TEST_URL)

    command.upgrade(cfg, "head")
    eng = create_db_engine(POSTGRES_TEST_URL)
    tables = set(inspect(eng).get_table_names())
    assert "process_transactions" in tables
    assert "integration_message_records" in tables
    assert "scheduled_job_runs" in tables

    with Session(eng) as db:
        org = seed_northstar(db)
        assert org.slug == "northstar-industrial"
    eng.dispose()

    monkeypatch.setenv("SIMULATOR_DATABASE_URL", POSTGRES_TEST_URL)
    init_service_tables("procurement-service", ProcurementBase, seed_fn=_seed_suppliers)
    pg_svc_eng = get_service_engine("procurement-service")
    with pg_svc_eng.connect() as conn:
        res = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'sim_procurement_service'"
            )
        ).fetchall()
        assert any(row[0] == "sim_suppliers" for row in res)
    pg_svc_eng.dispose()
