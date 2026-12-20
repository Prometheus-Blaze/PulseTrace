from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from simulator.common import db as sim_db
from simulator.common.fault_hooks import check_fault_injection_allowed
from simulator.services.finance_service import main as finance_mod
from simulator.services.inventory_service import main as inventory_mod
from simulator.services.payment_service import main as payment_mod

finance_app = finance_mod.app
inventory_app = inventory_mod.app
payment_app = payment_mod.app


def _override_sim_db(mod, db_url: str):
    sim_db.init_sim_db(db_url, seed_skus=True)
    engine = sim_db.get_sim_engine(db_url)

    def _get_session():
        with Session(engine) as session:
            yield session

    mod.app.dependency_overrides[mod.get_db] = _get_session
    return engine


def test_fault_injection_defaults_disabled() -> None:
    guard = check_fault_injection_allowed()
    assert guard.enabled is False


def test_inventory_atomic_reserve_rejects_oversell_and_releases(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'inv.db').as_posix()}"
    engine = _override_sim_db(inventory_mod, db_url)
    try:
        with TestClient(inventory_app) as client:
            before = client.get("/skus/NS-PLC-420").json()["available_qty"]
            # Request more than available qty (180)
            bad = client.post(
                "/reservations",
                json={"order_id": "ORD-OVER", "items": [{"sku": "NS-PLC-420", "quantity": 250}]},
            )
            assert bad.status_code == 409
            assert bad.json()["error"]["code"] == "INSUFFICIENT_STOCK"
            assert client.get("/skus/NS-PLC-420").json()["available_qty"] == before

            good = client.post(
                "/reservations",
                json={"order_id": "ORD-OK", "items": [{"sku": "NS-PLC-420", "quantity": 5}]},
            )
            assert good.status_code == 201
            res_id = good.json()["reservation_id"]
            assert client.get("/skus/NS-PLC-420").json()["available_qty"] == before - 5

            # Releasing twice must be idempotent
            rel1 = client.post(f"/reservations/{res_id}/release")
            rel2 = client.post(f"/reservations/{res_id}/release")
            assert rel1.status_code == 200
            assert rel2.status_code == 200
            assert client.get("/skus/NS-PLC-420").json()["available_qty"] == before
    finally:
        inventory_app.dependency_overrides.clear()
        engine.dispose()


def test_payment_idempotency_key_prevents_double_charge(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'pay.db').as_posix()}"
    engine = _override_sim_db(payment_mod, db_url)
    try:
        with TestClient(payment_app) as client:
            payload = {
                "order_id": "ORD-IDEM",
                "customer_ref": "CUST-APEX",
                "idempotency_key": "IDEMP-FIXED-KEY-1",
                "amount_cents": 15000,
                "currency": "USD",
            }
            first = client.post("/payments/authorize", json=payload)
            second = client.post("/payments/authorize", json=payload)
            assert first.status_code == 201
            assert second.status_code == 201
            assert first.json()["payment_id"] == second.json()["payment_id"]
            assert second.json()["idempotent_replay"] is True
    finally:
        payment_app.dependency_overrides.clear()
        engine.dispose()


def test_finance_creates_balanced_journal_entry(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'fin.db').as_posix()}"
    engine = _override_sim_db(finance_mod, db_url)
    try:
        with TestClient(finance_app) as client:
            resp = client.post(
                "/invoices",
                json={
                    "order_id": "ORD-FIN1",
                    "payment_id": "PAY-FIN1",
                    "amount_cents": 49000,
                    "currency": "USD",
                },
            )
            assert resp.status_code == 201
            data = resp.json()
            assert data["status"] == "RECONCILED"
            with Session(engine) as db:
                jrn = db.scalar(
                    select(sim_db.SimJournalEntry).where(
                        sim_db.SimJournalEntry.journal_entry_id == data["journal_entry_id"]
                    )
                )
                assert jrn is not None
                assert jrn.amount_cents == 49000
                assert jrn.debit_account != jrn.credit_account
    finally:
        finance_app.dependency_overrides.clear()
        engine.dispose()
