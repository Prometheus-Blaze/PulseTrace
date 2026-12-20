"""Selective local multi-process launcher supporting service groups for 8 GB hosts."""

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.init_local import init_all
from simulator.traffic.order_generator import generate_orders

SERVICE_SPECS: dict[str, tuple[str, int]] = {
    "pulsetrace-backend": ("backend.app.main:app", 8000),
    "inventory-service": ("simulator.services.inventory_service.main:app", 8103),
    "order-service": ("simulator.services.order_service.main:app", 8102),
    "payment-service": ("simulator.services.payment_service.main:app", 8104),
    "warehouse-service": ("simulator.services.warehouse_service.main:app", 8105),
    "finance-service": ("simulator.services.finance_service.main:app", 8106),
    "notification-service": ("simulator.services.notification_service.main:app", 8110),
    "integration-gateway": ("simulator.services.integration_gateway.main:app", 8109),
    "api-gateway": ("simulator.services.api_gateway.main:app", 8101),
    "customer-portal": ("simulator.services.customer_portal.main:app", 8107),
    "procurement-service": ("simulator.services.procurement_service.main:app", 8108),
    "analytics-service": ("simulator.services.analytics_service.main:app", 8112),
    "job-scheduler": ("simulator.services.job_scheduler.main:app", 8111),
    "manufacturing-service": ("simulator.services.manufacturing_service.main:app", 8113),
}

SERVICE_GROUPS: dict[str, list[str]] = {
    "core": [
        "pulsetrace-backend",
        "inventory-service",
        "order-service",
        "payment-service",
        "warehouse-service",
        "finance-service",
        "api-gateway",
    ],
    "o2c": [
        "pulsetrace-backend",
        "inventory-service",
        "order-service",
        "payment-service",
        "warehouse-service",
        "finance-service",
        "notification-service",
        "integration-gateway",
        "api-gateway",
        "customer-portal",
    ],
    "p2p": [
        "pulsetrace-backend",
        "inventory-service",
        "warehouse-service",
        "payment-service",
        "finance-service",
        "notification-service",
        "integration-gateway",
        "procurement-service",
    ],
    "r2r": [
        "pulsetrace-backend",
        "finance-service",
        "analytics-service",
        "job-scheduler",
    ],
    "m2p": [
        "pulsetrace-backend",
        "inventory-service",
        "finance-service",
        "notification-service",
        "integration-gateway",
        "manufacturing-service",
    ],
    "all": list(SERVICE_SPECS.keys()),
}


def _wait_ready(name: str, port: int, timeout_s: float = 20.0) -> None:
    health_path = "/api/v1/health" if name == "pulsetrace-backend" else "/health"
    url = f"http://127.0.0.1:{port}{health_path}"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(url, timeout=1.5)
            if resp.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Service '{name}' on port {port} did not become ready within {timeout_s}s.")


def _run_group_demo(group: str) -> None:
    with httpx.Client(timeout=15.0) as client:
        if group in {"p2p", "all"}:
            r = client.post(
                "http://127.0.0.1:8108/procure-to-pay/execute",
                json={
                    "requester_id": "ops@northstar.example",
                    "approver_id": "bpo@northstar.example",
                    "supplier_id": "SUP-RHEIN-STEEL",
                    "sku": "RAW-STEEL-BAR",
                    "quantity": 6,
                    "unit_price_cents": 2500,
                },
            )
            r.raise_for_status()
            print(f"Generated P2P PO: {r.json()['po_id']}")
        if group in {"m2p", "all"}:
            r = client.post(
                "http://127.0.0.1:8113/plan-to-produce/execute",
                json={"finished_sku": "NS-HYD-100", "planned_qty": 2},
            )
            r.raise_for_status()
            print(f"Generated M2P Order: {r.json()['production_order_id']}")
        if group in {"r2r", "all"}:
            r = client.post(
                "http://127.0.0.1:8111/jobs/r2r_period_close/run",
                json={"period_key": "2026-12"},
            )
            print(f"Executed R2R close job (HTTP {r.status_code}).")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run PulseTrace + selective Northstar service groups locally."
    )
    parser.add_argument("--group", choices=sorted(SERVICE_GROUPS.keys()), default="core")
    parser.add_argument("--generate-orders", type=int, default=0)
    parser.add_argument("--generate-demo", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--exit-after-generate", action="store_true")
    args = parser.parse_args()

    init_all()

    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT)
    procs: list[tuple[str, subprocess.Popen[bytes]]] = []

    def shutdown(*_args: object) -> None:
        for name, proc in reversed(procs):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                print(f"Stopped {name} (pid={proc.pid})")

    signal.signal(signal.SIGINT, lambda *_: (shutdown(), sys.exit(0)))
    signal.signal(signal.SIGTERM, lambda *_: (shutdown(), sys.exit(0)))

    services_to_start = SERVICE_GROUPS[args.group]
    try:
        for name in services_to_start:
            app_path, port = SERVICE_SPECS[name]
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    app_path,
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--log-level",
                    "warning",
                ],
                cwd=str(ROOT),
                env=env,
            )
            procs.append((name, proc))
            _wait_ready(name, port)
            print(f"Ready: {name:<22} http://127.0.0.1:{port} (pid={proc.pid})")

        if args.generate_orders > 0 and args.group in {"core", "o2c", "all"}:
            results = generate_orders(
                gateway_url="http://127.0.0.1:8101",
                count=args.generate_orders,
                seed=args.seed,
            )
            ok = sum(1 for r in results if r["status_code"] == 201)
            print(
                f"Generated {len(results)} O2C orders "
                f"({ok} completed, {len(results) - ok} rejected/compensated)."
            )

        if args.generate_demo:
            _run_group_demo(args.group)

        if args.exit_after_generate:
            return

        print(f"Service group '{args.group}' ({len(procs)} processes) running. Ctrl+C to stop.")
        while True:
            time.sleep(1.0)
    finally:
        shutdown()


if __name__ == "__main__":
    main()
