# `analytics/` — Deterministic Analytical & Root-Cause Engine (Phase 4 & Phase 6)

Reserved top-level boundary for:
- Anomaly detection (static thresholds, rolling mean/std, EWMA, percentile/seasonal baselines).
- Alert deduplication, grouping, suppression, and correlation.
- CMDB blast-radius scoring.
- Explainable multi-signal root-cause ranking (facts → derived findings → suspected causes → hypotheses).

**Isolation rule (ADR-005):** Modules in `analytics/` must **never** import from `evaluation/` or access ground-truth fault records.
