# PulseTrace Enterprise — Methodologies, Onboarding & Live Demo Script

## 1. Incident Investigation Methodology

PulseTrace separates operational investigation into four epistemic tiers so correlation is never presented as proven causality:

1. **Directly Observed Facts:** Raw span percentiles (`p50`, `p95`, trace `self_time`), leaf error counts, DB delay attributes (`db.fault_delay_ms`), failed integration DLQ counts, and OTLP logs recorded inside the investigation window.
2. **Derived Analytical Findings:** Graph reachability (`CMDB` + observed runtime span edges), statistical deviations (`MAD-EWMA` vs baseline), and trace-verified transaction impact (`observed_business_impact` isolated from theoretical `potential_blast_radius`).
3. **Ranked Suspected Causes:** Deterministic weighted multi-signal candidates (`analytics/rca.py`) ranked by additive interpretable points across 8 dimensions (topology, leaf/self-time temporal precedence, self-time contribution, leaf errors, DB latency signatures, change overlap, async/job failures, historical recurrence).
4. **Unverified Hypotheses:** Coincidental deployments (`ChangeRequest` within 90m) or downstream explanations requiring operator verification via PulseQL queries, runbooks, or remediation approvals.

---

## 2. Benchmark v2 Experimental Methodology

- **Zero Leakage Guarantee:** [detector.py](file:///C:/Users/adity/Desktop/AADI/PROJECTS/PulseTrace/analytics/detector.py) and [rca.py](file:///C:/Users/adity/Desktop/AADI/PROJECTS/PulseTrace/analytics/rca.py) contain zero imports or queries touching `FaultInjection` or `EvaluationGroundTruth` (verified statically via AST test).
- **Stratified 101-Case Matrix ([benchmark_v2.py](file:///C:/Users/adity/Desktop/AADI/PROJECTS/PulseTrace/evaluation/benchmark_v2.py)):**
  - `dev` split (`seed=42`, nominal `1.0x` intensities, low jitter): `29` executable scenarios + `4` controls (`33` cases).
  - `calibration` split (`seed=107`, attenuated `0.72x` intensities, delayed arrivals, `14%` jitter): `29` scenarios + `4` controls (`33` cases).
  - `held_out_test` split (`seed=256`, shifted `1.42x` intensities, sparse telemetry, `20%` jitter, compound multi-fault overlap): `29` scenarios + `6` edge/outlier controls (`35` cases).
- **Detector Comparisons:** Static Threshold (`p95 >= 450ms`), Rolling Median+MAD (`p50 > base + 3*MAD`), EWMA-only, and Combined Multi-Signal (`min_independent_traces = 2` noise suppression).
- **Progressive RCA Ablation Tiers:** Measures `telemetry_only` -> `plus_dependencies` -> `plus_trace_attribution` -> `full` on held-out multi-hop trace trees.
- **Performance Honesty:** In-memory SQLite isolation throughput is reported separately from file-backed SQLite WAL commit throughput and documented explicitly as local development timing rather than production PostgreSQL cluster performance.

---

## 3. Developer Onboarding & Live Technical Demonstration Script

### Initial Setup (Local Windows 11 / 8 GB Sandbox)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,postgres]"
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
.\.venv\Scripts\python.exe scripts\init_local.py
```

### Live Guided Technical Demo Walkthrough (10 Steps)
1. **Launch Selective Stack:** Run `$env:SIMULATOR_FAULT_INJECTION_ENABLED='true'; $env:SIMULATOR_ENVIRONMENT_TAG='local-sandbox'; .\.venv\Scripts\python.exe scripts\run_local_slice.py --group o2c` and start Vite (`cd frontend; npm run dev -- --host 127.0.0.1 --port 5173`).
2. **Bootstrap Admin & RBAC:** Sign in at `/` via `admin@northstar.example`, visit `/users`, provision an `Executive Read-Only User` or rotate your session token cleanly.
3. **Establish Baseline Traffic:** Open **Simulation Lab**, click **Reset All**, start Order-to-Cash at `60 orders/min`, confirm green transactions & baseline telemetry in **Observability**.
4. **External OTel SDK Telemetry:** Run `.\.venv\Scripts\python.exe scripts\independent_otel_app.py --count 4 --degraded` and inspect OTLP spans, native counters/histograms, and trace-correlated error logs under **Observability -> OTLP Metrics / OTLP Structured Logs**.
5. **Inject Payment DB Degradation:** In **Simulation Lab**, run **Step 1 (Capture Baseline & Inject Payment DB Delay)** (`550 ms` on `payment-service`), inspect downstream elevation on **Live Topology** (`order-service` / `api-gateway`).
6. **Automated Alerting & Explainable RCA:** Run **Step 2 (Detect & Open Incident)**, open the generated `INC-*` workspace in **Incidents & Alerts**, inspect Top-1 RCA (`payment-service`), observed facts vs trace-attributed orders, and follow **CROSS-LINKS** to Problem `PRB-0001` & Change `CHG-0001`.
7. **Governance Actions:** Create/approve a Problem or Change record, execute allowlisted Runbook `RBK-0001` (`REANALYZE_INCIDENT_RCA`), and inspect SHA-256 chain validation on **Audit Log -> Verify Chain Integrity**.
8. **PulseQL & Evidence-First AI:** Visit **PulseQL AI**, execute `FIND latency anomalies WHERE service = payment-service DURING last 30 minutes ORDER BY p95_latency DESC LIMIT 10`, test SQLi rejection (`DROP TABLE incidents`), and approve/reject an AI remediation proposal.
9. **Recovery & Evaluation:** Return to **Simulation Lab**, deactivate fault & run **Verify & Evaluate** -> confirm two consecutive healthy recovery windows & `PASS` verdict.
10. **Analytics, CSV & Benchmark v2:** Visit **Analytics & SLOs**, run **Benchmark v2 (101 cases + Ablation)**, inspect ablation lift and export analytics CSV.
