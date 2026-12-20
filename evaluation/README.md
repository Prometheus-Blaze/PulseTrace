# `evaluation/` — Isolated Ground-Truth & Benchmarking Subsystem (Phase 3 & Phase 9)

Reserved top-level boundary for:
- Scenario definitions catalogue (>= 60 definitions across 12 categories + compound scenarios).
- Immutable ground-truth records written by Scenario Laboratory experiments.
- Post-hoc evaluation metrics (Precision, Recall, F1, Detection Latency, Top-1/Top-3 RCA accuracy, MRR, MTTD/MTTA/MTTR).
- Reproducible ablation runner comparing static, statistical, correlation-assisted, and combined detection.

**Isolation rule (ADR-005):** One-way boundary — `analytics/` and `ai/` must never read from `evaluation/`.
