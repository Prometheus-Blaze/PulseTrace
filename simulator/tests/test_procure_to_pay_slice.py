"""Slice 5 tests: Procure-to-Pay end-to-end, approval rejection, 3-way variance & recovery."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine
from simulator.common import db as sim_db
from simulator.common.service_db import get_service_engine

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


def _bootstrap_headers(pt_url: str) -> dict[str, str]:
    resp = httpx.post(
        f"{pt_url}/api/v1/auth/bootstrap",
        json={
            "email_synthetic": "admin@northstar.example",
            "password": "Sim-Subprocess-Pass-123!",
        },
        timeout=5.0,
    )
    resp.raise_for_status()
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_procure_to_pay_happy_path_rejection_and_variance_recovery(tmp_path: Path) -> None:
    pt_db = f"sqlite:///{(tmp_path / 'pt_p2p.db').as_posix()}"
    sim_db_dir = (tmp_path / "p2p_dbs").as_posix()

    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", pt_db)
    command.upgrade(cfg, "head")
    eng = create_db_engine(pt_db)
    with Session(eng) as db:
        seed_northstar(db)
    eng.dispose()

    ports = {
        "backend": _free_port(),
        "inventory": _free_port(),
        "warehouse": _free_port(),
        "payment": _free_port(),
        "finance": _free_port(),
        "notification": _free_port(),
        "integration": _free_port(),
        "procurement": _free_port(),
    }

    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(ROOT),
            "DATABASE_URL": pt_db,
            "SIMULATOR_DATABASE_URL": "",
            "SIMULATOR_DB_DIR": sim_db_dir,
            "PULSETRACE_API_URL": f"http://127.0.0.1:{ports['backend']}",
            "INVENTORY_SERVICE_URL": f"http://127.0.0.1:{ports['inventory']}",
            "WAREHOUSE_SERVICE_URL": f"http://127.0.0.1:{ports['warehouse']}",
            "PAYMENT_SERVICE_URL": f"http://127.0.0.1:{ports['payment']}",
            "FINANCE_SERVICE_URL": f"http://127.0.0.1:{ports['finance']}",
            "NOTIFICATION_SERVICE_URL": f"http://127.0.0.1:{ports['notification']}",
            "INTEGRATION_GATEWAY_URL": f"http://127.0.0.1:{ports['integration']}",
            "PROCUREMENT_SERVICE_URL": f"http://127.0.0.1:{ports['procurement']}",
            "REPORT_TELEMETRY_TO_BACKEND": "true",
        }
    )

    sim_db.init_sim_db(f"sqlite:///{sim_db_dir}/inventory_service.db", seed_skus=True)
    get_service_engine("inventory-service").dispose()

    specs = [
        ("backend", "backend.app.main:app", "/api/v1/health"),
        ("inventory", "simulator.services.inventory_service.main:app", "/health"),
        ("warehouse", "simulator.services.warehouse_service.main:app", "/health"),
        ("payment", "simulator.services.payment_service.main:app", "/health"),
        ("finance", "simulator.services.finance_service.main:app", "/health"),
        ("notification", "simulator.services.notification_service.main:app", "/health"),
        ("integration", "simulator.services.integration_gateway.main:app", "/health"),
        ("procurement", "simulator.services.procurement_service.main:app", "/health"),
    ]

    procs: list[subprocess.Popen[bytes]] = []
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
            procs.append(proc)
            _wait_ready(f"http://127.0.0.1:{ports[key]}{health_path}")

        proc_url = env["PROCUREMENT_SERVICE_URL"]
        inv_url = env["INVENTORY_SERVICE_URL"]
        notif_url = env["NOTIFICATION_SERVICE_URL"]
        pt_url = env["PULSETRACE_API_URL"]

        raw_start = httpx.get(f"{inv_url}/skus/RAW-STEEL-BAR", timeout=5.0).json()["available_qty"]

        # 1. Happy-path Procure-to-Pay
        ok = httpx.post(
            f"{proc_url}/procure-to-pay/execute",
            json={
                "requester_id": "ops@northstar.example",
                "approver_id": "bpo@northstar.example",
                "supplier_id": "SUP-RHEIN-STEEL",
                "sku": "RAW-STEEL-BAR",
                "quantity": 10,
                "unit_price_cents": 2500,
            },
            timeout=15.0,
        )
        assert ok.status_code == 201, ok.text
        p2p_data = ok.json()
        assert p2p_data["status"] == "COMPLETED"
        po_id = p2p_data["po_id"]
        assert httpx.get(f"{inv_url}/skus/RAW-STEEL-BAR", timeout=5.0).json()["available_qty"] == (
            raw_start + 10
        )

        # Cross-ID search & stage completeness in PulseTrace
        pt_hdrs = _bootstrap_headers(pt_url)
        search = httpx.get(
            f"{pt_url}/api/v1/transactions/search?q={po_id}", headers=pt_hdrs, timeout=5.0
        ).json()
        assert len(search) == 1 and search[0]["status"] == "COMPLETED"
        detail = httpx.get(
            f"{pt_url}/api/v1/transactions/{p2p_data['transaction_key']}",
            headers=pt_hdrs,
            timeout=5.0,
        ).json()
        assert len(detail["events"]) == 9

        # Async notifications delivered (po_approved + ap_settled) with matching trace_id
        ntfs = httpx.get(f"{notif_url}/notifications?business_key={po_id}", timeout=5.0).json()
        assert len(ntfs) == 2
        assert {n["event_type"] for n in ntfs} == {
            "procurement.po_approved",
            "procurement.ap_settled",
        }
        assert all(n["trace_id"] == p2p_data["trace_id"] for n in ntfs)

        # 2. Failed approval (self-approval blocked; zero stock change)
        bad_auth = httpx.post(
            f"{proc_url}/procure-to-pay/execute",
            json={
                "requester_id": "ops@northstar.example",
                "approver_id": "ops@northstar.example",
                "supplier_id": "SUP-RHEIN-STEEL",
                "sku": "RAW-STEEL-BAR",
                "quantity": 5,
                "unit_price_cents": 2500,
            },
            timeout=10.0,
        )
        assert bad_auth.status_code == 403
        assert httpx.get(f"{inv_url}/skus/RAW-STEEL-BAR", timeout=5.0).json()["available_qty"] == (
            raw_start + 10
        )

        # 3. Three-way match discrepancy (ordered 10, received 8, billed 10) -> blocked -> override!
        var_resp = httpx.post(
            f"{proc_url}/procure-to-pay/execute",
            json={
                "requester_id": "ops@northstar.example",
                "approver_id": "bpo@northstar.example",
                "supplier_id": "SUP-RHEIN-STEEL",
                "sku": "RAW-STEEL-BAR",
                "quantity": 10,
                "unit_price_cents": 2500,
                "received_qty": 8,
                "billed_qty": 10,
                "billed_unit_price_cents": 2500,
            },
            timeout=15.0,
        )
        assert var_resp.status_code == 409
        var_details = var_resp.json()["error"]["details"]
        var_po_id = var_details["po_id"]
        # Inventory received ONLY actual 8 units
        assert httpx.get(f"{inv_url}/skus/RAW-STEEL-BAR", timeout=5.0).json()["available_qty"] == (
            raw_start + 18
        )

        # Resolve variance via explicit approval override
        resolved = httpx.post(
            f"{proc_url}/purchase-orders/{var_po_id}/resolve-variance",
            json={"approver_id": "bpo@northstar.example", "override_approved": True},
            timeout=15.0,
        )
        assert resolved.status_code == 200, resolved.text
        assert resolved.json()["status"] == "COMPLETED"

        # Verify all Finance AP journals balance in finance_service.db
        fin_eng = sim_db.get_sim_engine(f"sqlite:///{sim_db_dir}/finance_service.db")
        with Session(fin_eng) as fdb:
            headers = fdb.scalars(select(sim_db.SimJournalHeader)).all()
            assert len(headers) == 2
            assert all(h.total_debit_cents == h.total_credit_cents for h in headers)
        fin_eng.dispose()
    finally:
        for proc in reversed(procs):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
