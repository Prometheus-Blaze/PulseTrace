"""Procurement Service (port 8108): Suppliers, Requisitions, POs, and Procure-to-Pay."""

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Integer, String, Text, desc, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from simulator.common.app_factory import create_simulator_app
from simulator.common.config import get_sim_settings
from simulator.common.errors import ServiceError
from simulator.common.outbox import enqueue_outbox_event, flush_outbox_events, make_outbox_model
from simulator.common.process_reporter import report_process_stage
from simulator.common.service_db import init_service_tables, make_service_db_dependency
from simulator.common.telemetry import current_trace_ids, inject_trace_headers


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ProcurementBase(DeclarativeBase):
    """Tables owned exclusively by procurement-service."""


SimProcOutboxEvent = make_outbox_model(ProcurementBase)


class SimSupplier(ProcurementBase):
    __tablename__ = "sim_suppliers"

    supplier_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    region: Mapped[str] = mapped_column(String(60), nullable=False)
    payment_terms: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")


class SimPurchaseRequisition(ProcurementBase):
    __tablename__ = "sim_purchase_requisitions"

    pr_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    requester_id: Mapped[str] = mapped_column(String(80), nullable=False)
    sku: Mapped[str] = mapped_column(String(60), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    approver_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class SimPurchaseOrder(ProcurementBase):
    __tablename__ = "sim_purchase_orders"

    po_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    pr_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    supplier_id: Mapped[str] = mapped_column(String(80), nullable=False)
    sku: Mapped[str] = mapped_column(String(60), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    grn_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ap_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    settlement_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


SEED_SUPPLIERS = [
    ("SUP-RHEIN-STEEL", "RheinMetall Industrial Supply GmbH", "EU-DE", "NET-30"),
    ("SUP-VALVEWORKS", "ValveWorks Precision Components Inc", "NA-OH", "NET-45"),
    ("SUP-SILICON-EU", "Nordic Microelectronics AB", "EU-SE", "NET-30"),
]


def _seed_suppliers(db: Session) -> None:
    for sid, name, region, terms in SEED_SUPPLIERS:
        if db.get(SimSupplier, sid) is None:
            db.add(SimSupplier(supplier_id=sid, name=name, region=region, payment_terms=terms))
    db.commit()


def init_procurement_db() -> None:
    init_service_tables("procurement-service", ProcurementBase, seed_fn=_seed_suppliers)


get_db = make_service_db_dependency("procurement-service")

app, tracer = create_simulator_app(
    service_name="procurement-service",
    title="Northstar Procurement Service",
    description="Owns suppliers, purchase requisitions, POs, and orchestrates Procure-to-Pay.",
    init_hook=init_procurement_db,
)


class P2PExecuteIn(BaseModel):
    requester_id: str = Field(default="ops@northstar.example", min_length=2, max_length=80)
    approver_id: str | None = Field(default="bpo@northstar.example", max_length=80)
    supplier_id: str = Field(default="SUP-RHEIN-STEEL", min_length=2, max_length=80)
    sku: str = Field(default="RAW-STEEL-BAR", min_length=2, max_length=60)
    quantity: int = Field(ge=1, le=5000)
    unit_price_cents: int = Field(default=2500, ge=1)
    received_qty: int | None = Field(default=None, ge=0)
    billed_qty: int | None = Field(default=None, ge=1)
    billed_unit_price_cents: int | None = Field(default=None, ge=1)
    warehouse_zone: str = Field(default="EU-DE-01", max_length=40)
    currency: str = Field(default="USD", min_length=3, max_length=3)


class P2PResolveVarianceIn(BaseModel):
    approver_id: str = Field(default="bpo@northstar.example", min_length=2, max_length=80)
    override_approved: bool = True


@app.get("/suppliers")
def list_suppliers(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(select(SimSupplier).order_by(SimSupplier.supplier_id)).all()
    return [
        {
            "supplier_id": r.supplier_id,
            "name": r.name,
            "region": r.region,
            "payment_terms": r.payment_terms,
            "status": r.status,
        }
        for r in rows
    ]


@app.post("/procure-to-pay/execute", status_code=status.HTTP_201_CREATED)
def execute_procure_to_pay(payload: P2PExecuteIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_sim_settings()
    supplier = db.get(SimSupplier, payload.supplier_id)
    if supplier is None:
        raise ServiceError(
            status_code=404,
            code="SUPPLIER_NOT_FOUND",
            message=f"Supplier '{payload.supplier_id}' not found.",
        )

    pr_id = f"PR-{uuid.uuid4().hex[:10].upper()}"
    po_id = f"PO-{uuid.uuid4().hex[:10].upper()}"
    msg_id = f"MSG-{uuid.uuid4().hex[:10].upper()}"
    tx_key = f"P2P-{po_id}"
    trace_id, _ = current_trace_ids()
    po_total_cents = payload.quantity * payload.unit_price_cents
    ids_ctx = {
        "purchase_order_id": po_id,
        "integration_message_id": msg_id,
        "customer_ref": payload.supplier_id,
        "amount_cents": po_total_cents,
        "currency": payload.currency.upper(),
    }

    with tracer.start_as_current_span("procurement.execute_p2p") as span:
        span.set_attribute("business.po_id", po_id)

        # 1. Requisition
        pr = SimPurchaseRequisition(
            pr_id=pr_id,
            requester_id=payload.requester_id,
            sku=payload.sku,
            quantity=payload.quantity,
            estimated_unit_price_cents=payload.unit_price_cents,
            status="SUBMITTED",
            approver_id=payload.approver_id,
        )
        db.add(pr)
        db.commit()
        report_process_stage(
            process_code="PROCURE_TO_PAY",
            transaction_key=tx_key,
            stage_code="REQUISITION",
            ci_key="procurement-service",
            stage_status="SUCCEEDED",
            transaction_status="IN_PROGRESS",
            message=f"Requisition {pr_id} submitted for {payload.quantity}x {payload.sku}.",
            extra_ids=ids_ctx,
        )

        # 2. Approval check (segregation of duties + approver presence)
        if not payload.approver_id or payload.approver_id == payload.requester_id:
            pr.status = "REJECTED"
            pr.rejection_reason = (
                "Approval denied: missing independent approver (segregation of duties)."
            )
            db.commit()
            report_process_stage(
                process_code="PROCURE_TO_PAY",
                transaction_key=tx_key,
                stage_code="PO_APPROVAL",
                ci_key="procurement-service",
                stage_status="FAILED",
                transaction_status="FAILED",
                message=pr.rejection_reason,
                failure_reason=pr.rejection_reason,
                extra_ids=ids_ctx,
            )
            raise ServiceError(
                status_code=403,
                code="PO_APPROVAL_REJECTED",
                message=pr.rejection_reason,
            )

        pr.status = "APPROVED"
        po = SimPurchaseOrder(
            po_id=po_id,
            pr_id=pr_id,
            supplier_id=payload.supplier_id,
            sku=payload.sku,
            quantity=payload.quantity,
            unit_price_cents=payload.unit_price_cents,
            currency=payload.currency.upper(),
            status="ISSUED",
            trace_id=trace_id,
        )
        db.add(po)
        enqueue_outbox_event(
            db,
            SimProcOutboxEvent,
            event_type="procurement.po_approved",
            business_key=po_id,
            correlation_id=msg_id,
            message_id=f"{msg_id}-APPROVED",
            payload={
                "po_id": po_id,
                "supplier_id": payload.supplier_id,
                "recipient": "wms-oncall@northstar.example",
                "summary": f"PO {po_id} approved for {payload.quantity}x {payload.sku}.",
            },
        )
        db.commit()
        report_process_stage(
            process_code="PROCURE_TO_PAY",
            transaction_key=tx_key,
            stage_code="PO_APPROVAL",
            ci_key="procurement-service",
            stage_status="SUCCEEDED",
            message=f"Approved by {payload.approver_id}.",
            extra_ids=ids_ctx,
        )
        report_process_stage(
            process_code="PROCURE_TO_PAY",
            transaction_key=tx_key,
            stage_code="SUPPLIER_PO",
            ci_key="procurement-service",
            stage_status="SUCCEEDED",
            message=f"PO {po_id} issued to {payload.supplier_id}.",
            extra_ids=ids_ctx,
        )

        rec_qty = payload.quantity if payload.received_qty is None else payload.received_qty
        bill_qty = payload.quantity if payload.billed_qty is None else payload.billed_qty
        bill_price = (
            payload.unit_price_cents
            if payload.billed_unit_price_cents is None
            else payload.billed_unit_price_cents
        )

        with httpx.Client(timeout=settings.http_timeout_seconds) as client:
            # 3. Goods Receipt in Warehouse + Stock Intake in Inventory (only received_qty!)
            grn_resp = client.post(
                f"{settings.warehouse_service_url.rstrip('/')}/goods-receipts",
                json={
                    "po_id": po_id,
                    "sku": payload.sku,
                    "received_qty": rec_qty,
                    "warehouse_zone": payload.warehouse_zone,
                },
                headers=inject_trace_headers(),
            )
            grn_resp.raise_for_status()
            grn_id = grn_resp.json()["grn_id"]
            po.grn_id = grn_id

            if rec_qty > 0:
                stk_resp = client.post(
                    f"{settings.inventory_service_url.rstrip('/')}/stock/receive",
                    json={
                        "sku": payload.sku,
                        "quantity": rec_qty,
                        "reason": "PO_GOODS_RECEIPT",
                        "reference_id": grn_id,
                        "idempotency_key": f"STK-GRN-{po_id}",
                    },
                    headers=inject_trace_headers(),
                )
                stk_resp.raise_for_status()

            report_process_stage(
                process_code="PROCURE_TO_PAY",
                transaction_key=tx_key,
                stage_code="GOODS_RECEIPT",
                ci_key="warehouse-service",
                stage_status="SUCCEEDED",
                message=f"Goods receipt {grn_id} recorded ({rec_qty} units).",
                extra_ids=ids_ctx,
            )
            report_process_stage(
                process_code="PROCURE_TO_PAY",
                transaction_key=tx_key,
                stage_code="SUPPLIER_INVOICE",
                ci_key="procurement-service",
                stage_status="SUCCEEDED",
                message=f"Supplier billed {bill_qty} units @ {bill_price} cents.",
                extra_ids=ids_ctx,
            )

            # 4. Three-way match in Finance
            match_resp = client.post(
                f"{settings.finance_service_url.rstrip('/')}/ap/three-way-match",
                json={
                    "po_id": po_id,
                    "supplier_id": payload.supplier_id,
                    "sku": payload.sku,
                    "po_qty": payload.quantity,
                    "po_unit_price_cents": payload.unit_price_cents,
                    "received_qty": rec_qty,
                    "billed_qty": bill_qty,
                    "billed_unit_price_cents": bill_price,
                    "currency": payload.currency,
                    "override_approved": False,
                },
                headers=inject_trace_headers(),
            )
            if match_resp.status_code == 409:
                err_body = match_resp.json()["error"]
                ap_id = err_body["details"]["ap_id"]
                po.ap_id = ap_id
                po.status = "BLOCKED_VARIANCE"
                enqueue_outbox_event(
                    db,
                    SimProcOutboxEvent,
                    event_type="procurement.variance_flagged",
                    business_key=po_id,
                    correlation_id=msg_id,
                    message_id=f"{msg_id}-VAR",
                    payload={
                        "po_id": po_id,
                        "ap_id": ap_id,
                        "recipient": "fin-sys-oncall@northstar.example",
                        "summary": (
                            f"PO {po_id} blocked on 3-way match variance: {err_body['message']}"
                        ),
                    },
                )
                db.commit()
                flush_outbox_events(
                    db,
                    SimProcOutboxEvent,
                    integration_gateway_url=settings.integration_gateway_url,
                    source_service="procurement-service",
                )
                report_process_stage(
                    process_code="PROCURE_TO_PAY",
                    transaction_key=tx_key,
                    stage_code="THREE_WAY_MATCH",
                    ci_key="finance-service",
                    stage_status="FAILED",
                    transaction_status="FAILED",
                    message=err_body["message"],
                    failure_reason=err_body["message"],
                    extra_ids=ids_ctx,
                )
                raise ServiceError(
                    status_code=409,
                    code="THREE_WAY_MATCH_VARIANCE",
                    message=err_body["message"],
                    details={"po_id": po_id, "ap_id": ap_id, "grn_id": grn_id},
                )
            match_resp.raise_for_status()
            match_data = match_resp.json()
            ap_id = match_data["ap_id"]
            po.ap_id = ap_id
            db.commit()

            report_process_stage(
                process_code="PROCURE_TO_PAY",
                transaction_key=tx_key,
                stage_code="THREE_WAY_MATCH",
                ci_key="finance-service",
                stage_status="SUCCEEDED",
                message=f"Matched PO={payload.quantity}, GRN={rec_qty}, Invoice={bill_qty}.",
                extra_ids=ids_ctx,
            )
            report_process_stage(
                process_code="PROCURE_TO_PAY",
                transaction_key=tx_key,
                stage_code="ACCOUNTS_PAYABLE",
                ci_key="finance-service",
                stage_status="SUCCEEDED",
                message=f"Payable {ap_id} opened for {match_data['billed_total_cents']} cents.",
                extra_ids=ids_ctx,
            )

            # 5. Settlement in Payment + AP Ledger Posting in Finance
            return _finish_p2p_settlement(
                client=client,
                db=db,
                settings=settings,
                po=po,
                ap_id=ap_id,
                amount_cents=int(match_data["billed_total_cents"]),
                tx_key=tx_key,
                msg_id=msg_id,
                ids_ctx=ids_ctx,
            )


def _finish_p2p_settlement(
    *,
    client: httpx.Client,
    db: Session,
    settings: Any,
    po: SimPurchaseOrder,
    ap_id: str,
    amount_cents: int,
    tx_key: str,
    msg_id: str,
    ids_ctx: dict[str, Any],
) -> dict[str, Any]:
    settle_resp = client.post(
        f"{settings.payment_service_url.rstrip('/')}/ap-settlements",
        json={
            "ap_id": ap_id,
            "po_id": po.po_id,
            "supplier_id": po.supplier_id,
            "idempotency_key": f"AP-PAY-{po.po_id}",
            "amount_cents": amount_cents,
            "currency": po.currency,
        },
        headers=inject_trace_headers(),
    )
    settle_resp.raise_for_status()
    settlement_id = settle_resp.json()["settlement_id"]
    po.settlement_id = settlement_id
    report_process_stage(
        process_code="PROCURE_TO_PAY",
        transaction_key=tx_key,
        stage_code="SUPPLIER_PAYMENT",
        ci_key="payment-service",
        stage_status="SUCCEEDED",
        message=f"AP settlement {settlement_id} completed.",
        extra_ids={**ids_ctx, "payment_id": settlement_id},
    )

    led_resp = client.post(
        f"{settings.finance_service_url.rstrip('/')}/ap/{ap_id}/settle-ledger",
        json={"settlement_id": settlement_id},
        headers=inject_trace_headers(),
    )
    led_resp.raise_for_status()
    journal_id = led_resp.json()["journal_id"]
    po.status = "COMPLETED"
    enqueue_outbox_event(
        db,
        SimProcOutboxEvent,
        event_type="procurement.ap_settled",
        business_key=po.po_id,
        correlation_id=msg_id,
        message_id=msg_id,
        payload={
            "po_id": po.po_id,
            "ap_id": ap_id,
            "settlement_id": settlement_id,
            "journal_id": journal_id,
            "recipient": "fin-sys-oncall@northstar.example",
            "summary": f"PO {po.po_id} settled via {settlement_id} (journal {journal_id}).",
        },
    )
    db.commit()
    flush_outbox_events(
        db,
        SimProcOutboxEvent,
        integration_gateway_url=settings.integration_gateway_url,
        source_service="procurement-service",
    )
    report_process_stage(
        process_code="PROCURE_TO_PAY",
        transaction_key=tx_key,
        stage_code="LEDGER_POSTING",
        ci_key="finance-service",
        stage_status="SUCCEEDED",
        transaction_status="COMPLETED",
        message=f"Balanced AP journal {journal_id} posted.",
        extra_ids={**ids_ctx, "payment_id": settlement_id},
    )
    return {
        "transaction_key": tx_key,
        "pr_id": po.pr_id,
        "po_id": po.po_id,
        "grn_id": po.grn_id,
        "ap_id": ap_id,
        "settlement_id": settlement_id,
        "journal_id": journal_id,
        "status": po.status,
        "trace_id": po.trace_id,
    }


@app.post("/purchase-orders/{po_id}/resolve-variance")
def resolve_variance_and_pay(
    po_id: str, payload: P2PResolveVarianceIn, db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Approve an AP three-way match exception and complete supplier settlement."""
    settings = get_sim_settings()
    po = db.get(SimPurchaseOrder, po_id)
    if po is None:
        raise ServiceError(
            status_code=404, code="PO_NOT_FOUND", message=f"Purchase order '{po_id}' not found."
        )
    if po.status != "BLOCKED_VARIANCE" or not po.ap_id:
        raise ServiceError(
            status_code=409,
            code="PO_NOT_BLOCKED_VARIANCE",
            message=f"PO '{po_id}' is in status '{po.status}', not BLOCKED_VARIANCE.",
        )

    msg_id = f"MSG-{uuid.uuid4().hex[:10].upper()}"
    tx_key = f"P2P-{po.po_id}"
    with tracer.start_as_current_span("procurement.resolve_variance"):
        with httpx.Client(timeout=settings.http_timeout_seconds) as client:
            match_resp = client.post(
                f"{settings.finance_service_url.rstrip('/')}/ap/three-way-match",
                json={
                    "po_id": po.po_id,
                    "supplier_id": po.supplier_id,
                    "sku": po.sku,
                    "po_qty": po.quantity,
                    "po_unit_price_cents": po.unit_price_cents,
                    "received_qty": po.quantity,
                    "billed_qty": po.quantity,
                    "billed_unit_price_cents": po.unit_price_cents,
                    "currency": po.currency,
                    "override_approved": payload.override_approved,
                },
                headers=inject_trace_headers(),
            )
            match_resp.raise_for_status()
            match_data = match_resp.json()
            ids_ctx = {
                "purchase_order_id": po.po_id,
                "integration_message_id": msg_id,
                "customer_ref": po.supplier_id,
                "amount_cents": int(match_data["billed_total_cents"]),
                "currency": po.currency,
            }
            report_process_stage(
                process_code="PROCURE_TO_PAY",
                transaction_key=tx_key,
                stage_code="THREE_WAY_MATCH",
                ci_key="finance-service",
                stage_status="SUCCEEDED",
                transaction_status="IN_PROGRESS",
                message=f"Variance override approved by {payload.approver_id}.",
                extra_ids=ids_ctx,
            )
            return _finish_p2p_settlement(
                client=client,
                db=db,
                settings=settings,
                po=po,
                ap_id=po.ap_id,
                amount_cents=int(match_data["billed_total_cents"]),
                tx_key=tx_key,
                msg_id=msg_id,
                ids_ctx=ids_ctx,
            )


@app.get("/purchase-orders")
def list_purchase_orders(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(SimPurchaseOrder).order_by(desc(SimPurchaseOrder.created_at)).limit(50)
    ).all()
    return [
        {
            "po_id": r.po_id,
            "pr_id": r.pr_id,
            "supplier_id": r.supplier_id,
            "sku": r.sku,
            "quantity": r.quantity,
            "status": r.status,
            "ap_id": r.ap_id,
            "settlement_id": r.settlement_id,
        }
        for r in rows
    ]
