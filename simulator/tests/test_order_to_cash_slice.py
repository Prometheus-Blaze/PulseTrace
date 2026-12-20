"""Real multi-process integration test: 7 independent OS FastAPI services over HTTP."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine
from simulator.common.db import init_sim_db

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


def test_real_multiprocess_order_to_cash_with_otel_trace_continuity(tmp_path: Path) -> None:
    pt_db = f"sqlite:///{(tmp_path / 'pt.db').as_posix()}"
    sim_db = f"sqlite:///{(tmp_path / 'sim.db').as_posix()}"

    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", pt_db)
    command.upgrade(cfg, "head")
    eng = create_db_engine(pt_db)
    with Session(eng) as db:
        seed_northstar(db)
    eng.dispose()
    init_sim_db(sim_db, seed_skus=True)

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
            "SIMULATOR_DATABASE_URL": sim_db,
            "PULSETRACE_API_URL": f"http://127.0.0.1:{ports['backend']}",
            "INVENTORY_SERVICE_URL": f"http://127.0.0.1:{ports['inventory']}",
            "ORDER_SERVICE_URL": f"http://127.0.0.1:{ports['order']}",
            "PAYMENT_SERVICE_URL": f"http://127.0.0.1:{ports['payment']}",
            "WAREHOUSE_SERVICE_URL": f"http://127.0.0.1:{ports['warehouse']}",
            "FINANCE_SERVICE_URL": f"http://127.0.0.1:{ports['finance']}",
            "API_GATEWAY_URL": f"http://127.0.0.1:{ports['gateway']}",
            "REPORT_TELEMETRY_TO_BACKEND": "true",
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

        inv_url = env["INVENTORY_SERVICE_URL"]
        gw_url = env["API_GATEWAY_URL"]
        pt_url = env["PULSETRACE_API_URL"]

        qty_before = httpx.get(f"{inv_url}/skus/NS-HYD-100", timeout=5.0).json()["available_qty"]

        # 1. Happy-path Order-to-Cash across all 6 independent HTTP processes
        ok_resp = httpx.post(
            f"{gw_url}/orders",
            json={
                "customer_ref": "CUST-APEX-MFG",
                "currency": "USD",
                "items": [{"sku": "NS-HYD-100", "quantity": 3}],
            },
            timeout=15.0,
        )
        assert ok_resp.status_code == 201, ok_resp.text
        order = ok_resp.json()
        assert order["status"] == "COMPLETED"
        assert order["amount_cents"] == 24500 * 3
        assert order["trace_id"]

        qty_after_ok = httpx.get(f"{inv_url}/skus/NS-HYD-100", timeout=5.0).json()["available_qty"]
        assert qty_after_ok == qty_before - 3

        # 2. Verify PulseTrace recorded all 9 Order-to-Cash stages & cross-ID search works
        pt_hdrs = _bootstrap_headers(pt_url)
        detail = httpx.get(
            f"{pt_url}/api/v1/transactions/{order['transaction_key']}",
            headers=pt_hdrs,
            timeout=5.0,
        ).json()
        assert detail["status"] == "COMPLETED"
        assert len(detail["events"]) == 9
        inv_search = httpx.get(
            f"{pt_url}/api/v1/transactions/search?q={order['invoice_id']}",
            headers=pt_hdrs,
            timeout=5.0,
        ).json()
        assert len(inv_search) == 1
        assert inv_search[0]["order_id"] == order["order_id"]

        # 3. Verify W3C traceparent propagated the SAME trace_id across all 6 microservices
        # BatchSpanProcessor flushes asynchronously (default 150ms), so poll up to 3s.
        deadline = time.monotonic() + 3.0
        spans = []
        services_seen: set[str] = set()
        expected_services = {
            "api-gateway",
            "order-service",
            "inventory-service",
            "payment-service",
            "warehouse-service",
            "finance-service",
        }
        while time.monotonic() < deadline:
            spans = httpx.get(
                f"{pt_url}/api/v1/telemetry/traces/{order['trace_id']}",
                headers=pt_hdrs,
                timeout=5.0,
            ).json()
            services_seen = {s["service_name"] for s in spans}
            if expected_services.issubset(services_seen):
                break
            time.sleep(0.15)
        assert expected_services.issubset(services_seen), (
            f"Missing services in trace: {services_seen}"
        )
        assert all(s["trace_id"] == order["trace_id"] for s in spans)
        assert len({s["span_id"] for s in spans}) >= 6

        # 4. Declined payment must compensate inventory reservation cleanly
        decline_resp = httpx.post(
            f"{gw_url}/orders",
            json={
                "customer_ref": "CUST-BAD-DECLINE",
                "currency": "USD",
                "items": [{"sku": "NS-HYD-100", "quantity": 4}],
            },
            timeout=15.0,
        )
        assert decline_resp.status_code == 402
        qty_after_decline = httpx.get(f"{inv_url}/skus/NS-HYD-100", timeout=5.0).json()[
            "available_qty"
        ]
        assert qty_after_decline == qty_after_ok
    finally:
        for proc in reversed(procs):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
