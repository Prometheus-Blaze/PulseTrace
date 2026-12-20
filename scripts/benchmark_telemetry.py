"""Reproducible latency benchmark for the 7-process Order-to-Cash slice."""

import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine
from simulator.common.db import get_sim_engine, init_sim_db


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


def run_benchmark(order_count: int = 10) -> dict[str, object]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        pt_db = f"sqlite:///{(tmp_path / 'bench_pt.db').as_posix()}"
        sim_db = f"sqlite:///{(tmp_path / 'bench_sim.db').as_posix()}"

        cfg = Config(str(ROOT / "backend" / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
        cfg.set_main_option("sqlalchemy.url", pt_db)
        command.upgrade(cfg, "head")
        eng = create_db_engine(pt_db)
        with Session(eng) as db:
            seed_northstar(db)
        eng.dispose()
        init_sim_db(sim_db, seed_skus=True)
        get_sim_engine(sim_db).dispose()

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
        latencies_ms: list[float] = []
        trace_ids: list[str] = []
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
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                procs.append(proc)
                _wait_ready(f"http://127.0.0.1:{ports[key]}{health_path}")

            gw_url = env["API_GATEWAY_URL"]
            pt_url = env["PULSETRACE_API_URL"]

            with httpx.Client(timeout=30.0) as client:
                # Warmup 1 request
                warm = client.post(
                    f"{gw_url}/orders",
                    json={
                        "customer_ref": "CUST-WARMUP",
                        "currency": "USD",
                        "items": [{"sku": "NS-CPL-512", "quantity": 1}],
                    },
                )
                warm.raise_for_status()

                for i in range(order_count):
                    t0 = time.perf_counter()
                    resp = client.post(
                        f"{gw_url}/orders",
                        json={
                            "customer_ref": f"CUST-BENCH-{i:02d}",
                            "currency": "USD",
                            "items": [{"sku": "NS-HYD-100", "quantity": 1}],
                        },
                    )
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    resp.raise_for_status()
                    latencies_ms.append(elapsed_ms)
                    trace_ids.append(resp.json()["trace_id"])

                # Wait briefly so batched spans finish exporting before counting spans
                time.sleep(0.8)
                span_counts = []
                for tid in trace_ids:
                    sresp = client.get(f"{pt_url}/api/v1/telemetry/traces/{tid}")
                    sresp.raise_for_status()
                    span_counts.append(len(sresp.json()))

            sorted_lat = sorted(latencies_ms)
            p95_idx = min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat)))
            return {
                "orders": order_count,
                "mean_ms": round(statistics.mean(latencies_ms), 2),
                "median_ms": round(statistics.median(latencies_ms), 2),
                "min_ms": round(min(latencies_ms), 2),
                "max_ms": round(max(latencies_ms), 2),
                "p95_ms": round(sorted_lat[p95_idx], 2),
                "min_spans_per_trace": min(span_counts),
                "total_spans_recorded": sum(span_counts),
            }
        finally:
            for proc in reversed(procs):
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        proc.kill()


if __name__ == "__main__":
    import json

    print(json.dumps(run_benchmark(10), indent=2))
