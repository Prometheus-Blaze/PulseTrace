# PulseTrace Enterprise v1.0.0 — End-to-End Demo Script

A concise 8-minute walkthrough highlighting Northstar Industrial Group operations intelligence.

## Setup (Local Windows 11, No Docker Required)

```powershell
.\.venv\Scripts\python.exe scripts\init_local.py
$env:SIMULATOR_FAULT_INJECTION_ENABLED='true'
$env:SIMULATOR_ENVIRONMENT_TAG='local-sandbox'
.\.venv\Scripts\python.exe scripts\run_local_slice.py --group o2c
# Second terminal:
Set-Location frontend; npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173`. Sign in (or bootstrap `admin@northstar.example` on a fresh DB).

## Walkthrough Steps

1. **Command Centre (`/`):** Show the 4×2 KPI overview, enterprise health, business process states, and recent incidents. Toggle Light/Dark mode.
2. **Simulation Lab (`/simulation-lab`):**
   - Start a lightweight Order-to-Cash simulation (18 orders/min, concurrency 2).
   - Scroll naturally to the **Incident Scenario Catalogue** (`47 EXECUTABLE`, `21 DOCUMENTED_ONLY`, `10 compound`) — note full visibility of the `Action` column with zero nested scrollbar.
   - Inject `payment-service` → `db_operation_delay` (`550 ms`) and observe the Fault Table clearly distinguishing `Fault State: ACTIVE` vs `Target Service Health (15m)`.
3. **Observability (`/observability`):** Observe real SSE-streamed throughput & p95 latency rise (cookie-authenticated, no `?token=` in URL). Switch across Traces, OTLP Metrics, and OTLP Logs tabs.
4. **Live Topology (`/cmdb`):** Click `payment-service` to inspect upstream/downstream CMDB dependencies and affected business processes.
5. **Incidents & Investigation (`/incidents`):** Trigger anomaly detection, open the auto-correlated incident, review explainable root-cause candidates (facts vs findings vs hypotheses), add an investigation note, and advance workflow state.
6. **Recovery & Evaluation:** Deactivate the fault in Simulation Lab, verify recovery over consecutive healthy windows, and inspect the ground-truth-isolated evaluator report.
7. **PulseQL Studio (`/pulseql`):** Execute a typed read-only PulseQL query (e.g., `incidents WHERE service = "payment-service"`) and review AST + compiled SQL + explicit fallback/LLM status.
8. **Analytics & Benchmark v3 (`/analytics`):** Run **Benchmark v3** to view v2 recall reconciliation, Parameter vs Scenario (withheld-family) generalisation, confusion matrices, 95% Wilson CIs, and the 8-tier RCA ablation table (including `perturbed_cmdb_graph`).
9. **Platform Health (`/platform-health`) & Audit Log (`/audit`):** Show the 3-way telemetry isolation table (`pulsetrace_internal`, `northstar_enterprise`, `external_otlp`), run the sandbox Self-Check Probe, verify the SHA-256 audit chain, and download the verified NDJSON export.
