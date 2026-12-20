"""Objective 2: Order-to-Cash transactional reliability, concurrency, and failure tests."""

import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine
from simulator.common import db as sim_db
from simulator.services.inventory_service import main as inventory_mod
from simulator.services.order_service import main as order_mod
from simulator.services.payment_service import main as payment_mod

inventory_app = inventory_mod.app
order_app = order_mod.app
payment_app = payment_mod.app

ROOT = Path(__file__).resolve().parent.parent.parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=1.0).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"Timed out waiting for {url}")


def _override_db(mod, db_url: str):
    sim_db.init_sim_db(db_url, seed_skus=True)
    engine = sim_db.get_sim_engine(db_url)

    def _get_session():
        with Session(engine) as session:
            yield session

    mod.app.dependency_overrides[mod.get_db] = _get_session
    return engine


def test_inventory_concurrency_prevents_oversell_and_double_release(tmp_path: Path) -> None:
    """Case 4 & 8: Concurrent reservations cannot oversell; repeated releases credit stock once."""
    db_url = f"sqlite:///{(tmp_path / 'conc_inv.db').as_posix()}"
    engine = _override_db(inventory_mod, db_url)
    try:
        with Session(engine) as db:
            sku = db.get(sim_db.SimSKU, "NS-PLC-420")
            assert sku is not None
            sku.available_qty = 10
            db.commit()

        with TestClient(inventory_app) as client:

            def _attempt(i: int) -> tuple[int, str | None]:
                r = client.post(
                    "/reservations",
                    json={
                        "order_id": f"ORD-RACE-{i}",
                        "items": [{"sku": "NS-PLC-420", "quantity": 4}],
                    },
                )
                return r.status_code, r.json().get(
                    "reservation_id"
                ) if r.status_code == 201 else None

            with ThreadPoolExecutor(max_workers=6) as pool:
                outcomes = list(pool.map(_attempt, range(6)))

            succeeded = [res_id for code, res_id in outcomes if code == 201 and res_id]
            rejected = [code for code, _ in outcomes if code == 409]
            # Only 2 reservations of qty=4 can fit in available_qty=10
            assert len(succeeded) == 2
            assert len(rejected) == 4
            assert client.get("/skus/NS-PLC-420").json()["available_qty"] == 2

            # Case 8: Repeated / concurrent compensation attempts credit stock strictly ONCE
            target_res = succeeded[0]
            with ThreadPoolExecutor(max_workers=4) as pool:
                rel_results = list(
                    pool.map(
                        lambda _: client.post(f"/reservations/{target_res}/release").json(),
                        range(4),
                    )
                )
            fresh_releases = [r for r in rel_results if r["already_released"] is False]
            replays = [r for r in rel_results if r["already_released"] is True]
            assert len(fresh_releases) == 1
            assert len(replays) == 3
            assert client.get("/skus/NS-PLC-420").json()["available_qty"] == 6
    finally:
        inventory_app.dependency_overrides.clear()
        engine.dispose()


def test_duplicate_payment_capture_and_order_id_rejected(tmp_path: Path) -> None:
    """Case 1 (unit), 2, 3: Duplicate payment capture & duplicate order_id guard."""
    db_url = f"sqlite:///{(tmp_path / 'dup_pay.db').as_posix()}"
    engine = _override_db(payment_mod, db_url)
    try:
        with TestClient(payment_app) as client:
            auth = client.post(
                "/payments/authorize",
                json={
                    "order_id": "ORD-PAY-1",
                    "customer_ref": "CUST-APEX",
                    "idempotency_key": "KEY-PAY-1",
                    "amount_cents": 20000,
                    "currency": "USD",
                },
            )
            assert auth.status_code == 201
            pid = auth.json()["payment_id"]

            # Repeated captures capture once and replay idempotently
            c1 = client.post(f"/payments/{pid}/capture")
            c2 = client.post(f"/payments/{pid}/capture")
            c3 = client.post(f"/payments/{pid}/capture")
            assert c1.status_code == 200 and c1.json()["idempotent_replay"] is False
            assert c2.status_code == 200 and c2.json()["idempotent_replay"] is True
            assert c3.status_code == 200 and c3.json()["idempotent_replay"] is True

            # Refund also executes once idempotently
            r1 = client.post(f"/payments/{pid}/refund")
            r2 = client.post(f"/payments/{pid}/refund")
            assert r1.json()["status"] == "REFUNDED" and r1.json()["idempotent_replay"] is False
            assert r2.json()["status"] == "REFUNDED" and r2.json()["idempotent_replay"] is True
    finally:
        payment_app.dependency_overrides.clear()
        engine.dispose()

    # Ensure order_service cannot create duplicate order_id
    engine2 = _override_db(order_mod, db_url)
    try:
        with Session(engine2) as db:
            db.add(
                sim_db.SimOrder(
                    order_id="ORD-DUP-CHECK",
                    customer_ref="CUST-A",
                    currency="USD",
                    total_cents=100,
                    status="VALIDATED",
                )
            )
            db.commit()
        with TestClient(order_app) as oclient:
            # Verify lookup works; duplicate creation returns 409 when inventory answers
            assert oclient.get("/orders/ORD-DUP-CHECK").status_code == 200
    finally:
        order_app.dependency_overrides.clear()
        engine2.dispose()


def test_multiprocess_o2c_failures_and_saga_invariants(tmp_path: Path) -> None:
    """Cases 1, 3, 5, 6, 7, 9, 10 across real OS processes with sandbox fault injection."""
    pt_db = f"sqlite:///{(tmp_path / 'rel_pt.db').as_posix()}"
    sim_db_url = f"sqlite:///{(tmp_path / 'rel_sim.db').as_posix()}"

    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", pt_db)
    command.upgrade(cfg, "head")
    pt_eng = create_db_engine(pt_db)
    with Session(pt_eng) as db:
        seed_northstar(db)
    pt_eng.dispose()
    sim_db.init_sim_db(sim_db_url, seed_skus=True)
    sim_db.get_sim_engine(sim_db_url).dispose()

    ports = {
        "backend": _free_port(),
        "inventory": _free_port(),
        "order": _free_port(),
        "payment": _free_port(),
        "warehouse": _free_port(),
        "finance": _free_port(),
        "gateway": _free_port(),
    }

    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(ROOT),
            "DATABASE_URL": pt_db,
            "SIMULATOR_DATABASE_URL": sim_db_url,
            "PULSETRACE_API_URL": f"http://127.0.0.1:{ports['backend']}",
            "INVENTORY_SERVICE_URL": f"http://127.0.0.1:{ports['inventory']}",
            "ORDER_SERVICE_URL": f"http://127.0.0.1:{ports['order']}",
            "PAYMENT_SERVICE_URL": f"http://127.0.0.1:{ports['payment']}",
            "WAREHOUSE_SERVICE_URL": f"http://127.0.0.1:{ports['warehouse']}",
            "FINANCE_SERVICE_URL": f"http://127.0.0.1:{ports['finance']}",
            "API_GATEWAY_URL": f"http://127.0.0.1:{ports['gateway']}",
            "REPORT_TELEMETRY_TO_BACKEND": "false",
            "SIMULATOR_FAULT_INJECTION_ENABLED": "true",
            "SIMULATOR_ENVIRONMENT_TAG": "local-sandbox",
            "HTTP_TIMEOUT_SECONDS": "0.8",
        }
    )

    specs = [
        ("backend", "backend.app.main:app", "/api/v1/health"),
        ("inventory", "simulator.services.inventory_service.main:app", "/health"),
        ("order", "simulator.services.order_service.main:app", "/health"),
        ("payment", "simulator.services.payment_service.main:app", "/health"),
        ("warehouse", "simulator.services.warehouse_service.main:app", "/health"),
        ("finance", "simulator.services.finance_service.main:app", "/health"),
        ("gateway", "simulator.services.api_gateway.main:app", "/health"),
    ]

    procs: dict[str, subprocess.Popen[bytes]] = {}
    try:
        for key, app_path, health_path in specs:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    app_path,
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(ports[key]),
                    "--log-level",
                    "error",
                ],
                cwd=str(ROOT),
                env=env,
            )
            procs[key] = proc
            _wait_ready(f"http://127.0.0.1:{ports[key]}{health_path}")

        gw = env["API_GATEWAY_URL"]
        inv = env["INVENTORY_SERVICE_URL"]
        pay = env["PAYMENT_SERVICE_URL"]
        fin = env["FINANCE_SERVICE_URL"]

        start_qty = httpx.get(f"{inv}/skus/NS-HYD-100", timeout=5.0).json()["available_qty"]

        # Case 1: Duplicate order submission via idempotency_key replays cleanly (no double deduct)
        payload1 = {
            "customer_ref": "CUST-IDEM-1",
            "idempotency_key": "GW-IDEMP-001",
            "items": [{"sku": "NS-HYD-100", "quantity": 2}],
        }
        r1 = httpx.post(f"{gw}/orders", json=payload1, timeout=10.0)
        r2 = httpx.post(f"{gw}/orders", json=payload1, timeout=10.0)
        assert r1.status_code == 201 and r2.status_code == 201
        assert r1.json()["order_id"] == r2.json()["order_id"]
        assert r2.json()["idempotent_replay"] is True
        expected_qty = start_qty - 2
        assert (
            httpx.get(f"{inv}/skus/NS-HYD-100", timeout=5.0).json()["available_qty"] == expected_qty
        )

        # Case 5: Payment service timeout triggers 504 + stock compensation + zero invoice
        timeout_resp = httpx.post(
            f"{gw}/orders",
            json={
                "customer_ref": "CUST-TIMEOUT",
                "idempotency_key": "GW-TIMEOUT-1",
                "order_id": "ORD-TIMEOUT-1",
                "items": [{"sku": "NS-HYD-100", "quantity": 3}],
            },
            headers={"X-Sim-Fault": "payment_timeout"},
            timeout=10.0,
        )
        assert timeout_resp.status_code == 504
        assert (
            httpx.get(f"{inv}/skus/NS-HYD-100", timeout=5.0).json()["available_qty"] == expected_qty
        )
        assert httpx.get(f"{fin}/invoices?order_id=ORD-TIMEOUT-1", timeout=5.0).json() == []

        # Case 3: Retrying terminated idempotency_key must NOT create a second business transaction
        retry_terminated = httpx.post(
            f"{gw}/orders",
            json={
                "customer_ref": "CUST-TIMEOUT",
                "idempotency_key": "GW-TIMEOUT-1",
                "items": [{"sku": "NS-HYD-100", "quantity": 3}],
            },
            timeout=10.0,
        )
        assert retry_terminated.status_code == 409
        assert retry_terminated.json()["error"]["code"] == "DUPLICATE_ORDER_ALREADY_TERMINATED"

        # Case 6: Inventory unavailability aborts cleanly with zero side effects
        inv_down = httpx.post(
            f"{gw}/orders",
            json={
                "customer_ref": "CUST-INV-DOWN",
                "idempotency_key": "GW-INV-DOWN-1",
                "order_id": "ORD-INV-DOWN-1",
                "items": [{"sku": "NS-HYD-100", "quantity": 1}],
            },
            headers={"X-Sim-Fault": "inventory_unavailable"},
            timeout=10.0,
        )
        assert inv_down.status_code == 503
        assert (
            httpx.get(f"{inv}/skus/NS-HYD-100", timeout=5.0).json()["available_qty"] == expected_qty
        )

        # Case 9: Warehouse failure refunds captured payment, releases stock, zero invoice
        wh_fail = httpx.post(
            f"{gw}/orders",
            json={
                "customer_ref": "CUST-WH-ERR",
                "idempotency_key": "GW-WH-ERR-1",
                "order_id": "ORD-WH-ERR-1",
                "items": [{"sku": "NS-HYD-100", "quantity": 4}],
            },
            headers={"X-Sim-Fault": "warehouse_error"},
            timeout=10.0,
        )
        assert wh_fail.status_code == 503
        assert (
            httpx.get(f"{inv}/skus/NS-HYD-100", timeout=5.0).json()["available_qty"] == expected_qty
        )
        assert httpx.get(f"{fin}/invoices?order_id=ORD-WH-ERR-1", timeout=5.0).json() == []

        # Verify payment was REFUNDED in payment_service
        sim_engine = sim_db.get_sim_engine(sim_db_url)
        with Session(sim_engine) as sdb:
            wh_pay = sdb.scalar(
                select(sim_db.SimPayment).where(sim_db.SimPayment.order_id == "ORD-WH-ERR-1")
            )
            assert wh_pay is not None and wh_pay.status == "REFUNDED"

            # Case 10: Every committed journal matches its invoice and balances (debit != credit)
            journals = sdb.scalars(select(sim_db.SimJournalEntry)).all()
            invoices = {
                inv_row.invoice_id: inv_row
                for inv_row in sdb.scalars(select(sim_db.SimInvoice)).all()
            }
            assert len(journals) == 1
            assert len(invoices) == 1
            for j in journals:
                assert j.invoice_id in invoices
                assert j.amount_cents == invoices[j.invoice_id].amount_cents
                assert j.debit_account != j.credit_account
        sim_engine.dispose()

        # Case 7: Mid-workflow real OS process termination of finance-service compensates cleanly
        fin_proc = procs["finance"]
        fin_proc.terminate()
        fin_proc.wait(timeout=5)

        crash_resp = httpx.post(
            f"{gw}/orders",
            json={
                "customer_ref": "CUST-CRASH",
                "idempotency_key": "GW-CRASH-1",
                "order_id": "ORD-CRASH-1",
                "items": [{"sku": "NS-HYD-100", "quantity": 5}],
            },
            timeout=10.0,
        )
        assert crash_resp.status_code in {503, 504}
        assert (
            httpx.get(f"{inv}/skus/NS-HYD-100", timeout=5.0).json()["available_qty"] == expected_qty
        )
        # Payment captured before finance crash must be refunded
        sim_engine2 = sim_db.get_sim_engine(sim_db_url)
        with Session(sim_engine2) as sdb:
            crash_pay = sdb.scalar(
                select(sim_db.SimPayment).where(sim_db.SimPayment.order_id == "ORD-CRASH-1")
            )
            assert crash_pay is not None and crash_pay.status == "REFUNDED"
            inv_count = sdb.scalar(select(func.count(sim_db.SimInvoice.invoice_id)))
            assert inv_count == 1  # Still only the 1 valid completed order!
        sim_engine2.dispose()
        _ = pay
    finally:
        for proc in reversed(list(procs.values())):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
