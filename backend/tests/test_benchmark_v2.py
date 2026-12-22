"""Benchmark v2 generalization, detection strategy comparison, and RCA ablation tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_benchmark_v2_stratified_100plus_cases_strategies_and_ablation(
    client: TestClient,
) -> None:
    """Verify >= 100 cases across dev/calibration/held_out splits & progressive ablations."""
    resp = client.post("/api/v1/benchmarks/run", json={"suite": "v2", "seed": 42})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    summary = data["summary"]

    assert summary["suite_version"] == "v2"
    assert summary["catalogue_total_scenarios"] == 68
    assert summary["catalogue_executable_scenarios"] == 29
    assert summary["cases_evaluated"] >= 100

    # Verify stratified splits exist and held_out_test maintains strong generalization
    splits = summary["splits"]
    assert {"dev", "calibration", "held_out_test"}.issubset(splits.keys())
    assert splits["held_out_test"]["cases"] >= 33
    assert splits["held_out_test"]["recall"] >= 0.85

    # Verify all 4 detection strategies reported cleanly and multi-signal suppresses outliers
    strats = summary["detection_strategies"]
    assert set(strats.keys()) == {
        "static_threshold",
        "rolling_median_mad",
        "ewma_only",
        "combined_multisignal",
    }
    print(data["report_markdown"])
    print("PERF:", summary["operational_performance"])
    assert strats["combined_multisignal"]["f1_score"] >= strats["static_threshold"]["f1_score"]
    assert (
        strats["combined_multisignal"]["false_positive_rate"]
        < strats["static_threshold"]["false_positive_rate"]
    )

    # Verify progressive RCA ablation shows empirical lift over telemetry_only
    ab = summary["rca_ablation"]
    assert set(ab.keys()) == {
        "telemetry_only",
        "plus_dependencies",
        "plus_trace_attribution",
        "full",
    }
    assert ab["full"]["top_1_accuracy"] >= ab["telemetry_only"]["top_1_accuracy"]
    assert (
        ab["full"]["process_attribution_accuracy"]
        > ab["telemetry_only"]["process_attribution_accuracy"]
    )

    # Verify distinct performance metrics & non-misleading environment disclosure
    perf = summary["operational_performance"]
    assert perf["memory_sqlite_ingest_spans_per_sec"] > 0
    assert perf["file_wal_sqlite_ingest_spans_per_sec"] > 0
    assert "do not represent multi-node PostgreSQL" in perf["environment"]["note"]
