"""Shared best-effort reporter posting business process stage events to PulseTrace backend."""

from typing import Any

import httpx

from simulator.common.config import get_sim_settings
from simulator.common.telemetry import current_trace_ids, inject_trace_headers


def report_process_stage(
    *,
    process_code: str,
    transaction_key: str,
    stage_code: str,
    ci_key: str,
    stage_status: str,
    transaction_status: str | None = None,
    duration_ms: float | None = None,
    message: str = "",
    failure_reason: str | None = None,
    extra_ids: dict[str, Any] | None = None,
) -> None:
    settings = get_sim_settings()
    if not settings.report_telemetry_to_backend or not settings.pulsetrace_api_url:
        return
    trace_id, span_id = current_trace_ids()
    body: dict[str, Any] = {
        "process_code": process_code,
        "transaction_key": transaction_key,
        "stage_code": stage_code,
        "ci_key": ci_key,
        "status": stage_status,
        "trace_id": trace_id,
        "span_id": span_id,
        "duration_ms": duration_ms,
        "message": message,
        **(extra_ids or {}),
    }
    if transaction_status is not None:
        body["transaction_status"] = transaction_status
    if failure_reason is not None:
        body["failure_reason"] = failure_reason
    try:
        with httpx.Client(timeout=2.5) as client:
            client.post(
                f"{settings.pulsetrace_api_url.rstrip('/')}/api/v1/processes/events",
                json=body,
                headers=inject_trace_headers(),
            )
    except httpx.HTTPError:
        return
