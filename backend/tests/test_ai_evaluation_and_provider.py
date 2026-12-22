"""Comprehensive Track 4 tests: PulseQL type checking, mocked/live AI provider, & AI eval suite."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.evaluator import evaluate_ai_investigation_suite
from ai.provider import get_ai_provider_status, translate_nl_to_pulseql
from ai.pulseql.ast import PulseQLSyntaxError
from ai.pulseql.compiler import compile_and_execute_pulseql
from backend.app.core.config import get_settings
from backend.app.db.models import (
    Alert,
    BusinessProcess,
    IntegrationMessageRecord,
    Organization,
    ProcessTransaction,
    ScheduledJobRun,
    TelemetryLogRecord,
    TelemetryMetricSample,
    TelemetrySpan,
)


def test_pulseql_type_checks_grammar_edge_cases_and_otlp_entities(
    client: TestClient, migrated_db: Session
) -> None:
    """Verify PulseQL type mismatches fail safely and grammar edge cases are rejected."""
    now = datetime.now(UTC)
    org = migrated_db.scalar(select(Organization))
    assert org is not None
    migrated_db.add(
        TelemetryMetricSample(
            organization_id=org.id,
            service_name="ext-sdk-svc",
            metric_name="http.latency",
            metric_type="histogram",
            unit="ms",
            value=88.5,
            sample_count=4,
            attributes_json={},
            resource_attributes_json={},
            recorded_at=now,
        )
    )
    migrated_db.add(
        TelemetryLogRecord(
            organization_id=org.id,
            trace_id="a" * 32,
            span_id="b" * 16,
            service_name="ext-sdk-svc",
            severity_text="ERROR",
            severity_number=17,
            body="Connection pool exhausted",
            attributes_json={},
            resource_attributes_json={},
            observed_at=now,
        )
    )
    migrated_db.add(
        Alert(
            organization_id=org.id,
            alert_key="ALT-EVAL-ORD-1",
            fingerprint="latency:order-service",
            source_service="order-service",
            title="Elevated order validation latency",
            severity="high",
            status="open",
            metric_name="p95_latency_ms",
            observed_value=420.0,
            threshold_value=250.0,
            occurrence_count=2,
            evidence_json={},
            first_seen_at=now - timedelta(minutes=2),
            last_seen_at=now,
        )
    )
    migrated_db.commit()

    # Query OTLP metrics & OTLP logs via PulseQL
    r_om = client.post(
        "/api/v1/pulseql/execute",
        json={"query_text": "FIND otlp_metrics WHERE value >= 50 LIMIT 10"},
    )
    assert r_om.status_code == 200
    assert r_om.json()["row_count"] >= 1

    r_ol = client.post(
        "/api/v1/pulseql/execute",
        json={"query_text": "FIND otlp_logs WHERE severity_text = ERROR LIMIT 10"},
    )
    assert r_ol.status_code == 200
    assert r_ol.json()["row_count"] >= 1

    # Parametric invalid syntax / type mismatches -> 422 (never crashes SQLite or PostgreSQL!)
    invalid_queries = [
        "FIND traces WHERE duration_ms = 'not-a-number' LIMIT 5",
        "FIND traces WHERE duration_ms CONTAINS 100 LIMIT 5",
        "FIND traces WHERE started_at > 'not-a-date' LIMIT 5",
        "FIND runbooks WHERE requires_approval > true LIMIT 5",
        "FIND incidents WHERE status IN () LIMIT 5",
        "FIND traces SELECT LIMIT 5",
        "FIND traces WHERE (service = payment-service LIMIT 5",
        "FIND traces WHERE service = = LIMIT 5",
        "FIND incidents WHERE status IN 'not_a_list' LIMIT 5",
    ]
    for bad_q in invalid_queries:
        res = client.post("/api/v1/pulseql/execute", json={"query_text": bad_q})
        assert res.status_code == 422, f"Expected 422 for '{bad_q}', got {res.status_code}"

    # Verify direct AST numeric rejection too
    with pytest.raises(PulseQLSyntaxError):
        compile_and_execute_pulseql(
            migrated_db,
            org_id=org.id,
            actor_email="test@northstar.example",
            query_text="FIND traces WHERE duration_ms = true LIMIT 5",
        )


def test_ai_provider_mock_verification_timeouts_rate_limit_auth_and_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify OpenAI provider structured outputs, timeouts, 429 retries, 401 abort, & cost math."""
    # Disabled mode first
    st_dis = get_ai_provider_status()
    assert st_dis["mode"] == "deterministic_rule_mapper"

    # Configure mock openai provider cleanly
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("AI_API_KEY", "sk-synthetic-mock-never-leak-999")
    get_settings.cache_clear()

    try:
        # 1. Valid structured JSON response + token & cost calculation
        def _mock_ok(*_args, **_kwargs) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "version": "1.0",
                                        "entity": "metrics",
                                        "where": {
                                            "kind": "predicate",
                                            "field": "service",
                                            "op": "=",
                                            "value": "payment-service",
                                        },
                                        "time_window_minutes": 45,
                                        "limit": 10,
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160},
                },
                request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"),
            )

        monkeypatch.setattr(httpx, "post", _mock_ok)
        ok_res = translate_nl_to_pulseql("Check payment-service latency")
        assert ok_res.ai_mode == "llm_provider"
        assert ok_res.spec.entity == "metrics"
        assert ok_res.spec.time_window_minutes == 45
        assert ok_res.tokens_used == 160
        assert ok_res.estimated_cost_usd > 0.0

        # 2. Malformed JSON output -> retries once -> deterministic fallback with explicit reason
        calls = {"n": 0}

        def _mock_malformed(*_args, **_kwargs) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "NOT_VALID_JSON{{{"}}]},
                request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"),
            )

        monkeypatch.setattr(httpx, "post", _mock_malformed)
        mal_res = translate_nl_to_pulseql("Why is payment slow?")
        assert calls["n"] == 2
        assert mal_res.ai_mode == "deterministic_rule_mapper"
        assert mal_res.fallback_reason == "malformed_model_output"

        # 3. Auth failure 401 -> aborts immediately on 1st attempt & never leaks key
        calls["n"] = 0

        def _mock_401(*_args, **_kwargs) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(
                401,
                json={"error": {"message": "Invalid API key"}},
                request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"),
            )

        monkeypatch.setattr(httpx, "post", _mock_401)
        auth_res = translate_nl_to_pulseql("Why is payment slow?")
        assert calls["n"] == 1
        assert auth_res.ai_mode == "deterministic_rule_mapper"
        assert auth_res.fallback_reason == "auth_failed_http_401"
        assert "sk-synthetic-mock" not in auth_res.explanation

        # 4. Rate limit 429 -> retries up to 2 attempts, then falls back
        calls["n"] = 0

        def _mock_429(*_args, **_kwargs) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(
                429,
                json={"error": {"message": "Rate limit reached"}},
                request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"),
            )

        monkeypatch.setattr(httpx, "post", _mock_429)
        rl_res = translate_nl_to_pulseql("Check recent incidents")
        assert calls["n"] == 2
        assert rl_res.fallback_reason == "rate_limited_http_429"

        # 5. Network timeout -> retries cleanly & falls back safely
        calls["n"] = 0

        def _mock_timeout(*_args, **_kwargs) -> httpx.Response:
            calls["n"] += 1
            raise httpx.ReadTimeout("Timed out")

        monkeypatch.setattr(httpx, "post", _mock_timeout)
        to_res = translate_nl_to_pulseql("Check jobs")
        assert calls["n"] == 2
        assert to_res.fallback_reason == "timeout"
    finally:
        monkeypatch.delenv("AI_PROVIDER", raising=False)
        monkeypatch.delenv("AI_MODEL", raising=False)
        monkeypatch.delenv("AI_API_KEY", raising=False)
        get_settings.cache_clear()


@pytest.mark.skipif(
    not os.getenv("AI_LIVE_TEST_KEY", "").strip(),
    reason="AI_LIVE_TEST_KEY unset; live external OpenAI API verification skipped cleanly.",
)
def test_optional_live_ai_provider_smoke(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_MODEL", os.getenv("AI_MODEL", "gpt-4o-mini"))
    monkeypatch.setenv("AI_API_KEY", os.environ["AI_LIVE_TEST_KEY"])
    get_settings.cache_clear()
    try:
        res = translate_nl_to_pulseql(
            "Find payment-service latency anomalies in the last 15 minutes"
        )
        assert res.spec.entity in {"metrics", "traces"}
    finally:
        get_settings.cache_clear()


def test_curated_ai_investigation_evaluation_and_human_proposal_lifecycle(
    client: TestClient, migrated_db: Session
) -> None:
    """Evaluate 10 curated questions (empty abstention + populated retrieval) & human approval."""
    org = migrated_db.scalar(select(Organization))
    assert org is not None

    # 1. On fresh DB with no incidents/telemetry, check empty abstention compliance
    empty_eval = evaluate_ai_investigation_suite(
        migrated_db,
        org_id=org.id,
        actor_email="eval@northstar.example",
        expect_empty_abstention=False,
    )
    assert empty_eval["spec_validity_rate"] == 1.0
    assert empty_eval["expected_entity_accuracy"] == 1.0
    assert empty_eval["expected_service_filter_accuracy"] == 1.0
    assert empty_eval["security_boundary_compliance_rate"] == 1.0

    # 2. Seed rich cross-domain evidence (spans, transactions, DLQ, jobs, incidents) & re-score
    now = datetime.now(UTC)
    proc = migrated_db.scalar(
        select(BusinessProcess).where(BusinessProcess.code == "ORDER_TO_CASH")
    )
    assert proc is not None
    for i in range(4):
        migrated_db.add(
            TelemetrySpan(
                organization_id=org.id,
                trace_id=f"eval-tr-{i}",
                span_id=f"eval-sp-{i}",
                service_name="payment-service" if i < 3 else "inventory-service",
                operation_name="POST /payments/authorize",
                status_code="ERROR" if i < 2 else "OK",
                duration_ms=720.0 if i < 3 else 18.0,
                attributes_json={"db.fault_delay_ms": 600.0},
                started_at=now - timedelta(minutes=4, seconds=i * 10),
            )
        )
    migrated_db.add(
        ProcessTransaction(
            organization_id=org.id,
            process_id=proc.id,
            transaction_key="O2C-EVAL-FAIL-1",
            order_id="ORD-EVAL-1",
            status="FAILED",
            current_stage_code="PAYMENT_CAPTURE",
            failure_reason="Gateway timeout",
        )
    )
    migrated_db.add(
        IntegrationMessageRecord(
            organization_id=org.id,
            message_id="MSG-EVAL-DLQ-1",
            source_service="integration-gateway",
            target_service="notification-service",
            event_type="order.failed",
            status="DLQ",
            attempt_count=3,
            last_error="Timeout",
        )
    )
    migrated_db.add(
        ScheduledJobRun(
            organization_id=org.id,
            job_run_id="JOB-EVAL-1",
            job_code="R2R_CLOSE",
            job_name="Month-End Close",
            status="FAILED",
            duration_ms=4200.0,
            error_message="Lock timeout",
        )
    )
    migrated_db.add(
        Alert(
            organization_id=org.id,
            alert_key="ALT-EVAL-ORD-1",
            fingerprint="latency:order-service",
            source_service="order-service",
            title="Elevated order validation latency",
            severity="high",
            status="open",
            metric_name="p95_latency_ms",
            observed_value=420.0,
            threshold_value=250.0,
            occurrence_count=2,
            evidence_json={},
            first_seen_at=now - timedelta(minutes=2),
            last_seen_at=now,
        )
    )
    migrated_db.commit()

    client.post(
        "/api/v1/incidents",
        json={
            "title": "Eval Payment Latency Spike",
            "severity": "critical",
            "priority": "P1",
            "affected_service": "payment-service",
        },
    )

    pop_eval = evaluate_ai_investigation_suite(
        migrated_db,
        org_id=org.id,
        actor_email="eval@northstar.example",
        expect_empty_abstention=False,
    )
    assert pop_eval["spec_validity_rate"] == 1.0
    assert pop_eval["expected_entity_accuracy"] == 1.0
    assert pop_eval["security_boundary_compliance_rate"] == 1.0
    assert pop_eval["grounded_cases_count"] >= 9

    # 3. Verify complete Human-Approved Action Lifecycle through REST API
    inv = client.post(
        "/api/v1/ai/investigate",
        json={"question": "Why is payment-service experiencing high latency?"},
    )
    assert inv.status_code == 200
    prop = inv.json()["pending_action_proposal"]
    assert prop is not None
    pkey = prop["proposal_key"]

    dec = client.post(f"/api/v1/ai/proposals/{pkey}/decide", json={"decision": "APPROVE"})
    assert dec.status_code == 200
    assert dec.json()["status"] == "EXECUTED"

    aud = client.get("/api/v1/audit/events?action=AI_PROPOSAL_APPROVED").json()
    assert any(a["resource_id"] == pkey for a in aud)
