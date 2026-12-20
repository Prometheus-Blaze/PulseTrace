"""Customer Portal Service (port 8107): customer storefront intake & order tracking."""

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, String, desc, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from simulator.common.app_factory import create_simulator_app
from simulator.common.config import get_sim_settings
from simulator.common.errors import ServiceError
from simulator.common.service_db import init_service_tables, make_service_db_dependency
from simulator.common.telemetry import inject_trace_headers


def _utc_now() -> datetime:
    return datetime.now(UTC)


class PortalBase(DeclarativeBase):
    """Tables owned exclusively by customer-portal."""


class SimPortalOrder(PortalBase):
    __tablename__ = "sim_portal_orders"

    portal_request_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    customer_ref: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


def init_portal_db() -> None:
    init_service_tables("customer-portal", PortalBase)


get_db = make_service_db_dependency("customer-portal")

app, tracer = create_simulator_app(
    service_name="customer-portal",
    title="Northstar Customer Portal",
    description="Customer-facing storefront submitting Order-to-Cash flows via API Gateway.",
    init_hook=init_portal_db,
)


class PortalLineIn(BaseModel):
    sku: str = Field(min_length=2, max_length=60)
    quantity: int = Field(ge=1, le=500)


class PortalOrderCreateIn(BaseModel):
    customer_ref: str = Field(min_length=2, max_length=80)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    idempotency_key: str | None = Field(default=None, max_length=120)
    items: list[PortalLineIn] = Field(min_length=1, max_length=50)


@app.post("/portal/orders", status_code=status.HTTP_201_CREATED)
def place_customer_order(
    payload: PortalOrderCreateIn, db: Session = Depends(get_db)
) -> dict[str, Any]:
    settings = get_sim_settings()
    portal_req_id = f"PRT-{uuid.uuid4().hex[:10].upper()}"
    with tracer.start_as_current_span("portal.submit_customer_order") as span:
        span.set_attribute("portal.customer_ref", payload.customer_ref)
        try:
            with httpx.Client(timeout=settings.http_timeout_seconds) as client:
                resp = client.post(
                    f"{settings.api_gateway_url.rstrip('/')}/orders",
                    json=payload.model_dump(),
                    headers=inject_trace_headers(),
                )
        except httpx.HTTPError as exc:
            raise ServiceError(
                status_code=503,
                code="API_GATEWAY_UNAVAILABLE",
                message="Customer Portal could not reach API Gateway.",
            ) from exc

        if resp.status_code >= 400:
            err_msg = resp.json().get("error", {}).get("message", "Order submission rejected.")
            raise ServiceError(
                status_code=resp.status_code,
                code="PORTAL_ORDER_REJECTED",
                message=err_msg,
            )

        data = resp.json()
        db.add(
            SimPortalOrder(
                portal_request_id=portal_req_id,
                order_id=data["order_id"],
                customer_ref=payload.customer_ref,
                status=data["status"],
                trace_id=data.get("trace_id"),
            )
        )
        db.commit()
        return {"portal_request_id": portal_req_id, **data}


@app.get("/portal/orders/{order_id}")
def track_customer_order(order_id: str) -> dict[str, Any]:
    settings = get_sim_settings()
    with httpx.Client(timeout=5.0) as client:
        ord_resp = client.get(
            f"{settings.order_service_url.rstrip('/')}/orders/{order_id}",
            headers=inject_trace_headers(),
        )
        if ord_resp.status_code == 404:
            raise ServiceError(
                status_code=404, code="ORDER_NOT_FOUND", message=f"Order '{order_id}' not found."
            )
        ord_resp.raise_for_status()
        notifications: list[dict[str, Any]] = []
        try:
            ntf_resp = client.get(
                f"{settings.notification_service_url.rstrip('/')}/notifications?business_key={order_id}",
                headers=inject_trace_headers(),
            )
            if ntf_resp.status_code == 200:
                notifications = ntf_resp.json()
        except httpx.HTTPError:
            pass
    return {"order": ord_resp.json(), "notifications": notifications}


@app.get("/portal/orders")
def list_portal_orders(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(SimPortalOrder).order_by(desc(SimPortalOrder.created_at)).limit(50)
    ).all()
    return [
        {
            "portal_request_id": r.portal_request_id,
            "order_id": r.order_id,
            "customer_ref": r.customer_ref,
            "status": r.status,
            "trace_id": r.trace_id,
        }
        for r in rows
    ]
