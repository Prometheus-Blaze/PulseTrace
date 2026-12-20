"""Payment Service (port 8104): idempotent synthetic authorization and capture."""

import uuid

from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from simulator.common.app_factory import create_simulator_app
from simulator.common.db import SimPayment, get_sim_db
from simulator.common.errors import ServiceError

app, tracer = create_simulator_app(
    service_name="payment-service",
    title="Northstar Payment Service",
    description=(
        "Simulated payment authorization and capture using idempotency keys (no real cards)."
    ),
)

MAX_AUTO_APPROVE_CENTS = 5_000_000


class PaymentAuthorizeIn(BaseModel):
    order_id: str = Field(min_length=2, max_length=80)
    customer_ref: str = Field(min_length=2, max_length=80)
    idempotency_key: str = Field(min_length=4, max_length=120)
    amount_cents: int = Field(ge=1)
    currency: str = Field(default="USD", min_length=3, max_length=3)


class PaymentOut(BaseModel):
    payment_id: str
    order_id: str
    idempotency_key: str
    amount_cents: int
    currency: str
    status: str
    decline_reason: str | None
    idempotent_replay: bool = False


@app.post("/payments/authorize", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def authorize_payment(payload: PaymentAuthorizeIn, db: Session = Depends(get_sim_db)) -> PaymentOut:
    with tracer.start_as_current_span("payment.authorize") as span:
        span.set_attribute("business.order_id", payload.order_id)
        existing = db.scalar(
            select(SimPayment).where(SimPayment.idempotency_key == payload.idempotency_key)
        )
        if existing is not None:
            span.set_attribute("payment.idempotent_replay", True)
            return PaymentOut(
                payment_id=existing.payment_id,
                order_id=existing.order_id,
                idempotency_key=existing.idempotency_key,
                amount_cents=existing.amount_cents,
                currency=existing.currency,
                status=existing.status,
                decline_reason=existing.decline_reason,
                idempotent_replay=True,
            )

        payment_id = f"PAY-{uuid.uuid4().hex[:10].upper()}"
        decline_reason: str | None = None
        if payload.customer_ref.upper().endswith("-DECLINE"):
            decline_reason = "Simulated issuer decline for test customer."
        elif payload.amount_cents > MAX_AUTO_APPROVE_CENTS:
            decline_reason = "Order exceeds simulated automatic credit threshold."

        payment_status = "DECLINED" if decline_reason else "AUTHORIZED"
        payment = SimPayment(
            payment_id=payment_id,
            order_id=payload.order_id,
            idempotency_key=payload.idempotency_key,
            amount_cents=payload.amount_cents,
            currency=payload.currency.upper(),
            status=payment_status,
            decline_reason=decline_reason,
        )
        db.add(payment)
        db.commit()
        span.set_attribute("business.payment_id", payment_id)
        span.set_attribute("payment.status", payment_status)

        if payment_status == "DECLINED":
            raise ServiceError(
                status_code=402,
                code="PAYMENT_DECLINED",
                message=decline_reason or "Payment declined.",
                details={"payment_id": payment_id},
            )

        return PaymentOut(
            payment_id=payment.payment_id,
            order_id=payment.order_id,
            idempotency_key=payment.idempotency_key,
            amount_cents=payment.amount_cents,
            currency=payment.currency,
            status=payment.status,
            decline_reason=None,
        )


@app.post("/payments/{payment_id}/capture", response_model=PaymentOut)
def capture_payment(payment_id: str, db: Session = Depends(get_sim_db)) -> PaymentOut:
    with tracer.start_as_current_span("payment.capture") as span:
        span.set_attribute("business.payment_id", payment_id)
        payment = db.get(SimPayment, payment_id)
        if payment is None:
            raise ServiceError(
                status_code=404,
                code="PAYMENT_NOT_FOUND",
                message=f"Payment '{payment_id}' not found.",
            )
        if payment.status == "DECLINED":
            raise ServiceError(
                status_code=409,
                code="PAYMENT_NOT_CAPTURABLE",
                message="Declined payments cannot be captured.",
            )
        replayed = payment.status == "CAPTURED"
        if not replayed:
            payment.status = "CAPTURED"
            db.commit()
        return PaymentOut(
            payment_id=payment.payment_id,
            order_id=payment.order_id,
            idempotency_key=payment.idempotency_key,
            amount_cents=payment.amount_cents,
            currency=payment.currency,
            status=payment.status,
            decline_reason=payment.decline_reason,
            idempotent_replay=replayed,
        )


@app.get("/payments/{payment_id}", response_model=PaymentOut)
def get_payment(payment_id: str, db: Session = Depends(get_sim_db)) -> PaymentOut:
    payment = db.get(SimPayment, payment_id)
    if payment is None:
        raise ServiceError(
            status_code=404,
            code="PAYMENT_NOT_FOUND",
            message=f"Payment '{payment_id}' not found.",
        )
    return PaymentOut(
        payment_id=payment.payment_id,
        order_id=payment.order_id,
        idempotency_key=payment.idempotency_key,
        amount_cents=payment.amount_cents,
        currency=payment.currency,
        status=payment.status,
        decline_reason=payment.decline_reason,
    )
