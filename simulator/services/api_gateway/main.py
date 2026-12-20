"""Northstar API Gateway (port 8101): Order-to-Cash orchestrator over real HTTP + OTel."""

import time
import uuid
from typing import Any

import httpx
from fastapi import Depends, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from simulator.common.app_factory import create_simulator_app
from simulator.common.config import get_sim_settings
from simulator.common.db import SimGatewayIdempotency, SimGatewayOutboxEvent
from simulator.common.errors import ServiceError
from simulator.common.fault_hooks import check_fault_injection_allowed
from simulator.common.outbox import enqueue_outbox_event, flush_outbox_events
from simulator.common.service_db import make_service_db_dependency
from simulator.common.telemetry import current_trace_ids, inject_trace_headers

get_db = make_service_db_dependency("api-gateway")

app, tracer = create_simulator_app(
    service_name="api-gateway",
    title="Northstar API Gateway",
    description=(
        "Coordinates the Order-to-Cash distributed workflow across independent microservices "
        "with W3C traceparent propagation, idempotency, saga compensation, "
        "and PulseTrace reporting."
    ),
)


class OrderItemIn(BaseModel):
    sku: str = Field(min_length=2, max_length=60)
    quantity: int = Field(ge=1, le=500)


class SubmitOrderIn(BaseModel):
    customer_ref: str = Field(min_length=2, max_length=80)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    idempotency_key: str | None = Field(default=None, max_length=120)
    order_id: str | None = Field(default=None, min_length=4, max_length=80)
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
    idempotent_replay: bool = False


def _downstream_headers(request: Request | None = None) -> dict[str, str]:
    headers = inject_trace_headers()
    if request is not None and check_fault_injection_allowed().enabled:
        fault_hdr = request.headers.get("X-Sim-Fault")
        if fault_hdr:
            headers["X-Sim-Fault"] = fault_hdr
    return headers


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


def _compensate_saga(
    client: httpx.Client,
    *,
    settings: Any,
    order_id: str,
    order_created: bool,
    reservation_id: str | None,
    payment_id: str | None,
    reason: str,
) -> str:
    """Execute idempotent compensations in reverse order; return final transaction status."""
    compensated = False
    if payment_id:
        try:
            client.post(
                f"{settings.payment_service_url.rstrip('/')}/payments/{payment_id}/refund",
                headers=inject_trace_headers(),
            )
            compensated = True
        except httpx.HTTPError:
            pass
    if reservation_id:
        try:
            client.post(
                f"{settings.inventory_service_url.rstrip('/')}/reservations/{reservation_id}/release",
                headers=inject_trace_headers(),
            )
            compensated = True
        except httpx.HTTPError:
            pass
    final_status = "COMPENSATED" if compensated else "FAILED"
    if order_created:
        try:
            client.patch(
                f"{settings.order_service_url.rstrip('/')}/orders/{order_id}/status",
                json={"status": final_status, "failure_reason": reason},
                headers=inject_trace_headers(),
            )
        except httpx.HTTPError:
            pass
    return final_status


def _extract_error_message(resp: httpx.Response, default: str) -> str:
    try:
        return str(resp.json().get("error", {}).get("message", default))
    except Exception:
        return default


@app.post("/orders", response_model=SubmitOrderOut, status_code=status.HTTP_201_CREATED)
def submit_order(
    payload: SubmitOrderIn,
    request: Request,
    db: Session = Depends(get_db),
) -> SubmitOrderOut:
    settings = get_sim_settings()
    idempotency_key = payload.idempotency_key or (
        f"IDEMP-{payload.order_id}"
        if payload.order_id
        else f"IDEMP-{uuid.uuid4().hex[:12].upper()}"
    )

    existing_idem = db.get(SimGatewayIdempotency, idempotency_key)
    if existing_idem is not None:
        if existing_idem.status == "COMPLETED" and existing_idem.response_json:
            return SubmitOrderOut(**{**existing_idem.response_json, "idempotent_replay": True})
        if existing_idem.status == "IN_PROGRESS":
            raise ServiceError(
                status_code=409,
                code="DUPLICATE_ORDER_IN_FLIGHT",
                message=f"Order for idempotency key '{idempotency_key}' is already in progress.",
                details={"order_id": existing_idem.order_id},
            )
        raise ServiceError(
            status_code=409,
            code="DUPLICATE_ORDER_ALREADY_TERMINATED",
            message=(
                f"Idempotency key '{idempotency_key}' already ended in status "
                f"'{existing_idem.status}'; retries must not silently create a second transaction."
            ),
            details={"order_id": existing_idem.order_id, "status": existing_idem.status},
        )

    order_id = payload.order_id or f"ORD-{uuid.uuid4().hex[:10].upper()}"
    transaction_key = f"O2C-{order_id}"
    integration_message_id = f"MSG-{uuid.uuid4().hex[:10].upper()}"
    trace_id, _ = current_trace_ids()

    idem_row = SimGatewayIdempotency(
        idempotency_key=idempotency_key,
        order_id=order_id,
        status="IN_PROGRESS",
    )
    db.add(idem_row)
    db.commit()

    pt_url = settings.pulsetrace_api_url
    reservation_id: str | None = None
    payment_id: str | None = None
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
            # 1. Order Validation (order-service validates pricing via inventory-service HTTP)
            t0 = time.perf_counter()
            val_resp = client.post(
                f"{settings.order_service_url.rstrip('/')}/orders/validate",
                json={
                    "order_id": order_id,
                    "customer_ref": payload.customer_ref,
                    "currency": payload.currency,
                    "items": [item.model_dump() for item in payload.items],
                },
                headers=_downstream_headers(request),
            )
            val_ms = round((time.perf_counter() - t0) * 1000, 2)
            if val_resp.status_code >= 400:
                reason = _extract_error_message(val_resp, "Order validation failed.")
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
                idem_row.status = "FAILED"
                db.commit()
                raise ServiceError(
                    status_code=val_resp.status_code,
                    code="ORDER_VALIDATION_FAILED",
                    message=reason,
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
                headers=_downstream_headers(request),
            )
            res_ms = round((time.perf_counter() - t0) * 1000, 2)
            if res_resp.status_code >= 400:
                reason = _extract_error_message(res_resp, "Inventory reservation failed.")
                _compensate_saga(
                    client,
                    settings=settings,
                    order_id=order_id,
                    order_created=order_created,
                    reservation_id=None,
                    payment_id=None,
                    reason=reason,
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
                idem_row.status = "FAILED"
                db.commit()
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
                headers=_downstream_headers(request),
            )
            auth_ms = round((time.perf_counter() - t0) * 1000, 2)
            if auth_resp.status_code >= 400:
                reason = _extract_error_message(auth_resp, "Payment declined.")
                final_tx_status = _compensate_saga(
                    client,
                    settings=settings,
                    order_id=order_id,
                    order_created=order_created,
                    reservation_id=reservation_id,
                    payment_id=None,
                    reason=reason,
                )
                _emit_stage(
                    client,
                    pulsetrace_url=pt_url,
                    transaction_key=transaction_key,
                    stage_code="PAYMENT_AUTHORIZATION",
                    ci_key="payment-service",
                    stage_status="FAILED",
                    transaction_status=final_tx_status,
                    duration_ms=auth_ms,
                    message=f"{reason} Inventory reservation {reservation_id} released.",
                    failure_reason=reason,
                    extra_ids=base_ids,
                )
                idem_row.status = final_tx_status
                db.commit()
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
                headers=_downstream_headers(request),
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
                headers=_downstream_headers(request),
            )
            shp_ms = round((time.perf_counter() - t0) * 1000, 2)
            if shp_resp.status_code >= 400:
                reason = _extract_error_message(shp_resp, "Warehouse fulfilment failed.")
                final_tx_status = _compensate_saga(
                    client,
                    settings=settings,
                    order_id=order_id,
                    order_created=order_created,
                    reservation_id=reservation_id,
                    payment_id=payment_id,
                    reason=reason,
                )
                _emit_stage(
                    client,
                    pulsetrace_url=pt_url,
                    transaction_key=transaction_key,
                    stage_code="WAREHOUSE_FULFILMENT",
                    ci_key="warehouse-service",
                    stage_status="FAILED",
                    transaction_status=final_tx_status,
                    duration_ms=shp_ms,
                    message=f"{reason} Payment {payment_id} refunded & stock released.",
                    failure_reason=reason,
                    extra_ids=base_ids,
                )
                idem_row.status = final_tx_status
                db.commit()
                raise ServiceError(
                    status_code=shp_resp.status_code,
                    code="WAREHOUSE_FULFILMENT_FAILED",
                    message=reason,
                )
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
                headers=_downstream_headers(request),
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

            client.patch(
                f"{settings.order_service_url.rstrip('/')}/orders/{order_id}/status",
                json={"status": "COMPLETED"},
                headers=inject_trace_headers(),
            )

            out = SubmitOrderOut(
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
            idem_row.status = "COMPLETED"
            idem_row.response_json = out.model_dump()
            enqueue_outbox_event(
                db,
                SimGatewayOutboxEvent,
                event_type="order.completed",
                business_key=order_id,
                correlation_id=integration_message_id,
                message_id=integration_message_id,
                payload={
                    "order_id": order_id,
                    "invoice_id": invoice_id,
                    "shipment_id": shipment_id,
                    "amount_cents": amount_cents,
                    "currency": payload.currency.upper(),
                    "customer_ref": payload.customer_ref,
                    "recipient": payload.customer_ref,
                    "summary": (
                        f"Order {order_id} completed (invoice {invoice_id}, "
                        f"shipment {shipment_id})."
                    ),
                },
            )
            db.commit()
            flush_outbox_events(
                db,
                SimGatewayOutboxEvent,
                integration_gateway_url=settings.integration_gateway_url,
                source_service="api-gateway",
            )
            return out
        except ServiceError:
            raise
        except httpx.HTTPError as exc:
            reason = f"{type(exc).__name__}: {exc}"
            final_tx_status = _compensate_saga(
                client,
                settings=settings,
                order_id=order_id,
                order_created=order_created,
                reservation_id=reservation_id,
                payment_id=payment_id,
                reason=reason,
            )
            _emit_stage(
                client,
                pulsetrace_url=pt_url,
                transaction_key=transaction_key,
                stage_code="DOWNSTREAM_CALL",
                ci_key="api-gateway",
                stage_status="FAILED",
                transaction_status=final_tx_status,
                message=f"Downstream service communication error ({type(exc).__name__}).",
                failure_reason=reason,
                extra_ids=base_ids,
            )
            idem_row.status = final_tx_status
            enqueue_outbox_event(
                db,
                SimGatewayOutboxEvent,
                event_type="order.compensated",
                business_key=order_id,
                correlation_id=integration_message_id,
                message_id=f"{integration_message_id}-COMP",
                payload={
                    "order_id": order_id,
                    "status": final_tx_status,
                    "reason": reason,
                    "customer_ref": payload.customer_ref,
                    "recipient": payload.customer_ref,
                    "summary": f"Order {order_id} {final_tx_status.lower()}: {reason}",
                },
            )
            db.commit()
            flush_outbox_events(
                db,
                SimGatewayOutboxEvent,
                integration_gateway_url=settings.integration_gateway_url,
                source_service="api-gateway",
            )
            status_out = 504 if isinstance(exc, httpx.TimeoutException) else 503
            raise ServiceError(
                status_code=status_out,
                code="DOWNSTREAM_TIMEOUT" if status_out == 504 else "DOWNSTREAM_UNAVAILABLE",
                message="Downstream enterprise service failed or timed out; saga compensated.",
            ) from exc


@app.post("/outbox/flush")
def flush_gateway_outbox(db: Session = Depends(get_db)) -> dict[str, int]:
    settings = get_sim_settings()
    return flush_outbox_events(
        db,
        SimGatewayOutboxEvent,
        integration_gateway_url=settings.integration_gateway_url,
        source_service="api-gateway",
    )
