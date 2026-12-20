"""Slice 7 tests: Plan-to-Produce happy path, material shortage, partial yield & retry recovery."""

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


def test_plan_to_produce_execution_shortage_partial_and_retry(tmp_path: Path) -> None:
    pt_db = f"sqlite:///{(tmp_path / 'pt_m2p.db').as_posix()}"
    sim_db_dir = (tmp_path / "m2p_dbs").as_posix()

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
        "finance": _free_port(),
        "notification": _free_port(),
        "integration": _free_port(),
        "manufacturing": _free_port(),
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
            "FINANCE_SERVICE_URL": f"http://127.0.0.1:{ports['finance']}",
            "NOTIFICATION_SERVICE_URL": f"http://127.0.0.1:{ports['notification']}",
            "INTEGRATION_GATEWAY_URL": f"http://127.0.0.1:{ports['integration']}",
            "MANUFACTURING_SERVICE_URL": f"http://127.0.0.1:{ports['manufacturing']}",
            "REPORT_TELEMETRY_TO_BACKEND": "true",
        }
    )

    sim_db.init_sim_db(f"sqlite:///{sim_db_dir}/inventory_service.db", seed_skus=True)
    get_service_engine("inventory-service").dispose()

    specs = [
        ("backend", "backend.app.main:app", "/api/v1/health"),
        ("inventory", "simulator.services.inventory_service.main:app", "/health"),
        ("finance", "simulator.services.finance_service.main:app", "/health"),
        ("notification", "simulator.services.notification_service.main:app", "/health"),
        ("integration", "simulator.services.integration_gateway.main:app", "/health"),
        ("manufacturing", "simulator.services.manufacturing_service.main:app", "/health"),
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

        mfg = env["MANUFACTURING_SERVICE_URL"]
        inv = env["INVENTORY_SERVICE_URL"]
        notif = env["NOTIFICATION_SERVICE_URL"]
        pt_url = env["PULSETRACE_API_URL"]

        fg_start = httpx.get(f"{inv}/skus/NS-HYD-100", timeout=5.0).json()["available_qty"]
        raw_steel_start = httpx.get(f"{inv}/skus/RAW-STEEL-BAR", timeout=5.0).json()[
            "available_qty"
        ]

        # 1. Happy path: produce 5x NS-HYD-100 (consumes 10 RAW-STEEL-BAR + 10 RAW-SEAL-VITON)
        ok = httpx.post(
            f"{mfg}/plan-to-produce/execute",
            json={"finished_sku": "NS-HYD-100", "planned_qty": 5},
            timeout=15.0,
        )
        assert ok.status_code == 201, ok.text
        m2p = ok.json()
        assert m2p["status"] == "COMPLETED"
        # Material cost = (2*2500 + 2*900)*5 = 34000; labor/overhead = 2200*5 = 11000; total = 45000
        assert m2p["total_cost_cents"] == 45000
        assert httpx.get(f"{inv}/skus/NS-HYD-100").json()["available_qty"] == fg_start + 5
        assert (
            httpx.get(f"{inv}/skus/RAW-STEEL-BAR").json()["available_qty"] == raw_steel_start - 10
        )

        # Searchable in PulseTrace by production_order_id & async notification arrived
        pt_hdrs = _bootstrap_headers(pt_url)
        found = httpx.get(
            f"{pt_url}/api/v1/transactions/search?q={m2p['production_order_id']}",
            headers=pt_hdrs,
            timeout=5.0,
        ).json()
        assert len(found) == 1 and found[0]["status"] == "COMPLETED"
        ntfs = httpx.get(
            f"{notif}/notifications?business_key={m2p['production_order_id']}", timeout=5.0
        ).json()
        assert len(ntfs) == 1 and ntfs[0]["trace_id"] == m2p["trace_id"]

        # 2. Partial yield (planned 4, produced 3 good + 1 scrap): +3 FG, -8 raw steel
        part = httpx.post(
            f"{mfg}/plan-to-produce/execute",
            json={"finished_sku": "NS-HYD-100", "planned_qty": 4, "partial_yield_qty": 3},
            timeout=15.0,
        )
        assert part.status_code == 201, part.text
        assert part.json()["status"] == "PARTIAL"
        assert part.json()["scrap_qty"] == 1
        assert httpx.get(f"{inv}/skus/NS-HYD-100").json()["available_qty"] == fg_start + 8
        assert (
            httpx.get(f"{inv}/skus/RAW-STEEL-BAR").json()["available_qty"] == raw_steel_start - 18
        )

        # 3. Failed batch + recovery retry (raw materials reserved once, finished goods added once)
        fail_resp = httpx.post(
            f"{mfg}/plan-to-produce/execute",
            json={"finished_sku": "NS-HYD-100", "planned_qty": 2, "simulate_batch_failure": True},
            timeout=15.0,
        )
        assert fail_resp.status_code == 503
        fail_po = fail_resp.json()["error"]["details"]["production_order_id"]
        assert httpx.get(f"{inv}/skus/NS-HYD-100").json()["available_qty"] == fg_start + 8
        assert (
            httpx.get(f"{inv}/skus/RAW-STEEL-BAR").json()["available_qty"] == raw_steel_start - 22
        )

        retry_resp = httpx.post(f"{mfg}/production-orders/{fail_po}/retry", timeout=15.0)
        assert retry_resp.status_code == 200, retry_resp.text
        assert retry_resp.json()["status"] == "COMPLETED"
        assert httpx.get(f"{inv}/skus/NS-HYD-100").json()["available_qty"] == fg_start + 10
        assert (
            httpx.get(f"{inv}/skus/RAW-STEEL-BAR").json()["available_qty"] == raw_steel_start - 22
        )

        # 4. Material shortage rejection (demand 1500x -> needs 3000 RAW-STEEL-BAR)
        shortage = httpx.post(
            f"{mfg}/plan-to-produce/execute",
            json={"finished_sku": "NS-HYD-100", "planned_qty": 1500},
            timeout=15.0,
        )
        assert shortage.status_code == 409
        assert shortage.json()["error"]["code"] == "MATERIAL_SHORTAGE"

        # Verify all M2P costing journals in finance_service.db balance
        fin_eng = sim_db.get_sim_engine(f"sqlite:///{sim_db_dir}/finance_service.db")
        with Session(fin_eng) as fdb:
            headers = fdb.scalars(select(sim_db.SimJournalHeader)).all()
            assert len(headers) == 3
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
