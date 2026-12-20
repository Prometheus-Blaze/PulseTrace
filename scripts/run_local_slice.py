"""Spawn PulseTrace backend + 6 independent Northstar FastAPI OS processes locally."""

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

SERVICES: list[tuple[str, str, int]] = [
    ("pulsetrace-backend", "backend.app.main:app", 8000),
    ("inventory-service", "simulator.services.inventory_service.main:app", 8103),
    ("order-service", "simulator.services.order_service.main:app", 8102),
    ("payment-service", "simulator.services.payment_service.main:app", 8104),
    ("warehouse-service", "simulator.services.warehouse_service.main:app", 8105),
    ("finance-service", "simulator.services.finance_service.main:app", 8106),
    ("api-gateway", "simulator.services.api_gateway.main:app", 8101),
]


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


def main() -> None:
    parser = argparse.ArgumentParser(description="Run PulseTrace + Order-to-Cash slice locally.")
    parser.add_argument("--generate-orders", type=int, default=0)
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

    try:
        for name, app_path, port in SERVICES:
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
            print(f"Ready: {name:<20} http://127.0.0.1:{port} (pid={proc.pid})")

        if args.generate_orders > 0:
            results = generate_orders(
                gateway_url="http://127.0.0.1:8101",
                count=args.generate_orders,
                seed=args.seed,
            )
            ok = sum(1 for r in results if r["status_code"] == 201)
            print(
                f"Generated {len(results)} orders ({ok} completed, "
                f"{len(results) - ok} declined/compensated)."
            )

        if args.exit_after_generate:
            return

        print("All 7 processes running. Press Ctrl+C to stop cleanly.")
        while True:
            time.sleep(1.0)
    finally:
        shutdown()


if __name__ == "__main__":
    main()
