"""Track 7 Playwright Visual QA & Responsive Layout Regression Suite."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import Page, sync_playwright

FRONTEND_URL = os.getenv("PULSETRACE_E2E_FRONTEND_URL", "http://127.0.0.1:5173")
BACKEND_URL = os.getenv("PULSETRACE_E2E_BACKEND_URL", "http://127.0.0.1:8000")
E2E_ADMIN_EMAIL = os.getenv("PULSETRACE_E2E_ADMIN_EMAIL", "admin@northstar.example")
E2E_ADMIN_PASS = os.getenv("PULSETRACE_E2E_ADMIN_PASS", "")
SHOT_DIR = Path(
    os.getenv(
        "PULSETRACE_TRACK7_SHOT_DIR",
        r"C:\Users\adity\.gemini\antigravity\brain\277a3523-bfdd-4dcb-9666-abbf44b2f4d6"
        r"\scratch\track7-screenshots",
    )
)

ROUTES = [
    ("01-command-centre", "/"),
    ("02-simulation-lab", "/simulation-lab"),
    ("04-observability", "/observability"),
    ("05-service-topology", "/cmdb"),
    ("06-business-processes", "/processes"),
    ("07-incident-investigation", "/incidents"),
    ("08-problems", "/problems"),
    ("09-changes", "/changes"),
    ("10-runbooks", "/runbooks"),
    ("11-pulseql-studio", "/pulseql"),
    ("12-analytics-slos", "/analytics"),
    ("13-jobs", "/jobs"),
    ("14-integrations", "/integrations"),
    ("15-audit-verify", "/audit"),
    ("16-users-rbac", "/users"),
    ("17-platform-health", "/platform-health"),
    ("18-platform-status", "/roadmap"),
]


def _stack_ready() -> bool:
    try:
        fe = httpx.get(FRONTEND_URL, timeout=2.0)
        hl = httpx.get(f"{BACKEND_URL}/api/v1/health", timeout=2.0)
        return fe.status_code == 200 and hl.status_code == 200
    except Exception:
        return False


def _login(page: Page) -> None:
    page.goto(FRONTEND_URL, wait_until="networkidle")
    page.get_by_label("Synthetic Enterprise Email").fill(E2E_ADMIN_EMAIL)
    page.locator('input[type="password"]').fill(E2E_ADMIN_PASS)
    page.locator('button[type="submit"]').click()
    page.get_by_role("heading", name="Enterprise Command Centre").wait_for(timeout=10000)


def _assert_no_doc_overflow(page: Page, context_label: str) -> None:
    metrics = page.evaluate(
        """() => ({
            docScrollWidth: document.documentElement.scrollWidth,
            innerWidth: window.innerWidth,
        })"""
    )
    assert metrics["docScrollWidth"] <= metrics["innerWidth"] + 1, (
        f"Horizontal document overflow on {context_label}: "
        f"scrollWidth={metrics['docScrollWidth']} > innerWidth={metrics['innerWidth']}"
    )


def _assert_no_nested_vertical_table_scroll(page: Page, context_label: str) -> None:
    offenders = page.evaluate(
        """() => {
            const bad = [];
            for (const tbl of document.querySelectorAll('main table')) {
                let p = tbl.parentElement;
                while (p && p.tagName !== 'MAIN' && p.tagName !== 'BODY') {
                    const cs = window.getComputedStyle(p);
                    const oy = cs.overflowY;
                    if ((oy === 'auto' || oy === 'scroll') && p.scrollHeight > p.clientHeight + 2) {
                        bad.push({
                            table: tbl.getAttribute('aria-label') || 'unnamed',
                            tag: p.tagName,
                            scrollHeight: p.scrollHeight,
                            clientHeight: p.clientHeight,
                        });
                        break;
                    }
                    p = p.parentElement;
                }
            }
            return bad;
        }"""
    )
    assert not offenders, f"Nested vertical scroll wrapping table on {context_label}: {offenders}"


@pytest.mark.e2e
def test_track7_visual_qa_responsive_and_scenario_table() -> None:
    if not os.getenv("RUN_BROWSER_E2E"):
        pytest.skip("Set RUN_BROWSER_E2E=1 to execute Track 7 browser visual QA.")
    if not E2E_ADMIN_PASS:
        pytest.skip("Set PULSETRACE_E2E_ADMIN_PASS to execute browser visual QA.")
    if not _stack_ready():
        pytest.skip("Live stack (:5173, :8000) is not running; skipping visual QA.")

    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
            page = ctx.new_page()
            page.on(
                "console",
                lambda m: console_errors.append(m.text) if m.type == "error" else None,
            )
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            _login(page)

            # Audit all routes at 1920x1080
            for slug, path in ROUTES:
                page.goto(f"{FRONTEND_URL}{path}", wait_until="networkidle")
                page.wait_for_timeout(450)
                _assert_no_doc_overflow(page, f"{path} @1920x1080")
                _assert_no_nested_vertical_table_scroll(page, f"{path} @1920x1080")
                page.screenshot(path=str(SHOT_DIR / f"{slug}-1920.png"), full_page=True)

            # Capture focused Incident Scenario Catalogue screenshot & verify Action column
            page.goto(f"{FRONTEND_URL}/simulation-lab", wait_until="networkidle")
            cat_table = page.locator('table[aria-label="Incident Scenario Catalogue"]')
            cat_table.wait_for(timeout=10000)
            cat_table.scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOT_DIR / "03-scenario-catalogue-1920.png"))

            # Verify Scenario Catalogue Action column geometry across desktop viewports
            for w, h in [(1920, 1080), (1600, 900), (1366, 768), (1280, 720)]:
                page.set_viewport_size({"width": w, "height": h})
                page.wait_for_timeout(250)
                _assert_no_doc_overflow(page, f"/simulation-lab @{w}x{h}")
                _assert_no_nested_vertical_table_scroll(page, f"/simulation-lab @{w}x{h}")

                # Check header & final column button alignment / zero overlap
                if w >= 1280:
                    geom = page.evaluate(
                        """() => {
                            const tbl = document.querySelector(
                                'table[aria-label="Incident Scenario Catalogue"]'
                            );
                            const wrap = tbl.parentElement;
                            const actionTh = Array.from(tbl.querySelectorAll('thead th')).at(-1);
                            const execBtn = tbl.querySelector('tbody tr button');
                            const wr = wrap.getBoundingClientRect();
                            const thr = actionTh.getBoundingClientRect();
                            const br = execBtn.getBoundingClientRect();
                            return {
                                wrapRight: wr.right,
                                wrapClientW: wrap.clientWidth,
                                wrapScrollW: wrap.scrollWidth,
                                wrapClientH: wrap.clientHeight,
                                wrapScrollH: wrap.scrollHeight,
                                thRight: thr.right,
                                thText: actionTh.innerText.trim(),
                                btnRight: br.right,
                                btnWidth: br.width,
                                btnText: execBtn.innerText.trim(),
                            };
                        }"""
                    )
                    assert geom["thText"].upper() == "ACTION"
                    assert geom["btnText"] == "Execute"
                    assert geom["btnWidth"] >= 50
                    assert geom["wrapScrollH"] <= geom["wrapClientH"] + 2
                    assert geom["btnRight"] <= geom["wrapRight"] + 1, (
                        f"Execute button clipped at {w}x{h}: {geom}"
                    )
                    assert geom["thRight"] <= geom["wrapRight"] + 1, (
                        f"Action header clipped at {w}x{h}: {geom}"
                    )

            # Verify category + executable filtering on Scenario Catalogue
            page.get_by_label("Filter scenario category").select_option("database_degradation")
            page.wait_for_timeout(300)
            assert (
                page.locator('table[aria-label="Incident Scenario Catalogue"] tbody tr').count() > 0
            )
            page.get_by_label("Filter scenario category").select_option("")
            page.get_by_label("Executable only").check()
            page.wait_for_timeout(300)
            assert "Reference Only" not in cat_table.inner_text()
            page.get_by_label("Executable only").uncheck()
            page.set_viewport_size({"width": 1366, "height": 768})
            cat_table.scroll_into_view_if_needed()
            page.wait_for_timeout(250)
            page.screenshot(path=str(SHOT_DIR / "03-scenario-catalogue-1366.png"))

            # Light theme verification on Command Centre & Simulation Lab
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.get_by_role("button", name="Toggle color theme").click()
            page.wait_for_timeout(250)
            page.goto(f"{FRONTEND_URL}/", wait_until="networkidle")
            page.wait_for_timeout(350)
            _assert_no_doc_overflow(page, "/ light @1920x1080")
            page.screenshot(path=str(SHOT_DIR / "01-command-centre-light-1920.png"), full_page=True)
            # Toggle back to dark mode cleanly
            page.get_by_role("button", name="Toggle color theme").click()

            # Tablet 768x1024 responsive check + drawer toggle
            page.set_viewport_size({"width": 768, "height": 1024})
            page.goto(f"{FRONTEND_URL}/", wait_until="networkidle")
            page.wait_for_timeout(300)
            _assert_no_doc_overflow(page, "/ @768x1024")
            page.get_by_role("button", name="Open navigation menu").wait_for(timeout=5000)
            page.screenshot(path=str(SHOT_DIR / "01-command-centre-tablet-768.png"), full_page=True)
            page.get_by_role("button", name="Open navigation menu").click()
            page.get_by_role("dialog", name="Mobile navigation menu").wait_for(timeout=5000)
            page.get_by_role("button", name="Close navigation menu").click()

            ctx.close()
        finally:
            browser.close()

    assert not page_errors, f"Uncaught page errors: {page_errors}"
    assert not console_errors, f"Browser console errors: {console_errors}"
