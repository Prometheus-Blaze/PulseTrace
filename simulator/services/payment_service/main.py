"""Payment Service (port 8104): idempotent synthetic authorization and capture."""

import uuid

from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from simulator.common.app_factory import create_simulator_app
from simulator.common.db import SimAPSettlement, SimPayment
from simulator.common.errors import ServiceError
from simulator.common.service_db import make_service_db_dependency

get_db = make_service_db_dependency("payment-service")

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
def authorize_payment(payload: PaymentAuthorizeIn, db: Session = Depends(get_db)) -> PaymentOut:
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
def capture_payment(payment_id: str, db: Session = Depends(get_db)) -> PaymentOut:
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


@app.post("/payments/{payment_id}/refund", response_model=PaymentOut)
def refund_or_void_payment(payment_id: str, db: Session = Depends(get_db)) -> PaymentOut:
    """Idempotent saga compensation voiding AUTHORIZED or refunding CAPTURED payments."""
    with tracer.start_as_current_span("payment.compensate") as span:
        span.set_attribute("business.payment_id", payment_id)
        payment = db.get(SimPayment, payment_id)
        if payment is None:
            raise ServiceError(
                status_code=404,
                code="PAYMENT_NOT_FOUND",
                message=f"Payment '{payment_id}' not found.",
            )
        if payment.status in {"VOIDED", "REFUNDED", "DECLINED"}:
            return PaymentOut(
                payment_id=payment.payment_id,
                order_id=payment.order_id,
                idempotency_key=payment.idempotency_key,
                amount_cents=payment.amount_cents,
                currency=payment.currency,
                status=payment.status,
                decline_reason=payment.decline_reason,
                idempotent_replay=True,
            )
        target_status = "REFUNDED" if payment.status == "CAPTURED" else "VOIDED"
        res = db.execute(
            update(SimPayment)
            .where(
                SimPayment.payment_id == payment_id,
                SimPayment.status.in_(["AUTHORIZED", "CAPTURED"]),
            )
            .values(status=target_status)
        )
        db.commit()
        db.refresh(payment)
        return PaymentOut(
            payment_id=payment.payment_id,
            order_id=payment.order_id,
            idempotency_key=payment.idempotency_key,
            amount_cents=payment.amount_cents,
            currency=payment.currency,
            status=payment.status,
            decline_reason=payment.decline_reason,
            idempotent_replay=res.rowcount != 1,
        )


@app.get("/payments/{payment_id}", response_model=PaymentOut)
def get_payment(payment_id: str, db: Session = Depends(get_db)) -> PaymentOut:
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


class APSettlementIn(BaseModel):
    ap_id: str = Field(min_length=2, max_length=80)
    po_id: str = Field(min_length=2, max_length=80)
    supplier_id: str = Field(min_length=2, max_length=80)
    idempotency_key: str = Field(min_length=4, max_length=120)
    amount_cents: int = Field(ge=1)
    currency: str = Field(default="USD", min_length=3, max_length=3)


class APSettlementOut(BaseModel):
    settlement_id: str
    ap_id: str
    po_id: str
    supplier_id: str
    amount_cents: int
    currency: str
    status: str
    idempotent_replay: bool = False


@app.post("/ap-settlements", response_model=APSettlementOut, status_code=status.HTTP_201_CREATED)
def settle_supplier_payable(
    payload: APSettlementIn, db: Session = Depends(get_db)
) -> APSettlementOut:
    with tracer.start_as_current_span("payment.ap_settle") as span:
        span.set_attribute("business.po_id", payload.po_id)
        existing = db.scalar(
            select(SimAPSettlement).where(
                SimAPSettlement.idempotency_key == payload.idempotency_key
            )
        )
        if existing is not None:
            return APSettlementOut(
                settlement_id=existing.settlement_id,
                ap_id=existing.ap_id,
                po_id=existing.po_id,
                supplier_id=existing.supplier_id,
                amount_cents=existing.amount_cents,
                currency=existing.currency,
                status=existing.status,
                idempotent_replay=True,
            )

        sid = f"SET-{uuid.uuid4().hex[:10].upper()}"
        row = SimAPSettlement(
            settlement_id=sid,
            ap_id=payload.ap_id,
            po_id=payload.po_id,
            supplier_id=payload.supplier_id,
            idempotency_key=payload.idempotency_key,
            amount_cents=payload.amount_cents,
            currency=payload.currency.upper(),
            status="SETTLED",
        )
        db.add(row)
        db.commit()
        return APSettlementOut(
            settlement_id=row.settlement_id,
            ap_id=row.ap_id,
            po_id=row.po_id,
            supplier_id=row.supplier_id,
            amount_cents=row.amount_cents,
            currency=row.currency,
            status=row.status,
            idempotent_replay=False,
        )
