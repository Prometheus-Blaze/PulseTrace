"""End-to-end Playwright browser test exercising Phase 2 PulseTrace Enterprise UI and O2C stack."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright

FRONTEND_URL = os.getenv("PULSETRACE_E2E_FRONTEND_URL", "http://127.0.0.1:5173")
BACKEND_URL = os.getenv("PULSETRACE_E2E_BACKEND_URL", "http://127.0.0.1:8000")
PAYMENT_URL = os.getenv("PAYMENT_SERVICE_URL", "http://127.0.0.1:8104")
E2E_ADMIN_EMAIL = os.getenv("PULSETRACE_E2E_ADMIN_EMAIL", "admin@northstar.example")
E2E_ADMIN_PASS = os.getenv("PULSETRACE_E2E_ADMIN_PASS", "Northstar-Live-Verify-947!")
DEFAULT_SHOT_DIR = (
    r"C:\Users\adity\.gemini\antigravity\brain\277a3523-bfdd-4dcb-9666-abbf44b2f4d6"
    r"\scratch\screenshots"
)
SCREENSHOT_DIR = Path(os.getenv("PULSETRACE_E2E_SCREENSHOT_DIR", DEFAULT_SHOT_DIR))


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
def test_live_browser_full_experiment_and_phase2_workspace() -> None:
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
        context = browser.new_context(viewport={"width": 1920, "height": 1080})
        page = context.new_page()
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        try:
            # 0. Authenticate cleanly (bootstrap if fresh DB, otherwise login)
            page.goto(FRONTEND_URL, wait_until="networkidle")
            page.get_by_text("Identity & RBAC Gateway").wait_for(timeout=10000)
            page.get_by_label("Synthetic Enterprise Email").fill(E2E_ADMIN_EMAIL)
            page.locator('input[type="password"]').fill(E2E_ADMIN_PASS)
            page.locator('button[type="submit"]').click()

            # 1. Command Centre initial check
            page.get_by_role("heading", name="Enterprise Command Centre").wait_for(timeout=10000)
            page.get_by_text("Enterprise Administrator").first.wait_for(timeout=5000)
            token = page.evaluate("() => window.localStorage.getItem('pt-auth-token')")
            assert token, "Expected authenticated bearer token in localStorage"
            api_headers = {"Authorization": f"Bearer {token}"}

            cat = httpx.get(
                f"{BACKEND_URL}/api/v1/faults/catalog", headers=api_headers, timeout=3.0
            ).json()
            assert cat.get("sandbox_enabled") is True, "Local sandbox fault injection must be ON"

            # 2. Simulation Lab + 68-Scenario Catalogue + Baseline O2C traffic
            page.get_by_role("link", name="Simulation Lab", exact=True).click()
            page.get_by_role("heading", name="Simulation & Fault Laboratory").wait_for(
                timeout=10000
            )
            page.get_by_text("Incident Scenario Catalogue (68 Scenarios)").wait_for(timeout=10000)
            page.get_by_text("SCN-CMP-001").first.wait_for(timeout=5000)

            with page.expect_response(
                lambda r: "/api/v1/simulation/reset" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Reset All", exact=True).click()

            rate_input = page.get_by_label("Orders / Min (1–120)")
            rate_input.fill("30")
            with page.expect_response(
                lambda r: "/api/v1/simulation/start" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Start Simulation", exact=True).click()
            page.wait_for_timeout(3500)

            rate_input.fill("60")
            with page.expect_response(
                lambda r: "/api/v1/simulation/start" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Start Simulation", exact=True).click()

            page.wait_for_function(
                """() => {
                    const txt = document.body.innerText;
                    const m = txt.match(/SUCCEEDED\\s+(\\d+)/i);
                    return m && parseInt(m[1], 10) >= 2;
                }""",
                timeout=30000,
            )
            baseline_metrics = httpx.get(
                f"{BACKEND_URL}/api/v1/telemetry/metrics?window_minutes=1&service_name=payment-service",
                headers=api_headers,
                timeout=5.0,
            ).json()
            print("BASELINE_PAYMENT_METRICS:", baseline_metrics)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "02-simulation-lab-baseline.png"), full_page=True
            )

            # 3. Observability Explorer
            page.get_by_role("link", name="Observability", exact=True).click()
            page.get_by_role("heading", name="Real-Time Observability Explorer").wait_for(
                timeout=10000
            )
            page.get_by_role("cell", name="payment-service").first.wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "03-observability.png"), full_page=True)

            # 4. Live Topology
            page.get_by_role("link", name="Live Topology", exact=True).click()
            page.get_by_role("heading", name="Live Service Topology & CMDB").wait_for(timeout=10000)
            page.get_by_text("Node Inspector: payment-service").wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "04-live-topology.png"), full_page=True)

            # 5. Back to Simulation Lab: Inject Payment DB Delay experiment
            page.get_by_role("link", name="Simulation Lab", exact=True).click()
            page.get_by_role("button", name="1. Capture Baseline & Inject Payment DB Delay").click()
            page.get_by_text(
                "active fault(s): payment-service (db_operation_delay)"
            ).first.wait_for(timeout=10000)
            page.wait_for_timeout(8000)
            degraded_metrics = httpx.get(
                f"{BACKEND_URL}/api/v1/telemetry/metrics?window_minutes=2&service_name=payment-service",
                headers=api_headers,
                timeout=5.0,
            ).json()
            print("DEGRADED_PAYMENT_METRICS:", degraded_metrics)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "05-simulation-lab-fault-injected.png"),
                full_page=True,
            )

            # Run detection & open incident
            with page.expect_response(
                lambda r: "/api/v1/incidents/detect" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="2. Run Anomaly Detection & Open Incident").click()
            inspect_link = page.locator("a", has_text="Inspect INC-")
            inspect_link.wait_for(timeout=10000)
            inc_key = inspect_link.inner_text().replace("Inspect ", "").replace(" →", "").strip()

            # 6. Incident Investigation, Cross-Links & State Transition
            inspect_link.click()
            page.get_by_text(f"{inc_key} —").wait_for(timeout=10000)
            page.get_by_text("Explainable Root-Cause Analysis").wait_for(timeout=10000)
            page.get_by_text("Cross-Links:").wait_for(timeout=5000)
            page.get_by_text("Database Degradation in payment-service").first.wait_for(
                timeout=10000
            )
            page.get_by_role("button", name="→ Acknowledged").click()
            page.wait_for_timeout(500)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "06-incident-investigation.png"), full_page=True
            )

            # 7. Command Centre screenshot (verifies full Panel F & I + live incident + matrix)
            page.get_by_role("link", name="Command Centre", exact=True).click()
            page.get_by_text(inc_key).first.wait_for(timeout=10000)
            page.get_by_role("cell", name="payment-service").first.wait_for(timeout=10000)
            page.get_by_text("CHG-0001").first.wait_for(timeout=10000)
            page.wait_for_timeout(400)
            page.screenshot(path=str(SCREENSHOT_DIR / "01-command-centre.png"), full_page=True)

            # 8. Recovery & Two-Window Scientific Evaluation
            page.get_by_role("link", name="Simulation Lab", exact=True).click()
            with page.expect_response(lambda r: "/recover" in r.url and r.status == 200):
                page.get_by_role("button", name="3. Deactivate Fault").click()
            page.wait_for_timeout(7500)
            with page.expect_response(lambda r: "/evaluate" in r.url and r.status == 200):
                page.get_by_role("button", name="4. Verify Recovery & Evaluate").click()
            page.get_by_text("YES (payment-service)").wait_for(timeout=10000)
            experiments = httpx.get(
                f"{BACKEND_URL}/api/v1/experiments", headers=api_headers, timeout=5.0
            ).json()
            print("LATEST_EXPERIMENT_EVALUATION:", experiments[0] if experiments else None)
            assert experiments and experiments[0]["evaluation_report"]["verdict"] == "PASS"
            page.screenshot(
                path=str(SCREENSHOT_DIR / "07-experiment-evaluation.png"), full_page=True
            )

            stop_btn = page.get_by_role("button", name="Stop")
            if stop_btn.is_enabled():
                stop_btn.click()
                page.wait_for_timeout(400)

            # 9. Governance Workflows, PulseQL AI, Analytics/SLOs & Benchmark UI Verification
            page.get_by_role("link", name="Problem Records", exact=True).click()
            page.get_by_role("heading", name="Problem Management & Known Errors").wait_for(
                timeout=10000
            )
            page.get_by_text("PRB-0001").first.wait_for(timeout=5000)
            page.screenshot(path=str(SCREENSHOT_DIR / "08-problems.png"), full_page=True)

            page.get_by_role("link", name="Change Management", exact=True).click()
            page.get_by_role("heading", name="Change & Release Management").wait_for(timeout=10000)
            page.get_by_text("CHG-0001").first.wait_for(timeout=5000)
            page.screenshot(path=str(SCREENSHOT_DIR / "09-changes.png"), full_page=True)

            page.get_by_role("link", name="Runbooks & SOPs", exact=True).click()
            page.get_by_role("heading", name="Knowledge Base & Safe Runbooks").wait_for(
                timeout=10000
            )
            page.get_by_text("RBK-0001").first.wait_for(timeout=5000)
            page.screenshot(path=str(SCREENSHOT_DIR / "10-runbooks.png"), full_page=True)

            page.get_by_role("link", name="PulseQL AI", exact=True).click()
            page.get_by_role(
                "heading", name="PulseQL Investigation Studio & AI Assistant"
            ).wait_for(timeout=10000)
            with page.expect_response(
                lambda r: "/api/v1/ai/investigate" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Investigate", exact=True).click()
            page.get_by_text("EV-001").first.wait_for(timeout=10000)
            with page.expect_response(
                lambda r: "/api/v1/pulseql/execute" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Compile & Execute PulseQL").click()
            page.get_by_text("PQL-").first.wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "11-pulseql-ai.png"), full_page=True)

            page.get_by_role("link", name="Analytics & SLOs", exact=True).click()
            page.get_by_role(
                "heading", name="Enterprise Analytics, SLOs & Benchmarks"
            ).wait_for(timeout=10000)
            page.get_by_text("SLO-AVAIL-PAY").first.wait_for(timeout=10000)
            with page.expect_response(
                lambda r: "/api/v1/benchmarks/run" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Run Benchmark Suite").click()
            page.get_by_text("Detection F1 (EWMA)").wait_for(timeout=15000)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "12-analytics-slos-benchmarks.png"), full_page=True
            )

            page.get_by_role("link", name="Users & RBAC", exact=True).click()
            page.get_by_role("heading", name="Enterprise Identity & 11-Role RBAC").wait_for(
                timeout=10000
            )
            page.get_by_text("admin@northstar.example").first.wait_for(timeout=5000)
            page.screenshot(path=str(SCREENSHOT_DIR / "13-users-rbac.png"), full_page=True)
        finally:
            browser.close()

    assert not page_errors, f"Uncaught page errors: {page_errors}"
    assert not console_errors, f"Browser console errors: {console_errors}"
