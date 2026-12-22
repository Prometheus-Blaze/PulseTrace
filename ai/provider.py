"""Backend-only AI provider abstraction + explicit deterministic non-LLM fallback mapper."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from ai.pulseql.ast import FilterPredicate, PulseQLQuerySpec
from backend.app.core.config import get_settings
from backend.app.core.self_telemetry import get_self_telemetry


@dataclass(frozen=True)
class NLTranslationResult:
    spec: PulseQLQuerySpec
    provider: str
    model_used: str
    ai_mode: str  # "llm_provider" | "deterministic_rule_mapper"
    tokens_used: int
    estimated_cost_usd: float
    explanation: str
    fallback_reason: str | None = None
    attempts: int = 1


_KNOWN_SERVICES = [
    "api-gateway",
    "order-service",
    "inventory-service",
    "payment-service",
    "warehouse-service",
    "finance-service",
    "customer-portal",
    "procurement-service",
    "integration-gateway",
    "notification-service",
    "job-scheduler",
    "analytics-service",
    "manufacturing-service",
]


def _extract_service_mention(question: str) -> str | None:
    low = question.lower()
    for svc in _KNOWN_SERVICES:
        if svc in low or svc.replace("-", " ") in low:
            return svc
    if "payment" in low:
        return "payment-service"
    if "inventory" in low or "stock" in low:
        return "inventory-service"
    if "warehouse" in low or "shipment" in low:
        return "warehouse-service"
    if "finance" in low or "ledger" in low:
        return "finance-service"
    if "order" in low:
        return "order-service"
    if "integration" in low or "dlq" in low or "queue" in low:
        return "integration-gateway"
    if "job" in low or "cron" in low:
        return "job-scheduler"
    return None


def _extract_minutes(question: str) -> int:
    m = re.search(r"last\s+(\d+)\s+(min|minute|minutes|hour|hours|day|days)", question.lower())
    if not m:
        return 60
    qty = int(m.group(1))
    unit = m.group(2)
    if unit.startswith("hour"):
        return min(qty * 60, 10080)
    if unit.startswith("day"):
        return min(qty * 1440, 10080)
    return min(max(qty, 1), 10080)


class DeterministicRuleMapper:
    """Explicit non-LLM deterministic keyword mapper used when no external LLM key is configured."""

    def translate(self, question: str) -> NLTranslationResult:
        low = question.lower()
        svc = _extract_service_mention(question)
        window = _extract_minutes(question)

        where_pred: FilterPredicate | None = None
        entity = "incidents"
        order_by = "created_at"

        if any(w in low for w in ("latency", "slow", "p95", "anomal", "throughput", "error rate")):
            entity = "metrics"
            order_by = "p95_latency_ms"
            if svc:
                where_pred = FilterPredicate(field="service", op="=", value=svc)
        elif any(w in low for w in ("deploy", "change", "release", "rollback")):
            entity = "changes"
            order_by = "updated_at"
            if svc:
                where_pred = FilterPredicate(field="service", op="=", value=svc)
        elif any(w in low for w in ("integration", "dlq", "queue", "message", "webhook")):
            entity = "integrations"
            order_by = "updated_at"
        elif any(w in low for w in ("job", "cron", "batch", "schedule")):
            entity = "jobs"
            order_by = "started_at"
        elif any(w in low for w in ("alert", "inbox")):
            entity = "alerts"
            order_by = "last_seen_at"
            if svc:
                where_pred = FilterPredicate(field="service", op="=", value=svc)
        elif any(w in low for w in ("trace", "span", "waterfall")):
            entity = "traces"
            order_by = "started_at"
            if svc:
                where_pred = FilterPredicate(field="service", op="=", value=svc)
        elif any(w in low for w in ("problem", "recurring", "known error")):
            entity = "problems"
            order_by = "updated_at"
        elif any(w in low for w in ("incident", "outage")):
            entity = "incidents"
            if svc:
                where_pred = FilterPredicate(field="service", op="=", value=svc)
        elif any(
            w in low
            for w in ("transaction", "purchase order", "invoice", "order-to-cash", "procure-to-pay")
        ):
            entity = "transactions"
            order_by = "started_at"
        elif svc:
            entity = "incidents"
            where_pred = FilterPredicate(field="service", op="=", value=svc)

        spec = PulseQLQuerySpec(
            entity=entity,
            where=where_pred,
            time_window_minutes=window,
            order_by=order_by,
            order_dir="DESC",
            limit=20,
        )
        return NLTranslationResult(
            spec=spec,
            provider="disabled",
            model_used="none",
            ai_mode="deterministic_rule_mapper",
            tokens_used=0,
            estimated_cost_usd=0.0,
            explanation=(
                "AI_PROVIDER is disabled or lacks an API key; mapped using explicit "
                "deterministic non-LLM keyword rules into a validated PulseQL AST."
            ),
        )


def get_ai_provider_status() -> dict[str, Any]:
    s = get_settings()
    configured = s.ai_provider != "disabled" and bool(s.ai_api_key.strip())
    return {
        "ai_provider": s.ai_provider,
        "ai_model": s.ai_model or ("none" if not configured else s.ai_model),
        "external_llm_configured": configured,
        "mode": "llm_provider" if configured else "deterministic_rule_mapper",
        "max_expression_depth": s.pulseql_max_expression_depth,
        "max_rows": s.pulseql_max_rows,
        "query_timeout_seconds": s.pulseql_query_timeout_seconds,
    }


def translate_nl_to_pulseql(question: str) -> NLTranslationResult:
    """Translate natural language into PulseQLQuerySpec (server LLM or non-LLM fallback)."""
    s = get_settings()
    if s.ai_provider == "disabled" or not s.ai_api_key.strip():
        return DeterministicRuleMapper().translate(question)

    system_prompt = (
        "Convert the user query into strict JSON matching PulseQLQuerySpec v1.0 with fields: "
        "version ('1.0'), entity (services|incidents|alerts|traces|logs|metrics|processes|"
        "transactions|changes|jobs|integrations|problems|runbooks|otlp_metrics|otlp_logs), "
        "time_window_minutes (1..10080), where, order_by, order_dir (ASC|DESC), limit (<=500). "
        "Output JSON only."
    )

    fallback_reason = "unsupported_provider"
    attempts_made = 0
    if s.ai_provider in {"openai", "openai_compatible"}:
        endpoint = s.ai_base_url or "https://api.openai.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {s.ai_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": s.ai_model or "gpt-4o-mini",
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question},
            ],
            "max_tokens": 500,
            "temperature": 0.0,
        }
        for attempt in range(1, 3):
            attempts_made = attempt
            try:
                resp = httpx.post(
                    endpoint,
                    headers=headers,
                    json=body,
                    timeout=s.ai_timeout_seconds,
                )
                if resp.status_code in {401, 403}:
                    fallback_reason = f"auth_failed_http_{resp.status_code}"
                    break
                if resp.status_code == 429:
                    fallback_reason = "rate_limited_http_429"
                    continue
                if resp.status_code >= 500:
                    fallback_reason = f"upstream_http_{resp.status_code}"
                    continue
                resp.raise_for_status()
                payload = resp.json()
                raw_json = payload["choices"][0]["message"]["content"]
                spec = PulseQLQuerySpec.model_validate(json.loads(raw_json))
                usage = payload.get("usage", {})
                prompt_toks = int(usage.get("prompt_tokens", 0))
                comp_toks = int(usage.get("completion_tokens", 0))
                tokens = int(usage.get("total_tokens", prompt_toks + comp_toks))
                est_cost = round(prompt_toks * 0.0000015 + comp_toks * 0.000006, 6)
                if est_cost == 0.0 and tokens > 0:
                    est_cost = round(tokens * 0.000002, 6)
                get_self_telemetry().record_ai_call(failed=False)
                return NLTranslationResult(
                    spec=spec,
                    provider=s.ai_provider,
                    model_used=s.ai_model or "gpt-4o-mini",
                    ai_mode="llm_provider",
                    tokens_used=tokens,
                    estimated_cost_usd=est_cost,
                    explanation=(
                        f"Translated via '{s.ai_provider}' (attempt {attempt}) "
                        "and validated cleanly via PulseQL."
                    ),
                    fallback_reason=None,
                    attempts=attempt,
                )
            except httpx.TimeoutException:
                fallback_reason = "timeout"
                continue
            except httpx.HTTPStatusError as exc:
                fallback_reason = f"http_status_{exc.response.status_code}"
                break
            except httpx.HTTPError:
                fallback_reason = "network_error"
                continue
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                fallback_reason = "malformed_model_output"
                continue

    get_self_telemetry().record_ai_call(failed=True)
    fallback = DeterministicRuleMapper().translate(question)
    return NLTranslationResult(
        spec=fallback.spec,
        provider=s.ai_provider,
        model_used=s.ai_model or "none",
        ai_mode="deterministic_rule_mapper",
        tokens_used=0,
        estimated_cost_usd=0.0,
        explanation=(
            f"External provider '{s.ai_provider}' fell back ({fallback_reason}) after "
            f"{attempts_made} attempt(s); mapped deterministically into validated PulseQL."
        ),
        fallback_reason=fallback_reason,
        attempts=attempts_made,
    )
