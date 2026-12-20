"""Slice 4 tests: Customer Portal, Transactional Outbox, Integration Gateway, DLQ & Replay."""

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


def test_portal_to_o2c_outbox_async_notification_and_dlq_recovery(tmp_path: Path) -> None:
    pt_db = f"sqlite:///{(tmp_path / 'pt_async.db').as_posix()}"
    sim_db_dir = (tmp_path / "sim_dbs").as_posix()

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
        "order": _free_port(),
        "payment": _free_port(),
        "warehouse": _free_port(),
        "finance": _free_port(),
        "gateway": _free_port(),
        "portal": _free_port(),
        "integration": _free_port(),
        "notification": _free_port(),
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
            "ORDER_SERVICE_URL": f"http://127.0.0.1:{ports['order']}",
            "PAYMENT_SERVICE_URL": f"http://127.0.0.1:{ports['payment']}",
            "WAREHOUSE_SERVICE_URL": f"http://127.0.0.1:{ports['warehouse']}",
            "FINANCE_SERVICE_URL": f"http://127.0.0.1:{ports['finance']}",
            "API_GATEWAY_URL": f"http://127.0.0.1:{ports['gateway']}",
            "CUSTOMER_PORTAL_URL": f"http://127.0.0.1:{ports['portal']}",
            "INTEGRATION_GATEWAY_URL": f"http://127.0.0.1:{ports['integration']}",
            "NOTIFICATION_SERVICE_URL": f"http://127.0.0.1:{ports['notification']}",
            "REPORT_TELEMETRY_TO_BACKEND": "true",
        }
    )

    # Pre-init isolated inventory DB SKUs cleanly before starting processes
    init_sim_db(f"sqlite:///{sim_db_dir}/inventory_service.db", seed_skus=True)
    get_service_engine("inventory-service").dispose()

    specs = [
        ("backend", "backend.app.main:app", "/api/v1/health"),
        ("inventory", "simulator.services.inventory_service.main:app", "/health"),
        ("order", "simulator.services.order_service.main:app", "/health"),
        ("payment", "simulator.services.payment_service.main:app", "/health"),
        ("warehouse", "simulator.services.warehouse_service.main:app", "/health"),
        ("finance", "simulator.services.finance_service.main:app", "/health"),
        ("notification", "simulator.services.notification_service.main:app", "/health"),
        ("integration", "simulator.services.integration_gateway.main:app", "/health"),
        ("gateway", "simulator.services.api_gateway.main:app", "/health"),
        ("portal", "simulator.services.customer_portal.main:app", "/health"),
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

        portal_url = env["CUSTOMER_PORTAL_URL"]
        intg_url = env["INTEGRATION_GATEWAY_URL"]
        notif_url = env["NOTIFICATION_SERVICE_URL"]
        pt_url = env["PULSETRACE_API_URL"]

        # Verify each service actually created its own isolated SQLite file!
        assert (Path(sim_db_dir) / "order_service.db").exists()
        assert (Path(sim_db_dir) / "inventory_service.db").exists()
        assert (Path(sim_db_dir) / "integration_gateway.db").exists()
        assert (Path(sim_db_dir) / "notification_service.db").exists()

        # 1. Submit order via Portal -> API Gateway -> Outbox -> Integration -> Notification
        resp = httpx.post(
            f"{portal_url}/portal/orders",
            json={
                "customer_ref": "CUST-PORTAL-01",
                "currency": "USD",
                "items": [{"sku": "NS-SNS-305", "quantity": 2}],
            },
            timeout=15.0,
        )
        assert resp.status_code == 201, resp.text
        order = resp.json()
        assert order["status"] == "COMPLETED"
        order_id = order["order_id"]
        trace_id = order["trace_id"]

        # Track via Customer Portal: notification must exist with SAME trace_id!
        tracked = httpx.get(f"{portal_url}/portal/orders/{order_id}", timeout=5.0).json()
        assert tracked["order"]["status"] == "COMPLETED"
        assert len(tracked["notifications"]) == 1
        notif = tracked["notifications"][0]
        assert notif["event_type"] == "order.completed"
        assert notif["trace_id"] == trace_id

        # 2. Duplicate publish suppression & idempotent consumer check
        msg_id = order["integration_message_id"]
        dup_pub = httpx.post(
            f"{intg_url}/messages/publish",
            json={
                "message_id": msg_id,
                "correlation_id": msg_id,
                "source_service": "api-gateway",
                "target_service": "notification-service",
                "event_type": "order.completed",
                "business_key": order_id,
                "payload": {},
            },
            timeout=5.0,
        )
        assert dup_pub.status_code == 201
        assert dup_pub.json()["duplicate_suppressed"] is True

        dup_consume = httpx.post(
            f"{notif_url}/events/consume",
            json={
                "message_id": msg_id,
                "correlation_id": msg_id,
                "source_service": "api-gateway",
                "event_type": "order.completed",
                "business_key": order_id,
                "payload": {},
            },
            timeout=5.0,
        )
        assert dup_consume.status_code == 200
        assert dup_consume.json()["duplicate_ignored"] is True
        assert len(httpx.get(f"{notif_url}/notifications?business_key={order_id}").json()) == 1

        # 3. Stop notification-service → publish new message → retries 3x → DLQ → restart → replay!
        procs["notification"].terminate()
        procs["notification"].wait(timeout=5)

        dlq_pub = httpx.post(
            f"{intg_url}/messages/publish",
            json={
                "message_id": "MSG-DLQ-TEST-1",
                "correlation_id": "CORR-DLQ-1",
                "source_service": "procurement-service",
                "target_service": "notification-service",
                "event_type": "procurement.po_approved",
                "business_key": "PO-DLQ-001",
                "max_attempts": 3,
                "payload": {"recipient": "wms-oncall@northstar.example", "summary": "PO approved"},
            },
            timeout=10.0,
        )
        assert dlq_pub.status_code == 201
        assert dlq_pub.json()["status"] == "DEAD_LETTERED"
        assert dlq_pub.json()["attempt_count"] == 3

        dlq_list = httpx.get(f"{intg_url}/dlq", timeout=5.0).json()
        assert any(m["message_id"] == "MSG-DLQ-TEST-1" for m in dlq_list)

        # Restart notification-service & replay DLQ message
        procs["notification"] = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "simulator.services.notification_service.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(ports["notification"]),
                "--log-level",
                "error",
            ],
            cwd=str(ROOT),
            env=env,
        )
        _wait_ready(f"{notif_url}/health")

        replayed = httpx.post(f"{intg_url}/dlq/MSG-DLQ-TEST-1/replay", timeout=5.0)
        assert replayed.status_code == 200
        assert replayed.json()["status"] == "RECOVERED_DELIVERED"
        assert len(httpx.get(f"{notif_url}/notifications?business_key=PO-DLQ-001").json()) == 1

        # Verify PulseTrace control plane mirrored integration message records
        pt_hdrs = _bootstrap_headers(pt_url)
        pt_msgs = httpx.get(
            f"{pt_url}/api/v1/integrations/messages?business_key=PO-DLQ-001",
            headers=pt_hdrs,
            timeout=5.0,
        ).json()
        assert len(pt_msgs) == 1 and pt_msgs[0]["status"] == "RECOVERED_DELIVERED"
    finally:
        for proc in reversed(list(procs.values())):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
