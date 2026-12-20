"""End-to-end Playwright browser test exercising the live PulseTrace UI and O2C stack."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright

FRONTEND_URL = os.getenv("PULSETRACE_E2E_FRONTEND_URL", "http://127.0.0.1:5173")
BACKEND_URL = os.getenv("PULSETRACE_E2E_BACKEND_URL", "http://127.0.0.1:8000")
PAYMENT_URL = os.getenv("PAYMENT_SERVICE_URL", "http://127.0.0.1:8104")
DEFAULT_SHOT_DIR = (
    r"C:\Users\adity\.gemini\antigravity\brain\277a3523-bfdd-4dcb-9666-abbf44b2f4d6"
    r"\scratch\screenshots"
)
SCREENSHOT_DIR = Path(os.getenv("PULSETRACE_E2E_SCREENSHOT_DIR", DEFAULT_SHOT_DIR))


def _live_stack_ready() -> bool:
    try:
        fe = httpx.get(FRONTEND_URL, timeout=2.0)
        cat = httpx.get(f"{BACKEND_URL}/api/v1/faults/catalog", timeout=2.0)
        pay = httpx.get(f"{PAYMENT_URL}/health", timeout=2.0)
        return (
            fe.status_code == 200
            and cat.status_code == 200
            and cat.json().get("sandbox_enabled") is True
            and pay.status_code == 200
        )
    except httpx.HTTPError:
        return False


@pytest.mark.e2e
def test_live_browser_full_experiment_workflow() -> None:
    if not _live_stack_ready():
        pytest.skip(
            "Live stack (Vite :5173, Backend :8000 with sandbox enabled, O2C :8101-8110) "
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
            # 1. Command Centre initial check
            page.goto(FRONTEND_URL, wait_until="networkidle")
            page.get_by_role("heading", name="Enterprise Command Centre").wait_for(timeout=10000)

            # 2. Navigate to Simulation Lab, reset clean, start baseline, and adjust workload
            page.get_by_role("link", name="Simulation Lab", exact=True).click()
            page.get_by_role("heading", name="Simulation & Fault Laboratory").wait_for(
                timeout=10000
            )
            page.get_by_text("Sandbox Guard:").wait_for(timeout=5000)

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

            # Adjust workload rate upward cleanly
            rate_input.fill("60")
            with page.expect_response(
                lambda r: "/api/v1/simulation/start" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="Start Simulation", exact=True).click()

            # Wait for real O2C orders to finish during healthy baseline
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
                timeout=5.0,
            ).json()
            print("BASELINE_PAYMENT_METRICS:", baseline_metrics)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "02-simulation-lab-baseline.png"), full_page=True
            )

            # 3. Observe live telemetry
            page.get_by_role("link", name="Observability", exact=True).click()
            page.get_by_role("heading", name="Real-Time Observability Explorer").wait_for(
                timeout=10000
            )
            page.get_by_role("cell", name="payment-service").first.wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "03-observability.png"), full_page=True)

            # 4. Inspect Live Topology & upstream downstream
            page.get_by_role("link", name="Live Topology", exact=True).click()
            page.get_by_role("heading", name="Live Service Topology & CMDB").wait_for(timeout=10000)
            page.get_by_text("Node Inspector: payment-service").wait_for(timeout=10000)
            page.get_by_text("rpm").first.wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "04-live-topology.png"), full_page=True)

            # 5. Back to Simulation Lab: Inject Payment DB Delay experiment
            page.get_by_role("link", name="Simulation Lab", exact=True).click()
            page.get_by_role("button", name="1. Capture Baseline & Inject Payment DB Delay").click()
            fault_banner = page.get_by_text(
                "active fault(s): payment-service (db_operation_delay)"
            ).first
            fault_banner.wait_for(timeout=10000)
            page.wait_for_timeout(8000)
            degraded_metrics = httpx.get(
                f"{BACKEND_URL}/api/v1/telemetry/metrics?window_minutes=2&service_name=payment-service",
                timeout=5.0,
            ).json()
            print("DEGRADED_PAYMENT_METRICS:", degraded_metrics)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "05-simulation-lab-fault-injected.png"),
                full_page=True,
            )

            # Trigger / verify anomaly detection & incident link (works alongside worker detection)
            with page.expect_response(
                lambda r: "/api/v1/incidents/detect" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="2. Run Anomaly Detection & Open Incident").click()
            inspect_link = page.locator("a", has_text="Inspect INC-")
            inspect_link.wait_for(timeout=10000)
            inc_text = inspect_link.inner_text()
            inc_key = inc_text.replace("Inspect ", "").replace(" →", "").strip()

            # 6. Open correlated incident & inspect RCA evidence + transition state
            inspect_link.click()
            page.get_by_text(f"{inc_key} —").wait_for(timeout=10000)
            page.get_by_text("Explainable Root-Cause Analysis").wait_for(timeout=10000)
            page.get_by_text("Database Degradation in payment-service").first.wait_for(
                timeout=10000
            )
            page.get_by_text("Process: ORDER_TO_CASH").first.wait_for(timeout=10000)
            page.get_by_role("button", name="→ Acknowledged").click()
            page.wait_for_timeout(600)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "06-incident-investigation.png"), full_page=True
            )

            # 7. Command Centre screenshot with live incident/telemetry
            page.get_by_role("link", name="Command Centre", exact=True).click()
            page.get_by_text(inc_key).first.wait_for(timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "01-command-centre.png"), full_page=True)

            # 8. Return to Simulation Lab: Deactivate fault, wait for healthy spans, evaluate report
            page.get_by_role("link", name="Simulation Lab", exact=True).click()
            with page.expect_response(
                lambda r: "/recover" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="3. Deactivate Fault").click()
            page.wait_for_timeout(7000)
            with page.expect_response(
                lambda r: "/evaluate" in r.url and r.status == 200
            ):
                page.get_by_role("button", name="4. Verify Recovery & Evaluate").click()
            page.get_by_text("YES (payment-service)").wait_for(timeout=10000)
            experiments = httpx.get(f"{BACKEND_URL}/api/v1/experiments", timeout=5.0).json()
            print("LATEST_EXPERIMENT_EVALUATION:", experiments[0] if experiments else None)
            page.screenshot(
                path=str(SCREENSHOT_DIR / "07-experiment-evaluation.png"), full_page=True
            )

            # Cleanly stop background traffic simulation
            stop_btn = page.get_by_role("button", name="Stop")
            if stop_btn.is_enabled():
                stop_btn.click()
                page.wait_for_timeout(500)
        finally:
            browser.close()

    assert not page_errors, f"Uncaught page errors: {page_errors}"
    assert not console_errors, f"Browser console errors: {console_errors}"
