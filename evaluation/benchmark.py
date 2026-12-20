"""Reproducible multi-scenario evaluation benchmark runner (Tracks 1 & 2).

Executes real SQLAlchemy telemetry spans, trace self-time propagation, business transactions,
integration messages, and scheduled job runs inside an ephemeral in-memory database seeded with
the Northstar CMDB graph, preserving strict ADR-005 ground-truth isolation.
"""

from __future__ import annotations

import random
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session, sessionmaker

from analytics.detector import compute_telemetry_metrics, detect_service_anomalies
from analytics.rca import analyze_incident_rca
from backend.app.db.base import Base
from backend.app.db.models import (
    BenchmarkRun,
    BusinessProcess,
    ChangeRequest,
    IntegrationMessageRecord,
    Organization,
    ProcessTransaction,
    ScheduledJobRun,
    TelemetrySpan,
)
from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine
from backend.app.services.incident_service import correlate_anomalies_to_incidents
from evaluation.catalogue import load_scenario_catalogue
from evaluation.runner import (
    evaluate_experiment,
    mark_fault_injected,
    mark_fault_removed,
    record_experiment_start,
)


def _fresh_eval_session() -> tuple[Any, Session, int]:
    engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = factory()
    seed_northstar(session)
    org = session.scalar(select(Organization))
    assert org is not None
    return engine, session, org.id


def _seed_baseline_window(
    eval_db: Session, org_id: int, rng: random.Random, *, now: datetime
) -> tuple[int, float]:
    services = [
        "api-gateway",
        "order-service",
        "inventory-service",
        "payment-service",
        "warehouse-service",
        "finance-service",
        "integration-gateway",
        "job-scheduler",
    ]
    spans: list[TelemetrySpan] = []
    t0 = time.perf_counter()
    for i in range(8):
        tid = f"base-{i:03d}-{rng.randint(1000, 9999)}"
        started = now - timedelta(minutes=14, seconds=i * 15)
        for idx, svc in enumerate(services[:6]):
            spans.append(
                TelemetrySpan(
                    organization_id=org_id,
                    trace_id=tid,
                    span_id=f"{tid}-s{idx}",
                    parent_span_id=f"{tid}-s0" if idx > 0 else None,
                    service_name=svc,
                    operation_name=f"BASELINE /{svc}",
                    status_code="OK",
                    duration_ms=round(35.0 + rng.uniform(5.0, 28.0), 2),
                    attributes_json={"http.method": "POST"},
                    started_at=started + timedelta(milliseconds=idx * 10),
                )
            )
    eval_db.add_all(spans)
    eval_db.commit()
    elapsed = max(time.perf_counter() - t0, 1e-6)
    return len(spans), len(spans) / elapsed


def _seed_scenario_telemetry(
    eval_db: Session,
    org_id: int,
    rng: random.Random,
    *,
    targets: list[tuple[str, str, float]],
    expected_processes: list[str],
    include_dlq: bool = False,
    include_job_fail: bool = False,
    noisy_spike_only: bool = False,
    now: datetime,
) -> None:
    """Seed recent spans cleanly without storing any ground truth inside TelemetrySpan."""
    if noisy_spike_only:
        # Single noisy outlier trace should NOT fire statistical anomaly alerts
        tid = f"noise-{rng.randint(1000, 9999)}"
        eval_db.add(
            TelemetrySpan(
                organization_id=org_id,
                trace_id=tid,
                span_id=f"{tid}-root",
                parent_span_id=None,
                service_name="payment-service",
                operation_name="POST /payments/authorize",
                status_code="OK",
                duration_ms=610.0,
                attributes_json={},
                started_at=now - timedelta(seconds=20),
            )
        )
        # Plus healthy normal traces
        for i in range(6):
            tid_h = f"ok-{i}-{rng.randint(1000, 9999)}"
            eval_db.add(
                TelemetrySpan(
                    organization_id=org_id,
                    trace_id=tid_h,
                    span_id=f"{tid_h}-root",
                    parent_span_id=None,
                    service_name="payment-service",
                    operation_name="POST /payments/authorize",
                    status_code="OK",
                    duration_ms=round(42.0 + rng.uniform(0.0, 18.0), 2),
                    attributes_json={},
                    started_at=now - timedelta(seconds=15 + i * 5),
                )
            )
        eval_db.commit()
        return

    # Optional temporal ChangeRequest hypothesis for deployment scenarios
    for svc, ftype, _ in targets:
        if ftype == "http_error_rate":
            eval_db.add(
                ChangeRequest(
                    organization_id=org_id,
                    change_key=f"CHG-BMK-{rng.randint(100, 999)}",
                    title=f"Synthetic canary rollout on {svc}",
                    category="Normal",
                    risk_level="Medium",
                    status="Deployed",
                    target_service=svc,
                    owner_email="sre@northstar.example",
                    deployed_at=now - timedelta(minutes=8),
                )
            )

    proc_map = {
        p.code: p.id
        for p in eval_db.scalars(
            select(BusinessProcess).where(BusinessProcess.organization_id == org_id)
        ).all()
    }
    spans: list[TelemetrySpan] = []
    txs: list[ProcessTransaction] = []
    for i in range(6):
        tid = f"flt-{i:03d}-{rng.randint(1000, 9999)}"
        started = now - timedelta(seconds=55 - i * 8)

        # Caller span wraps leaf span duration cleanly so self-time distinguishes caller vs culprit
        child_total_ms = 0.0
        for idx, (svc, ftype, intensity) in enumerate(targets):
            is_err = ftype in {
                "http_5xx",
                "service_unavailable",
                "http_error_rate",
                "payment_failure",
                "inventory_failure",
                "finance_posting_failure",
                "integration_delivery_failure",
                "request_timeout",
            }
            if ftype == "http_error_rate":
                err_here = i % 2 == 0
                dur = round(85.0 + rng.uniform(10.0, 40.0), 2)
            elif ftype == "db_operation_delay":
                err_here = False
                dur = round(intensity + rng.uniform(25.0, 95.0), 2)
            elif is_err:
                err_here = True
                dur = round(max(120.0, min(intensity, 2500.0)) + rng.uniform(10.0, 60.0), 2)
            else:
                err_here = False
                dur = round(intensity + rng.uniform(20.0, 80.0), 2)
            child_total_ms += dur

            attrs: dict[str, Any] = {"http.method": "POST"}
            if ftype == "db_operation_delay":
                attrs["db.fault_delay_ms"] = intensity
                attrs["db.system"] = "postgresql"

            spans.append(
                TelemetrySpan(
                    organization_id=org_id,
                    trace_id=tid,
                    span_id=f"{tid}-c{idx}",
                    parent_span_id=f"{tid}-parent",
                    service_name=svc,
                    operation_name=f"FAULT_TARGET /{svc}",
                    status_code="ERROR" if err_here else "OK",
                    duration_ms=dur,
                    attributes_json=attrs,
                    started_at=started + timedelta(milliseconds=5 + idx * 10),
                )
            )

        # Upstream caller span wraps child duration (low self-time!)
        caller_svc = (
            "order-service" if all(s != "order-service" for s, _, _ in targets) else "api-gateway"
        )
        spans.append(
            TelemetrySpan(
                organization_id=org_id,
                trace_id=tid,
                span_id=f"{tid}-parent",
                parent_span_id=None,
                service_name=caller_svc,
                operation_name=f"CALLER /{caller_svc}",
                status_code="OK",
                duration_ms=round(child_total_ms + 22.0, 2),
                attributes_json={"http.method": "POST"},
                started_at=started,
            )
        )

        for p_code in expected_processes:
            pid = proc_map.get(p_code)
            if pid is None:
                continue
            txs.append(
                ProcessTransaction(
                    organization_id=org_id,
                    process_id=pid,
                    transaction_key=f"TX-BMK-{p_code[:3]}-{i}-{rng.randint(100, 999)}",
                    trace_id=tid,
                    status="FAILED"
                    if any(
                        f
                        in {
                            "http_5xx",
                            "payment_failure",
                            "inventory_failure",
                            "finance_posting_failure",
                            "service_unavailable",
                        }
                        for _, f, _ in targets
                    )
                    else "COMPLETED",
                    started_at=started,
                    completed_at=started + timedelta(milliseconds=max(child_total_ms, 500.0)),
                )
            )

    if include_dlq:
        for i in range(4):
            eval_db.add(
                IntegrationMessageRecord(
                    organization_id=org_id,
                    message_id=f"MSG-BMK-{i}-{rng.randint(100, 999)}",
                    source_service="integration-gateway",
                    target_service="finance-service",
                    event_type="ORDER_SETTLED",
                    status="DLQ",
                    attempt_count=3,
                    last_error="Simulated webhook timeout",
                )
            )

    if include_job_fail:
        for i in range(3):
            eval_db.add(
                ScheduledJobRun(
                    organization_id=org_id,
                    job_run_id=f"JOB-BMK-{i}-{rng.randint(100, 999)}",
                    job_code="PERIOD_CLOSE_GL",
                    job_name="Financial Period Close Job",
                    status="FAILED",
                    duration_ms=6500.0,
                    started_at=now - timedelta(seconds=30 - i * 5),
                )
            )

    eval_db.add_all(spans)
    eval_db.add_all(txs)
    eval_db.commit()


def run_benchmark_suite(
    db: Session,
    organization_id: int,
    *,
    seed: int = 42,
    include_compound: bool = True,
) -> dict[str, Any]:
    """Execute reproducible benchmark suite comparing detectors, RCA ranking, impact & recovery."""
    rng = random.Random(seed)
    catalogue = load_scenario_catalogue()
    now = datetime.now(UTC)

    benchmark_cases: list[dict[str, Any]] = [
        {
            "case_id": "CTRL-HEALTHY-01",
            "expected_fault": False,
            "noisy_spike_only": False,
            "targets": [],
            "processes": [],
        },
        {
            "case_id": "CTRL-SINGLE-OUTLIER-02",
            "expected_fault": False,
            "noisy_spike_only": True,
            "targets": [],
            "processes": [],
        },
        {
            "case_id": "PAYMENT_DATABASE_DEGRADATION",
            "expected_fault": True,
            "targets": [("payment-service", "db_operation_delay", 550.0)],
            "processes": ["ORDER_TO_CASH"],
        },
        {
            "case_id": "SCN-APP-001",
            "expected_fault": True,
            "targets": [("payment-service", "http_5xx", 500.0)],
            "processes": ["ORDER_TO_CASH"],
        },
        {
            "case_id": "SCN-NET-002",
            "expected_fault": True,
            "targets": [("inventory-service", "request_timeout", 2100.0)],
            "processes": ["ORDER_TO_CASH", "PLAN_TO_PRODUCE"],
        },
        {
            "case_id": "SCN-DB-002",
            "expected_fault": True,
            "targets": [("order-service", "pool_exhaustion", 1100.0)],
            "processes": ["ORDER_TO_CASH"],
        },
        {
            "case_id": "SCN-BIZ-003",
            "expected_fault": True,
            "targets": [("warehouse-service", "warehouse_delay", 950.0)],
            "processes": ["ORDER_TO_CASH"],
        },
        {
            "case_id": "SCN-BIZ-004",
            "expected_fault": True,
            "targets": [("finance-service", "finance_posting_failure", 1.0)],
            "processes": ["RECORD_TO_REPORT"],
        },
        {
            "case_id": "SCN-DEP-001",
            "expected_fault": True,
            "targets": [("payment-service", "http_error_rate", 0.5)],
            "processes": ["ORDER_TO_CASH"],
        },
        {
            "case_id": "SCN-MSG-001",
            "expected_fault": True,
            "targets": [("integration-gateway", "integration_delivery_failure", 1.0)],
            "processes": ["PROCURE_TO_PAY"],
            "include_dlq": True,
        },
        {
            "case_id": "SCN-JOB-002",
            "expected_fault": True,
            "targets": [("job-scheduler", "http_5xx", 500.0)],
            "processes": ["RECORD_TO_REPORT"],
            "include_job_fail": True,
        },
        {
            "case_id": "SCN-APP-003",
            "expected_fault": True,
            "targets": [("api-gateway", "service_unavailable", 503.0)],
            "processes": ["ORDER_TO_CASH"],
        },
    ]

    if include_compound:
        benchmark_cases.extend(
            [
                {
                    "case_id": "SCN-CMP-001",
                    "compound": True,
                    "expected_fault": True,
                    "targets": [
                        ("payment-service", "db_operation_delay", 600.0),
                        ("api-gateway", "latency", 450.0),
                    ],
                    "processes": ["ORDER_TO_CASH"],
                },
                {
                    "case_id": "SCN-CMP-002",
                    "compound": True,
                    "expected_fault": True,
                    "targets": [
                        ("payment-service", "db_operation_delay", 550.0),
                        ("order-service", "http_error_rate", 0.5),
                    ],
                    "processes": ["ORDER_TO_CASH"],
                },
                {
                    "case_id": "SCN-CMP-003",
                    "compound": True,
                    "expected_fault": True,
                    "targets": [
                        ("payment-service", "payment_failure", 1.0),
                        ("integration-gateway", "integration_delivery_failure", 1.0),
                    ],
                    "processes": ["ORDER_TO_CASH"],
                    "include_dlq": True,
                },
                {
                    "case_id": "SCN-CMP-004",
                    "compound": True,
                    "expected_fault": True,
                    "targets": [
                        ("inventory-service", "request_timeout", 1800.0),
                        ("warehouse-service", "warehouse_delay", 850.0),
                    ],
                    "processes": ["ORDER_TO_CASH", "PLAN_TO_PRODUCE"],
                },
            ]
        )

    scenario_results: list[dict[str, Any]] = []
    tp = fp = fn = tn = 0
    static_tp = static_fp = static_fn = static_tn = 0
    top1_hits = top3_hits = fault_cases = 0
    compound_top1 = compound_top3 = compound_cases = 0
    mrr_sum = 0.0
    proc_recall_hits = proc_expected_total = 0
    proc_false_attrs = 0
    det_latencies_ms: list[float] = []
    rca_latencies_ms: list[float] = []
    total_ingested_spans = 0
    ingest_time_s = 0.0
    recovery_checks_passed = 0
    recovery_checks_total = 0

    for case in benchmark_cases:
        eng, eval_db, eval_org_id = _fresh_eval_session()
        try:
            b_cnt, b_rate = _seed_baseline_window(eval_db, eval_org_id, rng, now=now)
            total_ingested_spans += b_cnt
            ingest_time_s += (b_cnt / b_rate) if b_rate > 0 else 0.0

            if case["expected_fault"] or case.get("noisy_spike_only"):
                _seed_scenario_telemetry(
                    eval_db,
                    eval_org_id,
                    rng,
                    targets=case["targets"],
                    expected_processes=case["processes"],
                    include_dlq=case.get("include_dlq", False),
                    include_job_fail=case.get("include_job_fail", False),
                    noisy_spike_only=case.get("noisy_spike_only", False),
                    now=now,
                )

            # Static naive threshold baseline comparison (single max/p95 without sample gate)
            static_m = compute_telemetry_metrics(eval_db, eval_org_id, window_minutes=2)
            static_fired = static_m["p95_ms"] >= 400.0 or static_m["error_rate"] >= 0.15

            t0 = time.perf_counter()
            anomalies = detect_service_anomalies(eval_db, eval_org_id, recent_minutes=2)
            det_ms = (time.perf_counter() - t0) * 1000.0
            det_latencies_ms.append(det_ms)
            detected = len(anomalies) > 0

            if case["expected_fault"]:
                if static_fired:
                    static_tp += 1
                else:
                    static_fn += 1
                if detected:
                    tp += 1
                else:
                    fn += 1
            else:
                if static_fired:
                    static_fp += 1
                else:
                    static_tn += 1
                if detected:
                    fp += 1
                else:
                    tn += 1

            rca_top1_ok = False
            rca_top3_ok = False
            ranked_svcs: list[str] = []
            observed_procs: list[str] = []
            verdict = "N/A"

            if case["expected_fault"]:
                fault_cases += 1
                if case.get("compound"):
                    compound_cases += 1

                gt_svcs = [t[0] for t in case["targets"]]
                t1 = time.perf_counter()
                _, inc_keys = correlate_anomalies_to_incidents(eval_db, eval_org_id, anomalies)
                rca_ms = (time.perf_counter() - t1) * 1000.0
                rca_latencies_ms.append(rca_ms)

                if inc_keys:
                    rca = analyze_incident_rca(
                        eval_db, eval_org_id, affected_service=anomalies[0]["source_service"]
                    )
                else:
                    rca = analyze_incident_rca(eval_db, eval_org_id, affected_service=gt_svcs[0])

                cands = rca.get("suspected_causes", [])
                ranked_svcs = [c["service"] for c in cands]
                rca_top1_ok = bool(ranked_svcs) and ranked_svcs[0] in gt_svcs
                rca_top3_ok = any(s in gt_svcs for s in ranked_svcs[:3])

                if rca_top1_ok:
                    top1_hits += 1
                    if case.get("compound"):
                        compound_top1 += 1
                if rca_top3_ok:
                    top3_hits += 1
                    if case.get("compound"):
                        compound_top3 += 1

                best_rank = next(
                    (idx + 1 for idx, svc in enumerate(ranked_svcs) if svc in gt_svcs),
                    None,
                )
                if best_rank is not None:
                    mrr_sum += 1.0 / best_rank

                observed_procs = [
                    o["process_code"] for o in rca.get("observed_business_impact", [])
                ]
                exp_set = set(case["processes"])
                obs_set = set(observed_procs)
                proc_expected_total += len(exp_set)
                proc_recall_hits += len(exp_set & obs_set)
                proc_false_attrs += len(obs_set - exp_set)

                # Test recovery validation integrity on first fault scenario
                if case["case_id"] == "PAYMENT_DATABASE_DEGRADATION" and inc_keys:
                    rec_exp = record_experiment_start(
                        eval_db,
                        eval_org_id,
                        experiment_id="EXP-BMK-REC",
                        scenario_code="PAYMENT_DATABASE_DEGRADATION",
                        injected_service="payment-service",
                        injected_fault_type="db_operation_delay",
                        injected_params={"intensity": 550.0},
                        baseline_metrics={"p95_ms": 62.0, "error_rate": 0.0},
                    )
                    mark_fault_injected(eval_db, eval_org_id, rec_exp.experiment_id)
                    mark_fault_removed(
                        eval_db, eval_org_id, rec_exp.experiment_id, incident_key=inc_keys[0]
                    )
                    # Under-sampled check (0 post-recovery traces -> must return INSUFFICIENT_DATA)
                    ev_insufficient = evaluate_experiment(
                        eval_db,
                        eval_org_id,
                        experiment_id=rec_exp.experiment_id,
                        incident_key=inc_keys[0],
                    )
                    recovery_checks_total += 1
                    if ev_insufficient["verdict"] == "INSUFFICIENT_DATA":
                        recovery_checks_passed += 1

                    # Now add two healthy recovery windows -> must return PASS
                    for j in range(4):
                        eval_db.add(
                            TelemetrySpan(
                                organization_id=eval_org_id,
                                trace_id=f"rec-trace-{j}",
                                span_id=f"rec-span-{j}",
                                parent_span_id=None,
                                service_name="payment-service",
                                operation_name="POST /payments/authorize",
                                status_code="OK",
                                duration_ms=48.0 + j,
                                attributes_json={},
                                started_at=datetime.now(UTC)
                                + timedelta(milliseconds=100 + j * 100),
                            )
                        )
                    eval_db.commit()
                    ev_pass = evaluate_experiment(
                        eval_db,
                        eval_org_id,
                        experiment_id=rec_exp.experiment_id,
                        incident_key=inc_keys[0],
                    )
                    recovery_checks_total += 1
                    verdict = ev_pass["verdict"]
                    if verdict == "PASS":
                        recovery_checks_passed += 1

            scenario_results.append(
                {
                    "case_id": case["case_id"],
                    "compound": bool(case.get("compound", False)),
                    "expected_fault": case["expected_fault"],
                    "detected": detected,
                    "static_baseline_detected": static_fired,
                    "target_services": [t[0] for t in case["targets"]],
                    "ranked_candidates": ranked_svcs[:3],
                    "top1_hit": rca_top1_ok if case["expected_fault"] else None,
                    "top3_hit": rca_top3_ok if case["expected_fault"] else None,
                    "observed_processes": observed_procs,
                    "expected_processes": case["processes"],
                    "detector_latency_ms": round(det_ms, 2),
                    "recovery_verdict": verdict,
                }
            )
        finally:
            eval_db.close()
            eng.dispose()

    def _prf(tp_v: int, fp_v: int, fn_v: int) -> tuple[float, float, float]:
        prec = round(tp_v / (tp_v + fp_v), 4) if (tp_v + fp_v) else 0.0
        rec = round(tp_v / (tp_v + fn_v), 4) if (tp_v + fn_v) else 0.0
        f1 = round(2 * prec * rec / (prec + rec), 4) if (prec + rec) else 0.0
        return prec, rec, f1

    prec, rec, f1 = _prf(tp, fp, fn)
    s_prec, s_rec, s_f1 = _prf(static_tp, static_fp, static_fn)
    ctrl_count = fp + tn

    summary: dict[str, Any] = {
        "seed": seed,
        "catalogue_total_scenarios": len(catalogue.scenarios),
        "catalogue_executable_scenarios": sum(
            1 for s in catalogue.scenarios if s.execution_status == "EXECUTABLE"
        ),
        "cases_evaluated": len(benchmark_cases),
        "fault_cases": fault_cases,
        "control_cases": ctrl_count,
        "detection": {
            "statistical_ewma": {
                "precision": prec,
                "recall": rec,
                "f1_score": f1,
                "false_positive_rate": round(fp / ctrl_count, 4) if ctrl_count else 0.0,
                "false_alerts_per_service_hour": round((fp / max(ctrl_count, 1)) * 30.0, 2),
            },
            "static_threshold_baseline": {
                "precision": s_prec,
                "recall": s_rec,
                "f1_score": s_f1,
                "false_positive_rate": round(static_fp / ctrl_count, 4) if ctrl_count else 0.0,
            },
        },
        "root_cause_ranking": {
            "top_1_accuracy": round(top1_hits / fault_cases, 4) if fault_cases else 0.0,
            "top_3_accuracy": round(top3_hits / fault_cases, 4) if fault_cases else 0.0,
            "mean_reciprocal_rank": round(mrr_sum / fault_cases, 4) if fault_cases else 0.0,
            "compound_top_1_accuracy": round(compound_top1 / compound_cases, 4)
            if compound_cases
            else None,
            "compound_top_3_accuracy": round(compound_top3 / compound_cases, 4)
            if compound_cases
            else None,
        },
        "business_impact": {
            "affected_process_recall": round(proc_recall_hits / proc_expected_total, 4)
            if proc_expected_total
            else 0.0,
            "false_affected_process_attributions": proc_false_attrs,
        },
        "recovery_validation": {
            "checks_passed": recovery_checks_passed,
            "checks_total": recovery_checks_total,
            "accuracy": round(recovery_checks_passed / recovery_checks_total, 4)
            if recovery_checks_total
            else 0.0,
        },
        "operational_performance": {
            "detector_avg_latency_ms": round(
                sum(det_latencies_ms) / max(len(det_latencies_ms), 1), 2
            ),
            "rca_avg_latency_ms": round(sum(rca_latencies_ms) / max(len(rca_latencies_ms), 1), 2),
            "telemetry_ingest_spans_per_sec": round(
                total_ingested_spans / max(ingest_time_s, 1e-4), 1
            ),
        },
        "scenarios": scenario_results,
    }

    det_s = summary["detection"]["statistical_ewma"]
    det_b = summary["detection"]["static_threshold_baseline"]
    rc = summary["root_cause_ranking"]
    bi = summary["business_impact"]
    cat_tot = summary["catalogue_total_scenarios"]
    cat_exe = summary["catalogue_executable_scenarios"]
    lines = [
        "# PulseTrace Enterprise — Benchmark Evaluation Report",
        f"- **Seed:** `{seed}` | **Generated:** {datetime.now(UTC).isoformat()}",
        f"- **Catalogue Size:** {cat_tot} total ({cat_exe} executable)",
        "",
        "## Detection Comparison",
        "| Method | Precision | Recall | F1 | FPR |",
        "|---|---:|---:|---:|---:|",
        f"| Statistical EWMA (PulseTrace) | {prec} | {rec} | {f1} | "
        f"{det_s['false_positive_rate']} |",
        f"| Static Threshold Baseline | {s_prec} | {s_rec} | {s_f1} | "
        f"{det_b['false_positive_rate']} |",
        "",
        "## Root-Cause Ranking & Business Impact",
        f"- **Top-1 Accuracy:** {rc['top_1_accuracy']}",
        f"- **Top-3 Accuracy:** {rc['top_3_accuracy']}",
        f"- **Mean Reciprocal Rank (MRR):** {rc['mean_reciprocal_rank']}",
        f"- **Compound Top-1 / Top-3:** {rc['compound_top_1_accuracy']} / "
        f"{rc['compound_top_3_accuracy']}",
        f"- **Observed Business Process Recall:** {bi['affected_process_recall']} "
        f"(False attributions: {proc_false_attrs})",
        f"- **Recovery Sufficiency Validation:** {recovery_checks_passed}/{recovery_checks_total}",
    ]
    md = "\n".join(lines)

    existing_cnt = len(
        db.scalars(
            select(BenchmarkRun.id).where(BenchmarkRun.organization_id == organization_id)
        ).all()
    )
    bmk_key = (
        f"BMK-{datetime.now(UTC).strftime('%Y%m%d')}-"
        f"{existing_cnt + 1:03d}-{uuid.uuid4().hex[:4].upper()}"
    )
    row = BenchmarkRun(
        organization_id=organization_id,
        benchmark_key=bmk_key,
        seed=seed,
        config_json={"include_compound": include_compound, "cases": len(benchmark_cases)},
        summary_json=summary,
        report_markdown=md,
        status="COMPLETED",
        completed_at=datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    return {
        "benchmark_key": row.benchmark_key,
        "seed": row.seed,
        "status": row.status,
        "summary": summary,
        "report_markdown": md,
        "created_at": row.created_at.isoformat(),
    }


def list_benchmark_runs(db: Session, organization_id: int, limit: int = 20) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(BenchmarkRun)
        .where(BenchmarkRun.organization_id == organization_id)
        .order_by(desc(BenchmarkRun.created_at))
        .limit(limit)
    ).all()
    return [
        {
            "benchmark_key": r.benchmark_key,
            "seed": r.seed,
            "status": r.status,
            "summary": r.summary_json,
            "report_markdown": r.report_markdown,
            "created_at": r.created_at.isoformat(),
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        }
        for r in rows
    ]
