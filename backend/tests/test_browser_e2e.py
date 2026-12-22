"""End-to-end Playwright browser test verifying all 12 Phase 3 PulseTrace Enterprise journeys."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.sync_api import sync_playwright

from scripts.independent_otel_app import run_independent_workload

FRONTEND_URL = os.getenv("PULSETRACE_E2E_FRONTEND_URL", "http://127.0.0.1:5173")
BACKEND_URL = os.getenv("PULSETRACE_E2E_BACKEND_URL", "http://127.0.0.1:8000")
PAYMENT_URL = os.getenv("PAYMENT_SERVICE_URL", "http://127.0.0.1:8104")
E2E_ADMIN_EMAIL = os.getenv("PULSETRACE_E2E_ADMIN_EMAIL", "admin@northstar.example")
E2E_ADMIN_PASS = os.getenv("PULSETRACE_E2E_ADMIN_PASS", "")
DEFAULT_SHOT_DIR = (
    r"C:\Users\adity\.gemini\antigravity\brain\277a3523-bfdd-4dcb-9666-abbf44b2f4d6"
    r"\scratch\screenshots"
)
SCREENSHOT_DIR = Path(os.getenv("PULSETRACE_E2E_SCREENSHOT_DIR", DEFAULT_SHOT_DIR))


def _wait_for_payment_spans(
    api_headers: dict[str, str],
    *,
    since_utc: datetime,
    min_traces: int,
    predicate: Any,
    timeout_s: float = 40.0,
) -> list[dict[str, Any]]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        spans = httpx.get(
            f"{BACKEND_URL}/api/v1/telemetry/spans?service_name=payment-service&limit=100",
            headers=api_headers,
            timeout=3.0,
        ).json()
        matched = [
            s
            for s in spans
            if datetime.fromisoformat(s["started_at"].replace("Z", "+00:00")).replace(tzinfo=None)
            >= since_utc
            and predicate(s)
        ]
        if len({s["trace_id"] for s in matched}) >= min_traces:
            return matched
        time.sleep(1.0)
    raise AssertionError(
        f"Timed out after {timeout_s}s waiting for {min_traces} matching payment-service traces"
    )


def _live_stack_ready() -> bool:
    try:
        fe = httpx.get(FRONTEND_URL, timeout=2.0)
        hl = httpx.get(f"{BACKEND_URL}/api/v1/health", timeout=2.0)
        st = httpx.get(f"{BACKEND_URL}/api/v1/auth/status", timeout=2.0)
        pay = httpx.get(f"{PAYMENT_URL}/health", timeout=2.0)
        return (
            fe.status_code == 200
            and hl.status_code == 200
            and st.status_code == 200
            and pay.status_code == 200
        )
    except httpx.HTTPError:
        return False


@pytest.mark.e2e
def test_live_browser_full_experiment_and_phase3_workflows() -> None:
    if not E2E_ADMIN_PASS:
        pytest.skip("Set PULSETRACE_E2E_ADMIN_PASS to execute live browser E2E.")
    if not _live_stack_ready():
        pytest.skip(
            "Live stack (Vite :5173, Backend :8000, O2C :8101-8110) "
            "is not running; skipping browser E2E."
        )

    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport={"width": 1920, "height": 1080}, accept_downloads=True
        )
        page = context.new_page()
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        try:
            # 1. Authenticate cleanly (bootstrap if fresh DB, otherwise login)
            page.goto(FRONTEND_URL, wait_until="networkidle")
            page.get_by_text("Identity & RBAC Gateway").wait_for(timeout=10000)
            page.get_by_label("Synthetic Enterprise Email").fill(E2E_ADMIN_EMAIL)
            page.locator('input[type="password"]').fill(E2E_ADMIN_PASS)
            page.locator('button[type="submit"]').click()

            page.get_by_role("heading", name="Enterprise Command Centre").wait_for(timeout=10000)
            page.get_by_text("Enterprise Administrator").first.wait_for(timeout=5000)
            # Confirm HttpOnly cookie session (no token in localStorage or document.cookie)
            assert page.evaluate("() => window.localStorage.getItem('pt-auth-token')") is None
            doc_cookie = page.evaluate("() => document.cookie")
            assert "pt_session=" not in doc_cookie, "pt_session must remain HttpOnly"
            assert "pt_csrf=" in doc_cookie, "Expected pt_csrf double-submit cookie"
            cookies = {c["name"]: c for c in context.cookies()}
            assert cookies["pt_session"]["httpOnly"] is True
            api_headers = {"Authorization": f"Bearer {cookies['pt_session']['value']}"}

            cat = httpx.get(
                f"{BACKEND_URL}/api/v1/faults/catalog", headers=api_headers, timeout=3.0
            ).json()
            assert cat.get("sandbox_enabled") is True, "Local sandbox fault injection must be ON"

            # 2. Users & RBAC + Executive Read-Only restriction check in separate context
            page.get_by_role("link", name="Users & RBAC", exact=True).click()
            page.get_by_role(
                "heading", name="Enterprise Identity, Session Security & 11-Role RBAC"
            ).wait_for(timeout=10000)
            page.get_by_label("Synthetic Email").fill("exec-e2e@northstar.example")
            page.get_by_label("Display Name").fill("E2E Executive")
            page.get_by_label("Role", exact=True).select_option("Executive Read-Only User")
            page.get_by_label("Password (min 10 chars)").fill("Exec-Role-Check-947!")
            with page.expect_response(
                lambda r: "/api/v1/auth/users" in r.url and r.request.method == "POST"
            ):
                page.get_by_role("button", name="Provision Enterprise User").click()
            page.get_by_text("exec-e2e@northstar.example").first.wait_for(timeout=5000)

            # Rotate Admin Bearer Session via UI button
            with page.expect_response(
                lambda r: "/api/v1/auth/rotate-session" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Rotate Bearer Session").click()
            page.get_by_text("Bearer session token rotated").first.wait_for(timeout=5000)
            cookies = {c["name"]: c for c in context.cookies()}
            api_headers = {"Authorization": f"Bearer {cookies['pt_session']['value']}"}
            page.screenshot(path=str(SCREENSHOT_DIR / "13-users-rbac.png"), full_page=True)

            # Verify Executive Read-Only session rejects mutations in separate browser context
            ro_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ro_page = ro_ctx.new_page()
            ro_page.goto(FRONTEND_URL, wait_until="networkidle")
            ro_page.get_by_label("Synthetic Enterprise Email").fill("exec-e2e@northstar.example")
            ro_page.locator('input[type="password"]').fill("Exec-Role-Check-947!")
            ro_page.locator('button[type="submit"]').click()
            ro_page.get_by_text("Executive Read-Only User").first.wait_for(timeout=10000)
            # Users & RBAC link is hidden for Executive Read-Only
            assert ro_page.get_by_role("link", name="Users & RBAC", exact=True).count() == 0
            # Direct API mutation must still return 403 backend-side
            ro_cookies = {c["name"]: c for c in ro_ctx.cookies()}
            assert ro_page.evaluate("() => window.localStorage.getItem('pt-auth-token')") is None
            assert (
                httpx.post(
                    f"{BACKEND_URL}/api/v1/simulation/pause",
                    headers={"Authorization": f"Bearer {ro_cookies['pt_session']['value']}"},
                    timeout=3.0,
                ).status_code
                == 403
            )
            ro_ctx.close()

            # 3. Simulation Lab + 68-Scenario Catalogue + Baseline O2C traffic
            page.get_by_role("link", name="Simulation Lab", exact=True).click()
            page.get_by_role("heading", name="Simulation & Fault Laboratory").wait_for(
                timeout=10000
            )
            page.get_by_text("Incident Scenario Catalogue (68 Scenarios)").wait_for(timeout=10000)
            sc_search = page.get_by_label("Search scenarios by ID, name, or service...")
            sc_search.fill("SCN-CMP-001")
            page.get_by_text("SCN-CMP-001").first.wait_for(timeout=5000)
            sc_search.fill("")

            page.get_by_role("button", name="Reset All", exact=True).click()
            with page.expect_response(
                lambda r: "/api/v1/simulation/reset" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Confirm Reset All", exact=True).click()

            rate_input = page.get_by_label("Orders / Min (1–120)")
            rate_input.fill("60")
            with page.expect_response(
                lambda r: "/api/v1/simulation/start" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Start Simulation", exact=True).click()

            page.wait_for_function(
                """() => {
                    const txt = document.body.innerText;
                    const m = txt.match(/SUCCEEDED\\s+(\\d+)/i);
                    return m && parseInt(m[1], 10) >= 5;
                }""",
                timeout=30000,
            )
            page.screenshot(
                path=str(SCREENSHOT_DIR / "02-simulation-lab-baseline.png"), full_page=True
            )

            # 4. Live Topology
            page.get_by_role("link", name="Live Topology", exact=True).click()
            page.get_by_role("heading", name="Live Service Topology & CMDB").wait_for(timeout=10000)
            page.get_by_text("Node Inspector: payment-service").wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "04-live-topology.png"), full_page=True)

            # Inject Payment DB Delay experiment + auto-detect incident
            page.get_by_role("link", name="Simulation Lab", exact=True).click()
            fault_since = datetime.now(UTC).replace(tzinfo=None)
            page.get_by_role("button", name="1. Capture Baseline & Inject Payment DB Delay").click()
            page.get_by_text(
                "active fault(s): payment-service (db_operation_delay)"
            ).first.wait_for(timeout=10000)
            _wait_for_payment_spans(
                api_headers,
                since_utc=fault_since,
                min_traces=2,
                predicate=lambda s: float(s["duration_ms"]) > 450.0,
            )
            page.wait_for_timeout(1000)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "05-simulation-lab-fault-injected.png"),
                full_page=True,
            )

            with page.expect_response(
                lambda r: "/api/v1/incidents/detect" in r.url and r.status == 200
            ) as detect_resp_info:
                page.get_by_role("button", name="2. Run Anomaly Detection & Open Incident").click()
            detect_data = detect_resp_info.value.json()
            pay_alert = next(
                (
                    a
                    for a in detect_data.get("alerts", [])
                    if a.get("source_service") == "payment-service"
                ),
                None,
            )
            assert pay_alert is not None, f"Expected payment-service alert, got: {detect_data}"
            inc_key = pay_alert["incident_key"]
            inspect_link = page.locator("a", has_text=f"Inspect {inc_key}").first
            inspect_link.wait_for(timeout=10000)

            # 4b. Incident Investigation & Transition + Command Centre Check
            inspect_link.click()
            page.get_by_text(f"{inc_key} —").wait_for(timeout=10000)
            page.get_by_text("Explainable Root-Cause Analysis").wait_for(timeout=10000)
            page.get_by_text("Database Degradation in payment-service").first.wait_for(
                timeout=10000
            )
            page.get_by_role("button", name="→ Acknowledged").click()
            page.wait_for_timeout(400)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "06-incident-investigation.png"), full_page=True
            )

            page.get_by_role("link", name="Command Centre", exact=True).click()
            page.get_by_text(inc_key).first.wait_for(timeout=10000)
            page.get_by_text("CHG-0001").first.wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "01-command-centre.png"), full_page=True)

            # Recovery & Two-Window Scientific Evaluation
            page.get_by_role("link", name="Simulation Lab", exact=True).click()
            with page.expect_response(lambda r: "/recover" in r.url and r.status == 200):
                page.get_by_role("button", name="3. Deactivate Fault").click()
            recover_since = datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=1)
            _wait_for_payment_spans(
                api_headers,
                since_utc=recover_since,
                min_traces=3,
                predicate=lambda s: float(s["duration_ms"]) < 250.0 and s["status_code"] == "OK",
            )
            page.wait_for_timeout(500)
            with page.expect_response(lambda r: "/evaluate" in r.url and r.status == 200):
                page.get_by_role("button", name="4. Verify Recovery & Evaluate").click()
            page.get_by_text("YES (payment-service)").wait_for(timeout=10000)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "07-experiment-evaluation.png"), full_page=True
            )
            stop_btn = page.get_by_role("button", name="Stop")
            if stop_btn.is_enabled():
                stop_btn.click()
                page.wait_for_timeout(300)

            # Transition incident to Resolved
            page.get_by_role("link", name="Incidents & Alerts", exact=True).click()
            page.locator("button", has_text=inc_key).first.click()
            page.get_by_text(f"{inc_key} —").wait_for(timeout=10000)
            for nxt_btn in (
                "→ Triaged",
                "→ Assigned",
                "→ Investigating",
                "→ Mitigating",
                "→ Monitoring",
                "→ Resolved",
            ):
                with page.expect_response(
                    lambda r: "/transition" in r.url and r.status == 200
                ):
                    page.get_by_role("button", name=nxt_btn).click()

            # 12. Independent Official OTel SDK export -> Inspect traces/metrics/logs in UI
            ext_summary = run_independent_workload(
                base_url=BACKEND_URL,
                service_name="ext-catalog-api",
                count=3,
                degraded=True,
            )
            assert ext_summary["traces_emitted"] == 3

            page.get_by_role("link", name="Observability", exact=True).click()
            page.get_by_role("heading", name="Real-Time Observability Explorer").wait_for(
                timeout=10000
            )
            page.get_by_role("cell", name="ext-catalog-api").first.wait_for(timeout=10000)
            page.get_by_role("tab", name="OTLP Native Metrics").click()
            page.get_by_text("http.server.request.count").first.wait_for(timeout=10000)
            page.get_by_role("tab", name="OTLP Structured Logs").click()
            page.get_by_text("Catalog DB query timed out").first.wait_for(timeout=10000)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "03-observability-otlp-logs.png"), full_page=True
            )
            page.get_by_role("tab", name="Spans & Service Latency").click()

            # 5. Create & Correlate Problem Record
            page.get_by_role("link", name="Problem Records", exact=True).click()
            page.get_by_role("heading", name="Problem Management & Known Errors").wait_for(
                timeout=10000
            )
            page.locator('input[placeholder*="Recurring database"]').fill(
                "E2E Verified DB Pool Contention"
            )
            page.locator('input[placeholder*="KE-PAY"]').fill("KE-E2E-001")
            with page.expect_response(
                lambda r: "/api/v1/problems" in r.url and r.request.method == "POST"
            ):
                page.get_by_role("button", name="Create Problem Record").click()
            page.get_by_text("E2E Verified DB Pool Contention").first.wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "08-problems.png"), full_page=True)

            # 6. Submit & Approve Change Request
            page.get_by_role("link", name="Change Management", exact=True).click()
            page.get_by_role("heading", name="Change & Release Management").wait_for(timeout=10000)
            page.locator('input[placeholder*="Release v2.5.0"]').fill(
                "E2E Payment Pool Tuning v2.5.1"
            )
            with page.expect_response(
                lambda r: "/api/v1/changes" in r.url and r.request.method == "POST"
            ):
                page.get_by_role("button", name="Create Change Request").click()
            page.get_by_text("E2E Payment Pool Tuning v2.5.1").first.wait_for(timeout=10000)
            page.get_by_role("button", name="Approve").first.click()
            page.wait_for_timeout(400)
            page.screenshot(path=str(SCREENSHOT_DIR / "09-changes.png"), full_page=True)

            # 7. Execute & Approve Allowlisted Runbook
            page.get_by_role("link", name="Runbooks & SOPs", exact=True).click()
            page.get_by_role("heading", name="Knowledge Base & Safe Runbooks").wait_for(
                timeout=10000
            )
            with page.expect_response(
                lambda r: "/execute" in r.url and r.request.method == "POST"
            ):
                page.get_by_role("button", name="Execute Runbook").first.click()
            page.get_by_role("button", name="Approve & Run").first.wait_for(timeout=5000)
            with page.expect_response(
                lambda r: "/approve" in r.url and r.request.method == "POST"
            ):
                page.get_by_role("button", name="Approve & Run").first.click()
            page.wait_for_timeout(400)
            page.screenshot(path=str(SCREENSHOT_DIR / "10-runbooks.png"), full_page=True)

            # 8 & 9. PulseQL Query Execution, AI Investigation, & Human-Approved Action
            page.get_by_role("link", name="PulseQL AI", exact=True).click()
            page.get_by_role(
                "heading", name="PulseQL Investigation Studio & AI Assistant"
            ).wait_for(timeout=10000)
            with page.expect_response(
                lambda r: "/api/v1/ai/investigate" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Investigate", exact=True).click()
            page.get_by_text("EV-001").first.wait_for(timeout=10000)
            if page.get_by_role("button", name="Approve & Execute").count() > 0:
                page.get_by_role("button", name="Approve & Execute").first.click()
                page.wait_for_timeout(400)

            with page.expect_response(
                lambda r: "/api/v1/pulseql/execute" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Compile & Execute PulseQL").click()
            page.get_by_text("PQL-").first.wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "11-pulseql-ai.png"), full_page=True)

            # 10 & 11. Analytics, SLOs, Benchmark v2 (101 cases + Ablation) & CSV Export
            page.get_by_role("link", name="Analytics & SLOs", exact=True).click()
            page.get_by_role("heading", name="Enterprise Analytics, SLOs & Benchmarks").wait_for(
                timeout=10000
            )
            page.get_by_text("SLO-AVAIL-PAY").first.wait_for(timeout=10000)
            with page.expect_download() as dl_info:
                page.get_by_role("button", name="Export CSV").click()
            assert dl_info.value.suggested_filename == "pulsetrace-analytics.csv"

            page.get_by_label("Benchmark Suite Version").select_option("v2")
            with page.expect_response(
                lambda r: "/api/v1/benchmarks/run" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Run Benchmark Suite").click()
            page.get_by_text("Detection Strategy Comparison (101 Runs)").wait_for(timeout=20000)
            page.get_by_text("Progressive RCA Ablation").first.wait_for(timeout=10000)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "12-analytics-slos-benchmarks.png"), full_page=True
            )

            # Verify Audit Chain Integrity in Audit Log UI
            page.get_by_role("link", name="Audit Log", exact=True).click()
            page.get_by_role("button", name="Verify Chain Integrity").click()
            page.get_by_text("Cryptographic SHA-256 Chain Verified").first.wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "14-audit-verify.png"), full_page=True)
        finally:
            browser.close()

    assert not page_errors, f"Uncaught page errors: {page_errors}"
    assert not console_errors, f"Browser console errors: {console_errors}"
