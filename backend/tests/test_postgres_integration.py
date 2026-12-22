"""Comprehensive PostgreSQL integration tests (executed in CI against postgres:16-alpine)."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from ai.pulseql.compiler import compile_and_execute_pulseql
from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine, get_db
from backend.app.main import create_app
from backend.app.services.audit_service import verify_audit_chain
from simulator.common.db import INITIAL_SKUS, SimJournalHeader, SimSKU, init_sim_db
from simulator.common.service_db import get_service_engine, init_service_tables
from simulator.services.finance_service.main import app as finance_app
from simulator.services.inventory_service.main import app as inventory_app
from simulator.services.payment_service.main import app as payment_app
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
    """Verify Alembic 0001..0005, RBAC auth, PulseQL, audit chain, & schemas on Postgres."""
    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", POSTGRES_TEST_URL)

    command.upgrade(cfg, "head")
    eng = create_db_engine(POSTGRES_TEST_URL)
    tables = set(inspect(eng).get_table_names())
    assert {
        "organizations",
        "users",
        "auth_sessions",
        "process_transactions",
        "integration_message_records",
        "scheduled_job_runs",
        "incidents",
        "problem_records",
        "change_requests",
        "runbook_documents",
        "slo_definitions",
        "pulseql_audit_logs",
        "benchmark_runs",
        "telemetry_metric_samples",
        "telemetry_log_records",
    }.issubset(tables)

    with Session(eng) as db:
        org = seed_northstar(db)
        assert org.slug == "northstar-industrial"
        chain = verify_audit_chain(db, organization_id=org.id)
        assert chain["verified"] is True

        pql = compile_and_execute_pulseql(
            db,
            org_id=org.id,
            actor_email="pg-ci@northstar.example",
            query_text="FIND services LIMIT 10",
        )
        assert pql["row_count"] >= 5

    # Control-plane API + Auth bootstrap on PostgreSQL
    app = create_app()
    app.dependency_overrides[get_db] = lambda: Session(eng)
    with TestClient(app) as tc:
        boot = tc.post(
            "/api/v1/auth/bootstrap",
            json={
                "email_synthetic": "admin@northstar.example",
                "password": "Postgres-CI-Pass-947!",
            },
        )
        assert boot.status_code in (201, 409)
        if boot.status_code == 201:
            hdrs = {"Authorization": f"Bearer {boot.json()['access_token']}"}
            assert tc.get("/api/v1/audit/verify", headers=hdrs).json()["verified"] is True
    eng.dispose()

    # Verify per-service isolated schemas + concurrency + payment idempotency + ledger balance
    monkeypatch.setenv("SIMULATOR_DATABASE_URL", POSTGRES_TEST_URL)
    init_service_tables("procurement-service", ProcurementBase, seed_fn=_seed_suppliers)
    init_sim_db(POSTGRES_TEST_URL, seed_skus=True, service_name="inventory-service")
    init_sim_db(POSTGRES_TEST_URL, seed_skus=False, service_name="payment-service")
    init_sim_db(POSTGRES_TEST_URL, seed_skus=False, service_name="finance-service")

    pg_proc = get_service_engine("procurement-service")
    with pg_proc.connect() as conn:
        res = conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'sim_procurement_service'"
            )
        ).fetchall()
        assert any(row[0] == "sim_suppliers" for row in res)

    pg_inv = get_service_engine("inventory-service")
    with Session(pg_inv) as idb:
        sku = idb.get(SimSKU, "NS-HYD-100")
        if sku is None:
            for code, name, price, qty, zone in INITIAL_SKUS:
                idb.add(
                    SimSKU(
                        sku=code,
                        name=name,
                        unit_price_cents=price,
                        available_qty=qty,
                        warehouse_zone=zone,
                    )
                )
            idb.commit()
        idb.execute(text("UPDATE sim_skus SET available_qty = 4 WHERE sku = 'NS-HYD-100'"))
        idb.commit()

    def _reserve(i: int) -> int:
        with TestClient(inventory_app) as itc:
            r = itc.post(
                "/reservations",
                json={
                    "order_id": f"PG-CONC-{i}",
                    "items": [{"sku": "NS-HYD-100", "quantity": 2}],
                },
            )
            return r.status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        outcomes = list(pool.map(_reserve, range(5)))
    assert outcomes.count(201) == 2
    assert outcomes.count(409) == 3

    with Session(pg_inv) as idb:
        rem = idb.scalar(select(SimSKU.available_qty).where(SimSKU.sku == "NS-HYD-100"))
        assert rem == 0

    # Payment idempotency under PostgreSQL
    with TestClient(payment_app) as ptc:
        p1 = ptc.post(
            "/payments/authorize",
            json={
                "order_id": "PG-PAY-1",
                "customer_ref": "CUST-PG-01",
                "amount_cents": 25000,
                "idempotency_key": "pg-idem-1",
            },
        )
        p2 = ptc.post(
            "/payments/authorize",
            json={
                "order_id": "PG-PAY-1",
                "customer_ref": "CUST-PG-01",
                "amount_cents": 25000,
                "idempotency_key": "pg-idem-1",
            },
        )
        assert p1.status_code == 201 and p2.status_code == 201
        assert p1.json()["payment_id"] == p2.json()["payment_id"]

    # Finance journal debit/credit balance check
    with TestClient(finance_app) as ftc:
        jf = ftc.post(
            "/invoices",
            json={
                "order_id": "PG-FIN-1",
                "payment_id": p1.json()["payment_id"],
                "amount_cents": 42000,
            },
        )
        assert jf.status_code == 201
        assert jf.json()["status"] == "RECONCILED"
        jid = jf.json()["journal_entry_id"]

    pg_fin = get_service_engine("finance-service")
    with Session(pg_fin) as fdb:
        hdr = fdb.get(SimJournalHeader, jid)
        assert hdr is not None
        assert hdr.total_debit_cents == 42000
        assert hdr.total_credit_cents == 42000
