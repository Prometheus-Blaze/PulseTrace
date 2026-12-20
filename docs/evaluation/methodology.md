# Evaluation & Benchmarking Methodology (Phase 3 / Phase 9)

## Core Principle
No performance or accuracy claim is reported without reproducible measurement against isolated ground truth (`ADR-005`).

## Ground-Truth Isolation Protocol
1. Scenario Laboratory assigns a `run_id` and records `random_seed`, `scenario_id`, injected fault parameters, `target_ci_key`, `fault_started_at`, `fault_ended_at`, and expected recovery criteria in `evaluation/` storage.
2. `analytics/` and `ai/` observe **only** telemetry (metrics, logs, traces), CMDB topology, change history, job executions, and business-process events.
3. After the experiment ends, the evaluator computes scores by joining the engine's timestamped outputs against the ground-truth record.

## Comparison Ladder (Mandatory Phase 9 Ablations)
1. **Static thresholds** (baseline)
2. **Statistical anomaly detection** (rolling mean/std, EWMA, percentile baselines)
3. **Correlation-assisted detection** (dedup + dependency graph + alert grouping)
4. **Combined investigation engine** (anomaly + correlation + trace/change/dependency RCA ranker)

## Planned Metrics
- **Detection:** Precision, Recall, F1-score, False-Positive Rate, Detection Latency (s).
- **Root-Cause:** Top-1 accuracy, Top-3 accuracy, Mean Reciprocal Rank (MRR), Evidence Completeness, Compound-Incident accuracy.
- **Operational:** MTTD, MTTA, MTTR, alert compression ratio, SLA compliance, business-process disruption duration.
- **Engineering:** Ingestion throughput (spans/s), API p50/p95/p99 latency, query latency, RAM footprint, AI cost per investigation.
