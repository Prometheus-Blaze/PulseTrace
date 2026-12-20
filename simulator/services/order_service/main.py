"""Order Management Service (port 8102): validates orders via Inventory HTTP and tracks status."""

import httpx
from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from simulator.common.app_factory import create_simulator_app
from simulator.common.config import get_sim_settings
from simulator.common.db import SimOrder, SimOrderItem
from simulator.common.errors import ServiceError
from simulator.common.service_db import make_service_db_dependency
from simulator.common.telemetry import current_trace_ids, inject_trace_headers

get_db = make_service_db_dependency("order-service")

app, tracer = create_simulator_app(
    service_name="order-service",
    title="Northstar Order Management Service",
    description="Validates customer orders against Inventory pricing and persists order state.",
)


class OrderLineIn(BaseModel):
    sku: str = Field(min_length=2, max_length=60)
    quantity: int = Field(ge=1, le=500)


class OrderValidateIn(BaseModel):
    order_id: str = Field(min_length=2, max_length=80)
    customer_ref: str = Field(min_length=2, max_length=80)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    items: list[OrderLineIn] = Field(min_length=1, max_length=50)


class OrderStatusPatchIn(BaseModel):
    status: str = Field(pattern=r"^(VALIDATED|COMPLETED|FAILED|COMPENSATED)$")
    failure_reason: str | None = Field(default=None, max_length=500)


class OrderOut(BaseModel):
    order_id: str
    customer_ref: str
    currency: str
    total_cents: int
    status: str
    trace_id: str | None
    failure_reason: str | None


@app.post("/orders/validate", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def validate_order(payload: OrderValidateIn, db: Session = Depends(get_db)) -> OrderOut:
    settings = get_sim_settings()
    trace_id, _ = current_trace_ids()

    with tracer.start_as_current_span("order.validate_and_price") as span:
        span.set_attribute("business.order_id", payload.order_id)
        priced_lines: list[tuple[str, int, int]] = []
        total_cents = 0

        try:
            with httpx.Client(timeout=settings.http_timeout_seconds) as client:
                for line in payload.items:
                    resp = client.get(
                        f"{settings.inventory_service_url.rstrip('/')}/skus/{line.sku}",
                        headers=inject_trace_headers(),
                    )
                    if resp.status_code == 404:
                        raise ServiceError(
                            status_code=422,
                            code="UNKNOWN_SKU",
                            message=f"SKU '{line.sku}' does not exist in inventory catalog.",
                        )
                    resp.raise_for_status()
                    sku_data = resp.json()
                    unit_price = int(sku_data["unit_price_cents"])
                    priced_lines.append((line.sku, line.quantity, unit_price))
                    total_cents += unit_price * line.quantity
        except ServiceError:
            raise
        except httpx.HTTPError as exc:
            raise ServiceError(
                status_code=503,
                code="INVENTORY_UNREACHABLE",
                message="Unable to validate SKU catalog via inventory-service.",
            ) from exc

        existing = db.get(SimOrder, payload.order_id)
        if existing is not None:
            raise ServiceError(
                status_code=409,
                code="DUPLICATE_ORDER",
                message=f"Order '{payload.order_id}' already exists.",
            )

        order = SimOrder(
            order_id=payload.order_id,
            customer_ref=payload.customer_ref,
            currency=payload.currency.upper(),
            total_cents=total_cents,
            status="VALIDATED",
            trace_id=trace_id,
        )
        db.add(order)
        for sku, qty, unit_price in priced_lines:
            db.add(
                SimOrderItem(
                    order_id=payload.order_id,
                    sku=sku,
                    quantity=qty,
                    unit_price_cents=unit_price,
                )
            )
        db.commit()
        span.set_attribute("business.amount_cents", total_cents)
        return OrderOut(
            order_id=order.order_id,
            customer_ref=order.customer_ref,
            currency=order.currency,
            total_cents=order.total_cents,
            status=order.status,
            trace_id=order.trace_id,
            failure_reason=order.failure_reason,
        )


@app.patch("/orders/{order_id}/status", response_model=OrderOut)
def update_order_status(
    order_id: str, payload: OrderStatusPatchIn, db: Session = Depends(get_db)
) -> OrderOut:
    order = db.get(SimOrder, order_id)
    if order is None:
        raise ServiceError(
            status_code=404, code="ORDER_NOT_FOUND", message=f"Order '{order_id}' not found."
        )
    order.status = payload.status
    order.failure_reason = payload.failure_reason
    db.commit()
    return OrderOut(
        order_id=order.order_id,
        customer_ref=order.customer_ref,
        currency=order.currency,
        total_cents=order.total_cents,
        status=order.status,
        trace_id=order.trace_id,
        failure_reason=order.failure_reason,
    )


@app.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: str, db: Session = Depends(get_db)) -> OrderOut:
    order = db.get(SimOrder, order_id)
    if order is None:
        raise ServiceError(
            status_code=404, code="ORDER_NOT_FOUND", message=f"Order '{order_id}' not found."
        )
    return OrderOut(
        order_id=order.order_id,
        customer_ref=order.customer_ref,
        currency=order.currency,
        total_cents=order.total_cents,
        status=order.status,
        trace_id=order.trace_id,
        failure_reason=order.failure_reason,
    )
