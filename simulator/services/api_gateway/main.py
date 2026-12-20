"""Northstar API Gateway (port 8101): Order-to-Cash orchestrator over real HTTP + OTel."""

import time
import uuid
from typing import Any

import httpx
from fastapi import status
from pydantic import BaseModel, Field

from simulator.common.app_factory import create_simulator_app
from simulator.common.config import get_sim_settings
from simulator.common.errors import ServiceError
from simulator.common.telemetry import current_trace_ids, inject_trace_headers

app, tracer = create_simulator_app(
    service_name="api-gateway",
    title="Northstar API Gateway",
    description=(
        "Coordinates the Order-to-Cash distributed workflow across independent microservices "
        "with W3C traceparent propagation, compensation on failure, and PulseTrace reporting."
    ),
)


class OrderItemIn(BaseModel):
    sku: str = Field(min_length=2, max_length=60)
    quantity: int = Field(ge=1, le=500)


class SubmitOrderIn(BaseModel):
    customer_ref: str = Field(min_length=2, max_length=80)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    idempotency_key: str | None = Field(default=None, max_length=120)
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)


class SubmitOrderOut(BaseModel):
    transaction_key: str
    order_id: str
    reservation_id: str
    payment_id: str
    shipment_id: str
    invoice_id: str
    journal_entry_id: str
    integration_message_id: str
    amount_cents: int
    currency: str
    status: str
    trace_id: str | None


def _emit_stage(
    client: httpx.Client,
    *,
    pulsetrace_url: str,
    process_code: str = "ORDER_TO_CASH",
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
    if not get_sim_settings().report_telemetry_to_backend or not pulsetrace_url:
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
        client.post(
            f"{pulsetrace_url.rstrip('/')}/api/v1/processes/events",
            json=body,
            headers=inject_trace_headers(),
            timeout=3.0,
        )
    except httpx.HTTPError:
        return


@app.post("/orders", response_model=SubmitOrderOut, status_code=status.HTTP_201_CREATED)
def submit_order(payload: SubmitOrderIn) -> SubmitOrderOut:
    settings = get_sim_settings()
    order_id = f"ORD-{uuid.uuid4().hex[:10].upper()}"
    transaction_key = f"O2C-{order_id}"
    integration_message_id = f"MSG-{uuid.uuid4().hex[:10].upper()}"
    idempotency_key = payload.idempotency_key or f"IDEMP-{order_id}"
    trace_id, _ = current_trace_ids()

    pt_url = settings.pulsetrace_api_url
    reservation_id: str | None = None
    order_created = False
    base_ids: dict[str, Any] = {
        "order_id": order_id,
        "integration_message_id": integration_message_id,
        "customer_ref": payload.customer_ref,
        "currency": payload.currency.upper(),
    }

    with httpx.Client(timeout=settings.http_timeout_seconds) as client:
        _emit_stage(
            client,
            pulsetrace_url=pt_url,
            transaction_key=transaction_key,
            stage_code="CUSTOMER_ORDER",
            ci_key="api-gateway",
            stage_status="SUCCEEDED",
            transaction_status="IN_PROGRESS",
            message=f"Received order from {payload.customer_ref}.",
            extra_ids=base_ids,
        )

        try:
            # 1. Order Validation (order-service also calls inventory-service over HTTP)
            t0 = time.perf_counter()
            val_resp = client.post(
                f"{settings.order_service_url.rstrip('/')}/orders/validate",
                json={
                    "order_id": order_id,
                    "customer_ref": payload.customer_ref,
                    "currency": payload.currency,
                    "items": [item.model_dump() for item in payload.items],
                },
                headers=inject_trace_headers(),
            )
            val_ms = round((time.perf_counter() - t0) * 1000, 2)
            if val_resp.status_code >= 400:
                reason = val_resp.json().get("error", {}).get("message", "Order validation failed.")
                _emit_stage(
                    client,
                    pulsetrace_url=pt_url,
                    transaction_key=transaction_key,
                    stage_code="ORDER_VALIDATION",
                    ci_key="order-service",
                    stage_status="FAILED",
                    transaction_status="FAILED",
                    duration_ms=val_ms,
                    message=reason,
                    failure_reason=reason,
                    extra_ids=base_ids,
                )
                raise ServiceError(
                    status_code=val_resp.status_code, code="ORDER_VALIDATION_FAILED", message=reason
                )
            order_data = val_resp.json()
            order_created = True
            amount_cents = int(order_data["total_cents"])
            base_ids["amount_cents"] = amount_cents
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="ORDER_VALIDATION",
                ci_key="order-service",
                stage_status="SUCCEEDED",
                duration_ms=val_ms,
                message=f"Validated total {amount_cents} {payload.currency.upper()}.",
                extra_ids=base_ids,
            )

            # 2. Inventory Reservation (atomic stock hold)
            t0 = time.perf_counter()
            res_resp = client.post(
                f"{settings.inventory_service_url.rstrip('/')}/reservations",
                json={
                    "order_id": order_id,
                    "items": [item.model_dump() for item in payload.items],
                },
                headers=inject_trace_headers(),
            )
            res_ms = round((time.perf_counter() - t0) * 1000, 2)
            if res_resp.status_code >= 400:
                reason = (
                    res_resp.json().get("error", {}).get("message", "Inventory reservation failed.")
                )
                _emit_stage(
                    client,
                    pulsetrace_url=pt_url,
                    transaction_key=transaction_key,
                    stage_code="INVENTORY_RESERVATION",
                    ci_key="inventory-service",
                    stage_status="FAILED",
                    transaction_status="FAILED",
                    duration_ms=res_ms,
                    message=reason,
                    failure_reason=reason,
                    extra_ids=base_ids,
                )
                client.patch(
                    f"{settings.order_service_url.rstrip('/')}/orders/{order_id}/status",
                    json={"status": "FAILED", "failure_reason": reason},
                    headers=inject_trace_headers(),
                )
                raise ServiceError(
                    status_code=res_resp.status_code,
                    code="INVENTORY_RESERVATION_FAILED",
                    message=reason,
                )
            res_data = res_resp.json()
            reservation_id = res_data["reservation_id"]
            warehouse_zone = res_data["warehouse_zone"]
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="INVENTORY_RESERVATION",
                ci_key="inventory-service",
                stage_status="SUCCEEDED",
                duration_ms=res_ms,
                message=f"Reserved {reservation_id} in {warehouse_zone}.",
                extra_ids=base_ids,
            )

            # 3. Payment Authorization (idempotent)
            t0 = time.perf_counter()
            auth_resp = client.post(
                f"{settings.payment_service_url.rstrip('/')}/payments/authorize",
                json={
                    "order_id": order_id,
                    "customer_ref": payload.customer_ref,
                    "idempotency_key": idempotency_key,
                    "amount_cents": amount_cents,
                    "currency": payload.currency,
                },
                headers=inject_trace_headers(),
            )
            auth_ms = round((time.perf_counter() - t0) * 1000, 2)
            if auth_resp.status_code >= 400:
                reason = auth_resp.json().get("error", {}).get("message", "Payment declined.")
                # Compensate: release inventory reservation on payment failure
                client.post(
                    f"{settings.inventory_service_url.rstrip('/')}/reservations/{reservation_id}/release",
                    headers=inject_trace_headers(),
                )
                client.patch(
                    f"{settings.order_service_url.rstrip('/')}/orders/{order_id}/status",
                    json={"status": "COMPENSATED", "failure_reason": reason},
                    headers=inject_trace_headers(),
                )
                _emit_stage(
                    client,
                    pulsetrace_url=pt_url,
                    transaction_key=transaction_key,
                    stage_code="PAYMENT_AUTHORIZATION",
                    ci_key="payment-service",
                    stage_status="FAILED",
                    transaction_status="COMPENSATED",
                    duration_ms=auth_ms,
                    message=f"{reason} Inventory reservation {reservation_id} released.",
                    failure_reason=reason,
                    extra_ids=base_ids,
                )
                raise ServiceError(
                    status_code=auth_resp.status_code, code="PAYMENT_FAILED", message=reason
                )
            payment_id = auth_resp.json()["payment_id"]
            base_ids["payment_id"] = payment_id
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="PAYMENT_AUTHORIZATION",
                ci_key="payment-service",
                stage_status="SUCCEEDED",
                duration_ms=auth_ms,
                message=f"Authorized {payment_id}.",
                extra_ids=base_ids,
            )

            # 4. Payment Capture
            t0 = time.perf_counter()
            cap_resp = client.post(
                f"{settings.payment_service_url.rstrip('/')}/payments/{payment_id}/capture",
                headers=inject_trace_headers(),
            )
            cap_ms = round((time.perf_counter() - t0) * 1000, 2)
            cap_resp.raise_for_status()
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="PAYMENT_CAPTURE",
                ci_key="payment-service",
                stage_status="SUCCEEDED",
                duration_ms=cap_ms,
                message=f"Captured {payment_id}.",
                extra_ids=base_ids,
            )

            # 5. Warehouse Fulfilment & Shipment
            t0 = time.perf_counter()
            shp_resp = client.post(
                f"{settings.warehouse_service_url.rstrip('/')}/shipments",
                json={
                    "order_id": order_id,
                    "reservation_id": reservation_id,
                    "warehouse_zone": warehouse_zone,
                },
                headers=inject_trace_headers(),
            )
            shp_ms = round((time.perf_counter() - t0) * 1000, 2)
            shp_resp.raise_for_status()
            shp_data = shp_resp.json()
            shipment_id = shp_data["shipment_id"]
            base_ids["shipment_id"] = shipment_id
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="WAREHOUSE_FULFILMENT",
                ci_key="warehouse-service",
                stage_status="SUCCEEDED",
                duration_ms=shp_ms,
                message=f"Fulfilled in {warehouse_zone}.",
                extra_ids=base_ids,
            )
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="SHIPMENT",
                ci_key="warehouse-service",
                stage_status="SUCCEEDED",
                duration_ms=0.0,
                message=f"Dispatched {shipment_id} via {shp_data['carrier']}.",
                extra_ids=base_ids,
            )

            # 6. Finance Invoice Generation & Accounting Reconciliation
            t0 = time.perf_counter()
            inv_resp = client.post(
                f"{settings.finance_service_url.rstrip('/')}/invoices",
                json={
                    "order_id": order_id,
                    "payment_id": payment_id,
                    "amount_cents": amount_cents,
                    "currency": payload.currency,
                },
                headers=inject_trace_headers(),
            )
            inv_ms = round((time.perf_counter() - t0) * 1000, 2)
            inv_resp.raise_for_status()
            inv_data = inv_resp.json()
            invoice_id = inv_data["invoice_id"]
            journal_entry_id = inv_data["journal_entry_id"]
            base_ids["invoice_id"] = invoice_id
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="INVOICE_GENERATION",
                ci_key="finance-service",
                stage_status="SUCCEEDED",
                duration_ms=inv_ms,
                message=f"Issued {invoice_id}.",
                extra_ids=base_ids,
            )
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="ACCOUNTING_RECONCILIATION",
                ci_key="finance-service",
                stage_status="SUCCEEDED",
                transaction_status="COMPLETED",
                duration_ms=0.0,
                message=f"Reconciled journal entry {journal_entry_id}.",
                extra_ids=base_ids,
            )

            # Mark order complete
            client.patch(
                f"{settings.order_service_url.rstrip('/')}/orders/{order_id}/status",
                json={"status": "COMPLETED"},
                headers=inject_trace_headers(),
            )

            return SubmitOrderOut(
                transaction_key=transaction_key,
                order_id=order_id,
                reservation_id=reservation_id,
                payment_id=payment_id,
                shipment_id=shipment_id,
                invoice_id=invoice_id,
                journal_entry_id=journal_entry_id,
                integration_message_id=integration_message_id,
                amount_cents=amount_cents,
                currency=payload.currency.upper(),
                status="COMPLETED",
                trace_id=trace_id,
            )
        except ServiceError:
            raise
        except httpx.HTTPError as exc:
            if reservation_id:
                try:
                    client.post(
                        f"{settings.inventory_service_url.rstrip('/')}/reservations/{reservation_id}/release",
                        headers=inject_trace_headers(),
                    )
                except httpx.HTTPError:
                    pass
            if order_created:
                try:
                    client.patch(
                        f"{settings.order_service_url.rstrip('/')}/orders/{order_id}/status",
                        json={"status": "FAILED", "failure_reason": str(exc)},
                        headers=inject_trace_headers(),
                    )
                except httpx.HTTPError:
                    pass
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="DOWNSTREAM_CALL",
                ci_key="api-gateway",
                stage_status="FAILED",
                transaction_status="FAILED",
                message="Downstream service communication error.",
                failure_reason=str(exc),
                extra_ids=base_ids,
            )
            raise ServiceError(
                status_code=503,
                code="DOWNSTREAM_UNAVAILABLE",
                message="One or more downstream enterprise services were unavailable.",
            ) from exc
