"""Version 1.0 tests: HttpOnly cookies, CSRF, Redis limiter, audit export, health & Bench v3."""

from __future__ import annotations

import hashlib
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.rate_limiter import (
    RedisSlidingWindowLimiter,
    get_rate_limiter,
    set_rate_limiter_for_tests,
)
from backend.app.core.self_telemetry import get_self_telemetry
from backend.app.db.models import Organization, TelemetrySpan
from backend.app.main import app
from evaluation.benchmark_v3 import run_benchmark_v3_suite, wilson_ci_95
from evaluation.catalogue import load_scenario_catalogue


class _FakePipeline:
    def __init__(self, store: dict[str, list[tuple[str, float]]]) -> None:
        self._store = store
        self._ops: list[tuple] = []

    def zremrangebyscore(self, key: str, _min: float, max_score: float) -> _FakePipeline:
        self._ops.append(("zrem", key, max_score))
        return self

    def zcard(self, key: str) -> _FakePipeline:
        self._ops.append(("zcard", key))
        return self

    def zadd(self, key: str, mapping: dict[str, float]) -> _FakePipeline:
        self._ops.append(("zadd", key, mapping))
        return self

    def expire(self, _key: str, _ttl: int) -> _FakePipeline:
        self._ops.append(("expire",))
        return self

    def execute(self) -> list:
        out = []
        for op in self._ops:
            if op[0] == "zrem":
                _, key, max_score = op
                kept = [item for item in self._store.get(key, []) if item[1] > max_score]
                self._store[key] = kept
                out.append(0)
            elif op[0] == "zcard":
                out.append(len(self._store.get(op[1], [])))
            elif op[0] == "zadd":
                _, key, mapping = op
                lst = self._store.setdefault(key, [])
                for member, score in mapping.items():
                    lst.append((member, score))
                out.append(1)
            else:
                out.append(True)
        self._ops.clear()
        return out


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, list[tuple[str, float]]] = {}

    def pipeline(self, transaction: bool = True) -> _FakePipeline:  # noqa: ARG002
        return _FakePipeline(self.store)

    def delete(self, *keys: str) -> None:
        for k in keys:
            self.store.pop(k, None)

    def scan_iter(self, prefix: str) -> list[str]:
        pat = prefix.rstrip("*")
        return [k for k in list(self.store.keys()) if k.startswith(pat)]


def test_httponly_cookie_csrf_origin_and_audit_export(anon_client: TestClient) -> None:
    r = anon_client.post(
        "/api/v1/auth/bootstrap",
        json={"email_synthetic": "admin@northstar.example", "password": "V1-Test-Password-947!"},
    )
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["csrf_token"]
    assert "pt_session" in anon_client.cookies
    assert "pt_csrf" in anon_client.cookies

    # GET works via HttpOnly cookie without Authorization header
    me = anon_client.get("/api/v1/auth/me")
    assert me.status_code == 200

    # Cookie-authenticated mutation without X-CSRF-Token must be rejected (403)
    bad_csrf = anon_client.post(
        "/api/v1/platform/self-check", json={"simulate_worker_warning": False}
    )
    assert bad_csrf.status_code == 403

    # Evil Origin header must be rejected (403)
    bad_origin = anon_client.post(
        "/api/v1/platform/self-check",
        json={"simulate_worker_warning": False},
        headers={"X-CSRF-Token": res["csrf_token"], "Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    # Valid CSRF token succeeds
    ok = anon_client.post(
        "/api/v1/platform/self-check",
        json={"simulate_worker_warning": True},
        headers={"X-CSRF-Token": res["csrf_token"]},
    )
    assert ok.status_code == 200

    # Audit NDJSON export returns verified chain & accurate SHA-256 payload digest
    exp = anon_client.get("/api/v1/audit/export")
    assert exp.status_code == 200
    assert exp.headers["content-type"].startswith("application/x-ndjson")
    assert exp.headers["X-Audit-Chain-Verified"] == "true"
    expected_sha = hashlib.sha256(exp.content).hexdigest()
    assert exp.headers["X-Audit-Payload-SHA256"] == expected_sha
    lines = [line for line in exp.text.splitlines() if line.strip()]
    assert len(lines) == int(exp.headers["X-Audit-Exported-Count"])
    parsed_first = json.loads(lines[0])
    assert "event_hash" in parsed_first


def test_platform_health_isolation_from_northstar_spans(
    client: TestClient, migrated_db: Session
) -> None:
    before_spans = len(migrated_db.query(TelemetrySpan).all())

    ph = client.get("/api/v1/platform/health")
    assert ph.status_code == 200, ph.text
    body = ph.json()
    assert body["version"] == "1.0.0"
    assert body["telemetry_isolation"]["pulsetrace_internal"]["contaminates_northstar_rca"] is False
    assert body["telemetry_isolation"]["northstar_enterprise"]["used_for_anomaly_rca"] is True
    assert get_self_telemetry().snapshot()["api"]["total_requests"] >= 1

    after_spans = len(migrated_db.query(TelemetrySpan).all())
    assert after_spans == before_spans


def test_redis_sliding_window_limiter_and_strict_prod_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeRedis()
    limiter = RedisSlidingWindowLimiter("redis://fake:6379/0", client=fake)
    assert limiter.hit("pulseql:1:1", limit=2, window_seconds=60) == (False, 0)
    assert limiter.hit("pulseql:1:1", limit=2, window_seconds=60) == (False, 0)
    assert limiter.hit("pulseql:1:1", limit=2, window_seconds=60) == (True, 60)
    limiter.clear("pulseql:1:1")
    assert limiter.is_limited("pulseql:1:1", limit=2, window_seconds=60) is False

    # Strict production mode refuses silent in-memory fallback when REDIS_URL is absent
    set_rate_limiter_for_tests(None)
    monkeypatch.setenv("PULSETRACE_ENV", "production")
    monkeypatch.setenv("ALLOW_IN_MEMORY_RATE_LIMIT", "false")
    monkeypatch.setenv("REDIS_URL", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="REDIS_URL"):
            get_rate_limiter()
    finally:
        get_settings.cache_clear()
        set_rate_limiter_for_tests(None)


def test_expanded_catalogue_and_benchmark_v3_reproducibility(migrated_db: Session) -> None:
    load_scenario_catalogue.cache_clear()
    cat = load_scenario_catalogue()
    assert len(cat.scenarios) >= 60
    exec_count = sum(1 for s in cat.scenarios if s.execution_status == "EXECUTABLE")
    assert exec_count >= 45, f"Expected >= 45 executable scenarios, got {exec_count}"

    low, high = wilson_ci_95(9, 10)
    assert 0.5 < low < 0.9 < high <= 1.0

    org = migrated_db.query(Organization).first()
    assert org is not None
    r1 = run_benchmark_v3_suite(migrated_db, org.id, seed=42)
    s = r1["summary"]
    assert s["suite_version"] == "v3"
    assert s["catalogue_executable_scenarios"] >= 45
    assert "reconciliation_v2" in s
    assert "param_generalisation" in s["splits"]
    assert "scenario_generalisation" in s["splits"]
    assert len(s["rca_ablation_v3"]) == 8
    assert "perturbed_cmdb_graph" in s["rca_ablation_v3"]
    assert "reproducibility_manifest" in s
    assert "confusion_matrix" in s["detection_strategies"]["combined_multisignal"]
    assert "precision_ci95" in s["detection_strategies"]["combined_multisignal"]


def test_app_version_is_v1() -> None:
    assert app.version == "1.0.0"
