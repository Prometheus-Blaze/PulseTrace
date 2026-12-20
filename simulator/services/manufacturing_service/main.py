"""Manufacturing & Production Service (port 8113): BOMs, batches, costing & Plan-to-Produce."""

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, desc, select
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


class ManufacturingBase(DeclarativeBase):
    """Tables owned exclusively by manufacturing-service."""


SimMfgOutboxEvent = make_outbox_model(ManufacturingBase)


class SimBOM(ManufacturingBase):
    __tablename__ = "sim_boms"

    bom_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    finished_sku: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False, default="1.0")
    unit_labor_overhead_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SimBOMComponent(ManufacturingBase):
    __tablename__ = "sim_bom_components"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bom_id: Mapped[str] = mapped_column(
        ForeignKey("sim_boms.bom_id", ondelete="CASCADE"), nullable=False, index=True
    )
    component_sku: Mapped[str] = mapped_column(String(60), nullable=False)
    qty_per_unit: Mapped[int] = mapped_column(Integer, nullable=False)


class SimProductionOrder(ManufacturingBase):
    __tablename__ = "sim_production_orders"

    production_order_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    finished_sku: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    bom_id: Mapped[str] = mapped_column(String(80), nullable=False)
    plant_zone: Mapped[str] = mapped_column(String(40), nullable=False, default="EU-DE-01")
    planned_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    produced_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="PLANNED")
    reservation_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    cost_journal_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class SimProductionBatch(ManufacturingBase):
    __tablename__ = "sim_production_batches"

    batch_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    production_order_id: Mapped[str] = mapped_column(
        ForeignKey("sim_production_orders.production_order_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    batch_number: Mapped[int] = mapped_column(Integer, nullable=False)
    planned_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    good_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scrap_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class SimProductionCosting(ManufacturingBase):
    __tablename__ = "sim_production_costing"

    costing_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    production_order_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    material_cost_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    labor_overhead_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    total_cost_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    journal_id: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


SEED_BOMS = [
    (
        "BOM-NS-HYD-100",
        "NS-HYD-100",
        2200,
        [("RAW-STEEL-BAR", 2), ("RAW-SEAL-VITON", 2)],
    ),
    (
        "BOM-NS-SRV-210",
        "NS-SRV-210",
        5000,
        [("RAW-COPPER-COIL", 2), ("RAW-CHIP-MCU", 1), ("RAW-STEEL-BAR", 1)],
    ),
    (
        "BOM-NS-SNS-305",
        "NS-SNS-305",
        1500,
        [("RAW-CHIP-MCU", 1), ("RAW-SEAL-VITON", 1)],
    ),
]


def _seed_boms(db: Session) -> None:
    for bom_id, finished_sku, labor_cents, components in SEED_BOMS:
        if db.get(SimBOM, bom_id) is None:
            db.add(
                SimBOM(
                    bom_id=bom_id,
                    finished_sku=finished_sku,
                    version="1.0",
                    unit_labor_overhead_cents=labor_cents,
                    is_active=True,
                )
            )
            db.flush()
            for comp_sku, qty in components:
                db.add(SimBOMComponent(bom_id=bom_id, component_sku=comp_sku, qty_per_unit=qty))
    db.commit()


def init_manufacturing_db() -> None:
    init_service_tables("manufacturing-service", ManufacturingBase, seed_fn=_seed_boms)


get_db = make_service_db_dependency("manufacturing-service")

app, tracer = create_simulator_app(
    service_name="manufacturing-service",
    title="Northstar Manufacturing & Production Service",
    description=(
        "Owns BOMs, production orders, batch runs, material reservations, "
        "finished goods receipt, and production costing."
    ),
    init_hook=init_manufacturing_db,
)


class M2PExecuteIn(BaseModel):
    finished_sku: str = Field(default="NS-HYD-100", min_length=2, max_length=60)
    planned_qty: int = Field(ge=1, le=2000)
    plant_zone: str = Field(default="EU-DE-01", max_length=40)
    simulate_batch_failure: bool = False
    partial_yield_qty: int | None = Field(default=None, ge=1)


def _complete_production_and_cost(
    *,
    client: httpx.Client,
    db: Session,
    settings: Any,
    prod_order: SimProductionOrder,
    bom: SimBOM,
    components: list[SimBOMComponent],
    unit_prices: dict[str, int],
    good_qty: int,
    batch_num: int,
    tx_key: str,
    msg_id: str,
) -> dict[str, Any]:
    scrap_qty = max(0, prod_order.planned_qty - good_qty)
    batch_status = "PARTIAL" if scrap_qty > 0 else "COMPLETED"
    batch_id = f"BCH-{uuid.uuid4().hex[:10].upper()}"
    db.add(
        SimProductionBatch(
            batch_id=batch_id,
            production_order_id=prod_order.production_order_id,
            batch_number=batch_num,
            planned_qty=prod_order.planned_qty,
            good_qty=good_qty,
            scrap_qty=scrap_qty,
            status=batch_status,
            notes=f"Produced {good_qty}/{prod_order.planned_qty} good units ({scrap_qty} scrap).",
        )
    )
    prod_order.produced_qty = good_qty
    prod_order.status = batch_status
    prod_order.failure_reason = None

    ids_ctx = {
        "production_order_id": prod_order.production_order_id,
        "integration_message_id": msg_id,
        "customer_ref": prod_order.plant_zone,
    }
    report_process_stage(
        process_code="PLAN_TO_PRODUCE",
        transaction_key=tx_key,
        stage_code="PRODUCTION_EXECUTION",
        ci_key="manufacturing-service",
        stage_status="SUCCEEDED",
        message=f"Batch {batch_id} completed ({good_qty} good, {scrap_qty} scrap).",
        extra_ids=ids_ctx,
    )
    report_process_stage(
        process_code="PLAN_TO_PRODUCE",
        transaction_key=tx_key,
        stage_code="FINISHED_GOODS_RECEIPT",
        ci_key="manufacturing-service",
        stage_status="SUCCEEDED",
        message=f"Accepted {good_qty}x {prod_order.finished_sku} into QA stock.",
        extra_ids=ids_ctx,
    )

    # Credit finished goods to inventory-service idempotently
    stk_resp = client.post(
        f"{settings.inventory_service_url.rstrip('/')}/stock/receive",
        json={
            "sku": prod_order.finished_sku,
            "quantity": good_qty,
            "reason": "PRODUCTION_RECEIPT",
            "reference_id": prod_order.production_order_id,
            "idempotency_key": f"M2P-FG-{prod_order.production_order_id}",
        },
        headers=inject_trace_headers(),
    )
    stk_resp.raise_for_status()
    report_process_stage(
        process_code="PLAN_TO_PRODUCE",
        transaction_key=tx_key,
        stage_code="INVENTORY_UPDATE",
        ci_key="inventory-service",
        stage_status="SUCCEEDED",
        message=f"Inventory incremented by +{good_qty} {prod_order.finished_sku}.",
        extra_ids=ids_ctx,
    )

    # Calculate material + labor/overhead cost and post balanced WIP absorption journal in finance
    unit_mat_cost = sum(unit_prices[c.component_sku] * c.qty_per_unit for c in components)
    material_cost_cents = unit_mat_cost * good_qty
    labor_cost_cents = bom.unit_labor_overhead_cents * good_qty
    total_cost_cents = material_cost_cents + labor_cost_cents

    cost_resp = client.post(
        f"{settings.finance_service_url.rstrip('/')}/costing/production",
        json={
            "production_order_id": prod_order.production_order_id,
            "sku": prod_order.finished_sku,
            "total_cost_cents": total_cost_cents,
        },
        headers=inject_trace_headers(),
    )
    cost_resp.raise_for_status()
    journal_id = cost_resp.json()["journal_id"]
    prod_order.cost_journal_id = journal_id
    db.add(
        SimProductionCosting(
            costing_id=f"CST-{uuid.uuid4().hex[:10].upper()}",
            production_order_id=prod_order.production_order_id,
            material_cost_cents=material_cost_cents,
            labor_overhead_cents=labor_cost_cents,
            total_cost_cents=total_cost_cents,
            journal_id=journal_id,
        )
    )
    enqueue_outbox_event(
        db,
        SimMfgOutboxEvent,
        event_type="manufacturing.batch_completed",
        business_key=prod_order.production_order_id,
        correlation_id=msg_id,
        message_id=msg_id,
        payload={
            "production_order_id": prod_order.production_order_id,
            "batch_id": batch_id,
            "good_qty": good_qty,
            "total_cost_cents": total_cost_cents,
            "recipient": "mes-oncall@northstar.example",
            "summary": (
                f"Production order {prod_order.production_order_id} {batch_status.lower()}: "
                f"{good_qty}x {prod_order.finished_sku}."
            ),
        },
    )
    db.commit()
    flush_outbox_events(
        db,
        SimMfgOutboxEvent,
        integration_gateway_url=settings.integration_gateway_url,
        source_service="manufacturing-service",
    )

    report_process_stage(
        process_code="PLAN_TO_PRODUCE",
        transaction_key=tx_key,
        stage_code="PRODUCTION_COSTING",
        ci_key="finance-service",
        stage_status="SUCCEEDED",
        transaction_status="COMPLETED",
        message=f"Posted WIP absorption journal {journal_id} ({total_cost_cents} cents).",
        extra_ids={**ids_ctx, "amount_cents": total_cost_cents},
    )
    return {
        "transaction_key": tx_key,
        "production_order_id": prod_order.production_order_id,
        "batch_id": batch_id,
        "finished_sku": prod_order.finished_sku,
        "planned_qty": prod_order.planned_qty,
        "produced_qty": good_qty,
        "scrap_qty": scrap_qty,
        "status": batch_status,
        "reservation_id": prod_order.reservation_id,
        "cost_journal_id": journal_id,
        "total_cost_cents": total_cost_cents,
        "trace_id": prod_order.trace_id,
    }


@app.get("/boms")
def list_boms(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    boms = db.scalars(select(SimBOM).order_by(SimBOM.bom_id)).all()
    result = []
    for b in boms:
        comps = db.scalars(select(SimBOMComponent).where(SimBOMComponent.bom_id == b.bom_id)).all()
        result.append(
            {
                "bom_id": b.bom_id,
                "finished_sku": b.finished_sku,
                "version": b.version,
                "unit_labor_overhead_cents": b.unit_labor_overhead_cents,
                "components": [
                    {"component_sku": c.component_sku, "qty_per_unit": c.qty_per_unit}
                    for c in comps
                ],
            }
        )
    return result


@app.post("/plan-to-produce/execute", status_code=status.HTTP_201_CREATED)
def execute_plan_to_produce(payload: M2PExecuteIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_sim_settings()
    bom = db.scalar(select(SimBOM).where(SimBOM.finished_sku == payload.finished_sku))
    if bom is None or not bom.is_active:
        raise ServiceError(
            status_code=422,
            code="BOM_NOT_FOUND",
            message=f"No active BOM found for finished SKU '{payload.finished_sku}'.",
        )
    components = list(
        db.scalars(select(SimBOMComponent).where(SimBOMComponent.bom_id == bom.bom_id)).all()
    )

    po_num = f"PRD-{uuid.uuid4().hex[:10].upper()}"
    msg_id = f"MSG-{uuid.uuid4().hex[:10].upper()}"
    tx_key = f"M2P-{po_num}"
    trace_id, _ = current_trace_ids()
    ids_ctx = {
        "production_order_id": po_num,
        "integration_message_id": msg_id,
        "customer_ref": payload.plant_zone,
    }

    with tracer.start_as_current_span("manufacturing.execute_m2p") as span:
        span.set_attribute("business.production_order_id", po_num)
        prod_order = SimProductionOrder(
            production_order_id=po_num,
            finished_sku=payload.finished_sku,
            bom_id=bom.bom_id,
            plant_zone=payload.plant_zone,
            planned_qty=payload.planned_qty,
            status="PLANNED",
            trace_id=trace_id,
        )
        db.add(prod_order)
        db.commit()

        report_process_stage(
            process_code="PLAN_TO_PRODUCE",
            transaction_key=tx_key,
            stage_code="DEMAND_PLAN",
            ci_key="manufacturing-service",
            stage_status="SUCCEEDED",
            transaction_status="IN_PROGRESS",
            message=f"Demand plan for {payload.planned_qty}x {payload.finished_sku}.",
            extra_ids=ids_ctx,
        )
        report_process_stage(
            process_code="PLAN_TO_PRODUCE",
            transaction_key=tx_key,
            stage_code="PRODUCTION_PLAN",
            ci_key="manufacturing-service",
            stage_status="SUCCEEDED",
            message=f"Scheduled {po_num} at {payload.plant_zone}.",
            extra_ids=ids_ctx,
        )

        with httpx.Client(timeout=settings.http_timeout_seconds) as client:
            unit_prices: dict[str, int] = {}
            required_items: list[dict[str, Any]] = []
            shortages: list[dict[str, Any]] = []

            for comp in components:
                needed = comp.qty_per_unit * payload.planned_qty
                sresp = client.get(
                    f"{settings.inventory_service_url.rstrip('/')}/skus/{comp.component_sku}",
                    headers=inject_trace_headers(),
                )
                sresp.raise_for_status()
                sdata = sresp.json()
                unit_prices[comp.component_sku] = int(sdata["unit_price_cents"])
                required_items.append({"sku": comp.component_sku, "quantity": needed})
                if int(sdata["available_qty"]) < needed:
                    shortages.append(
                        {
                            "sku": comp.component_sku,
                            "needed": needed,
                            "available": int(sdata["available_qty"]),
                        }
                    )

            report_process_stage(
                process_code="PLAN_TO_PRODUCE",
                transaction_key=tx_key,
                stage_code="MATERIAL_AVAILABILITY",
                ci_key="inventory-service",
                stage_status="FAILED" if shortages else "SUCCEEDED",
                transaction_status="FAILED" if shortages else None,
                message=(
                    f"Shortage on {len(shortages)} component(s)."
                    if shortages
                    else "All BOM raw materials available."
                ),
                failure_reason=str(shortages) if shortages else None,
                extra_ids=ids_ctx,
            )

            if shortages:
                prod_order.status = "MATERIAL_SHORTAGE"
                prod_order.failure_reason = f"Material shortage: {shortages}"
                enqueue_outbox_event(
                    db,
                    SimMfgOutboxEvent,
                    event_type="manufacturing.material_shortage",
                    business_key=po_num,
                    correlation_id=msg_id,
                    message_id=msg_id,
                    payload={
                        "production_order_id": po_num,
                        "shortages": shortages,
                        "recipient": "mes-oncall@northstar.example",
                        "summary": f"Material shortage prevented {po_num}.",
                    },
                )
                db.commit()
                flush_outbox_events(
                    db,
                    SimMfgOutboxEvent,
                    integration_gateway_url=settings.integration_gateway_url,
                    source_service="manufacturing-service",
                )
                raise ServiceError(
                    status_code=409,
                    code="MATERIAL_SHORTAGE",
                    message=f"Insufficient raw materials for {po_num}.",
                    details={"production_order_id": po_num, "shortages": shortages},
                )

            report_process_stage(
                process_code="PLAN_TO_PRODUCE",
                transaction_key=tx_key,
                stage_code="BOM_VALIDATION",
                ci_key="manufacturing-service",
                stage_status="SUCCEEDED",
                message=f"Validated {bom.bom_id} v{bom.version}.",
                extra_ids=ids_ctx,
            )

            # Reserve raw materials atomically in inventory-service
            res_resp = client.post(
                f"{settings.inventory_service_url.rstrip('/')}/reservations",
                json={"order_id": po_num, "items": required_items},
                headers=inject_trace_headers(),
            )
            if res_resp.status_code >= 400:
                reason = (
                    res_resp.json().get("error", {}).get("message", "Raw material hold failed.")
                )
                prod_order.status = "MATERIAL_SHORTAGE"
                prod_order.failure_reason = reason
                db.commit()
                report_process_stage(
                    process_code="PLAN_TO_PRODUCE",
                    transaction_key=tx_key,
                    stage_code="RAW_MATERIAL_RESERVATION",
                    ci_key="inventory-service",
                    stage_status="FAILED",
                    transaction_status="FAILED",
                    message=reason,
                    failure_reason=reason,
                    extra_ids=ids_ctx,
                )
                raise ServiceError(
                    status_code=409,
                    code="MATERIAL_RESERVATION_FAILED",
                    message=reason,
                    details={"production_order_id": po_num},
                )
            prod_order.reservation_id = res_resp.json()["reservation_id"]
            db.commit()
            report_process_stage(
                process_code="PLAN_TO_PRODUCE",
                transaction_key=tx_key,
                stage_code="RAW_MATERIAL_RESERVATION",
                ci_key="inventory-service",
                stage_status="SUCCEEDED",
                message=f"Reserved raw materials ({prod_order.reservation_id}).",
                extra_ids=ids_ctx,
            )

            if payload.simulate_batch_failure:
                batch_id = f"BCH-{uuid.uuid4().hex[:10].upper()}"
                reason = "Simulated CNC spindle fault halted production batch 1."
                db.add(
                    SimProductionBatch(
                        batch_id=batch_id,
                        production_order_id=po_num,
                        batch_number=1,
                        planned_qty=payload.planned_qty,
                        good_qty=0,
                        scrap_qty=0,
                        status="FAILED",
                        notes=reason,
                    )
                )
                prod_order.status = "FAILED"
                prod_order.failure_reason = reason
                enqueue_outbox_event(
                    db,
                    SimMfgOutboxEvent,
                    event_type="manufacturing.batch_failed",
                    business_key=po_num,
                    correlation_id=msg_id,
                    message_id=f"{msg_id}-FAIL",
                    payload={
                        "production_order_id": po_num,
                        "batch_id": batch_id,
                        "recipient": "mes-oncall@northstar.example",
                        "summary": f"Batch {batch_id} failed for {po_num}: {reason}",
                    },
                )
                db.commit()
                flush_outbox_events(
                    db,
                    SimMfgOutboxEvent,
                    integration_gateway_url=settings.integration_gateway_url,
                    source_service="manufacturing-service",
                )
                report_process_stage(
                    process_code="PLAN_TO_PRODUCE",
                    transaction_key=tx_key,
                    stage_code="PRODUCTION_EXECUTION",
                    ci_key="manufacturing-service",
                    stage_status="FAILED",
                    transaction_status="FAILED",
                    message=reason,
                    failure_reason=reason,
                    extra_ids=ids_ctx,
                )
                raise ServiceError(
                    status_code=503,
                    code="PRODUCTION_BATCH_FAILED",
                    message=reason,
                    details={"production_order_id": po_num, "batch_id": batch_id},
                )

            good_qty = (
                min(payload.partial_yield_qty, payload.planned_qty)
                if payload.partial_yield_qty is not None
                else payload.planned_qty
            )
            return _complete_production_and_cost(
                client=client,
                db=db,
                settings=settings,
                prod_order=prod_order,
                bom=bom,
                components=components,
                unit_prices=unit_prices,
                good_qty=good_qty,
                batch_num=1,
                tx_key=tx_key,
                msg_id=msg_id,
            )


@app.post("/production-orders/{production_order_id}/retry")
def retry_failed_production_order(
    production_order_id: str, db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Recover a FAILED production batch without double-reserving raw materials."""
    settings = get_sim_settings()
    prod_order = db.get(SimProductionOrder, production_order_id)
    if prod_order is None:
        raise ServiceError(
            status_code=404,
            code="PRODUCTION_ORDER_NOT_FOUND",
            message=f"Production order '{production_order_id}' not found.",
        )
    if prod_order.status != "FAILED":
        raise ServiceError(
            status_code=409,
            code="PRODUCTION_ORDER_NOT_FAILED",
            message=f"Production order '{production_order_id}' is in status '{prod_order.status}'.",
        )
    bom = db.get(SimBOM, prod_order.bom_id)
    assert bom is not None
    components = list(
        db.scalars(select(SimBOMComponent).where(SimBOMComponent.bom_id == bom.bom_id)).all()
    )
    existing_batches = db.scalars(
        select(SimProductionBatch).where(
            SimProductionBatch.production_order_id == production_order_id
        )
    ).all()

    msg_id = f"MSG-{uuid.uuid4().hex[:10].upper()}"
    tx_key = f"M2P-{production_order_id}"
    with tracer.start_as_current_span("manufacturing.retry_batch"):
        with httpx.Client(timeout=settings.http_timeout_seconds) as client:
            unit_prices: dict[str, int] = {}
            for comp in components:
                sresp = client.get(
                    f"{settings.inventory_service_url.rstrip('/')}/skus/{comp.component_sku}",
                    headers=inject_trace_headers(),
                )
                sresp.raise_for_status()
                unit_prices[comp.component_sku] = int(sresp.json()["unit_price_cents"])

            return _complete_production_and_cost(
                client=client,
                db=db,
                settings=settings,
                prod_order=prod_order,
                bom=bom,
                components=components,
                unit_prices=unit_prices,
                good_qty=prod_order.planned_qty,
                batch_num=len(existing_batches) + 1,
                tx_key=tx_key,
                msg_id=msg_id,
            )


@app.get("/production-orders")
def list_production_orders(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(SimProductionOrder).order_by(desc(SimProductionOrder.created_at)).limit(50)
    ).all()
    return [
        {
            "production_order_id": r.production_order_id,
            "finished_sku": r.finished_sku,
            "planned_qty": r.planned_qty,
            "produced_qty": r.produced_qty,
            "status": r.status,
            "reservation_id": r.reservation_id,
            "cost_journal_id": r.cost_journal_id,
        }
        for r in rows
    ]
