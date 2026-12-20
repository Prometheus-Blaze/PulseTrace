"""Slice 6 tests: Record-to-Report invariants, reconciliation exceptions, close & recovery."""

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


def test_record_to_report_balances_unposted_block_and_period_close(tmp_path: Path) -> None:
    pt_db = f"sqlite:///{(tmp_path / 'pt_r2r.db').as_posix()}"
    sim_db_dir = (tmp_path / "r2r_dbs").as_posix()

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
        "finance": _free_port(),
        "analytics": _free_port(),
        "scheduler": _free_port(),
    }

    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(ROOT),
            "DATABASE_URL": pt_db,
            "SIMULATOR_DATABASE_URL": "",
            "SIMULATOR_DB_DIR": sim_db_dir,
            "PULSETRACE_API_URL": f"http://127.0.0.1:{ports['backend']}",
            "FINANCE_SERVICE_URL": f"http://127.0.0.1:{ports['finance']}",
            "ANALYTICS_SERVICE_URL": f"http://127.0.0.1:{ports['analytics']}",
            "JOB_SCHEDULER_URL": f"http://127.0.0.1:{ports['scheduler']}",
            "REPORT_TELEMETRY_TO_BACKEND": "true",
        }
    )

    specs = [
        ("backend", "backend.app.main:app", "/api/v1/health"),
        ("finance", "simulator.services.finance_service.main:app", "/health"),
        ("analytics", "simulator.services.analytics_service.main:app", "/health"),
        ("scheduler", "simulator.services.job_scheduler.main:app", "/health"),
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

        fin = env["FINANCE_SERVICE_URL"]
        sched = env["JOB_SCHEDULER_URL"]
        analytics = env["ANALYTICS_SERVICE_URL"]
        pt_url = env["PULSETRACE_API_URL"]

        # 1. Unbalanced journal must be rejected with 422
        unbal = httpx.post(
            f"{fin}/ledger/journals",
            json={
                "posting_reference": "REF-BAD-1",
                "period_key": "2026-11",
                "business_key": "ADJ-1",
                "lines": [
                    {"account_code": "1000-CASH", "debit_cents": 5000, "credit_cents": 0},
                    {"account_code": "4000-REVENUE", "debit_cents": 0, "credit_cents": 4500},
                ],
            },
            timeout=5.0,
        )
        assert unbal.status_code == 422
        assert unbal.json()["error"]["code"] == "UNBALANCED_JOURNAL"

        # 2. Post valid journal & reject duplicate posting_reference
        good_jrn = httpx.post(
            f"{fin}/ledger/journals",
            json={
                "posting_reference": "REF-GOOD-1",
                "period_key": "2026-11",
                "business_key": "REV-2026-11",
                "lines": [
                    {"account_code": "1100-AR", "debit_cents": 100000, "credit_cents": 0},
                    {"account_code": "4000-REVENUE", "debit_cents": 0, "credit_cents": 100000},
                ],
            },
            timeout=5.0,
        )
        assert good_jrn.status_code == 201
        dup_jrn = httpx.post(
            f"{fin}/ledger/journals",
            json={
                "posting_reference": "REF-GOOD-1",
                "period_key": "2026-11",
                "business_key": "REV-2026-11",
                "lines": [
                    {"account_code": "1100-AR", "debit_cents": 100000, "credit_cents": 0},
                    {"account_code": "4000-REVENUE", "debit_cents": 0, "credit_cents": 100000},
                ],
            },
            timeout=5.0,
        )
        assert dup_jrn.status_code == 409

        # 3. Create an UNPOSTED journal → scheduled close job must fail & detect unposted journal!
        unposted = httpx.post(
            f"{fin}/ledger/journals",
            json={
                "posting_reference": "REF-ACCRUAL-1",
                "period_key": "2026-11",
                "business_key": "ACCRUAL-1",
                "post_immediately": False,
                "lines": [
                    {"account_code": "5000-COGS", "debit_cents": 25000, "credit_cents": 0},
                    {"account_code": "2100-ACCRUED-EXP", "debit_cents": 0, "credit_cents": 25000},
                ],
            },
            timeout=5.0,
        ).json()

        blocked_close = httpx.post(
            f"{sched}/jobs/r2r_period_close/run",
            json={"period_key": "2026-11"},
            timeout=10.0,
        )
        assert blocked_close.status_code == 409
        assert blocked_close.json()["error"]["details"]["unposted_count"] == 1

        # 4. Recovery: post the accrual journal → re-run close job → period closes & snapshot saved!
        post_resp = httpx.post(f"{fin}/ledger/journals/{unposted['journal_id']}/post", timeout=5.0)
        assert post_resp.status_code == 200 and post_resp.json()["status"] == "POSTED"

        closed = httpx.post(
            f"{sched}/jobs/r2r_period_close/run",
            json={"period_key": "2026-11"},
            timeout=10.0,
        )
        assert closed.status_code == 200, closed.text
        summary = closed.json()["summary"]
        assert summary["close"]["status"] == "CLOSED"
        assert summary["report"]["report"]["balanced"] is True
        assert summary["report"]["report"]["total_debit_cents"] == 125000

        # 5. Closed period rejects late postings
        late_post = httpx.post(
            f"{fin}/ledger/journals",
            json={
                "posting_reference": "REF-LATE-1",
                "period_key": "2026-11",
                "business_key": "LATE-1",
                "lines": [
                    {"account_code": "5000-COGS", "debit_cents": 100, "credit_cents": 0},
                    {"account_code": "2100-ACCRUED-EXP", "debit_cents": 0, "credit_cents": 100},
                ],
            },
            timeout=5.0,
        )
        assert late_post.status_code == 409
        assert late_post.json()["error"]["code"] == "ACCOUNTING_PERIOD_CLOSED"

        # Verify PulseTrace recorded job runs & searchable R2R process by period_key
        pt_hdrs = _bootstrap_headers(pt_url)
        jobs = httpx.get(
            f"{pt_url}/api/v1/jobs/runs?job_code=r2r_period_close",
            headers=pt_hdrs,
            timeout=5.0,
        ).json()
        assert {j["status"] for j in jobs} == {"FAILED", "SUCCEEDED"}
        r2r_txs = httpx.get(
            f"{pt_url}/api/v1/transactions/search?q=2026-11",
            headers=pt_hdrs,
            timeout=5.0,
        ).json()
        assert {t["status"] for t in r2r_txs} == {"FAILED", "COMPLETED"}
        snaps = httpx.get(f"{analytics}/snapshots", timeout=5.0).json()
        assert len(snaps) == 1
    finally:
        for proc in reversed(procs):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
