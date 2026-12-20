"""Inventory Management Service (port 8103): SKU catalog & atomic stock reservations."""

import uuid

from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from simulator.common.app_factory import create_simulator_app
from simulator.common.db import SimInventoryReservation, SimSKU, get_sim_db
from simulator.common.errors import ServiceError

app, tracer = create_simulator_app(
    service_name="inventory-service",
    title="Northstar Inventory Management Service",
    description="Owns SKU availability and atomic stock reservations with compensation release.",
    seed_skus=True,
)


class SKUOut(BaseModel):
    sku: str
    name: str
    unit_price_cents: int
    available_qty: int
    warehouse_zone: str


class ReservationLine(BaseModel):
    sku: str = Field(min_length=2, max_length=60)
    quantity: int = Field(ge=1, le=500)


class ReservationCreateIn(BaseModel):
    order_id: str = Field(min_length=2, max_length=80)
    items: list[ReservationLine] = Field(min_length=1, max_length=50)


class ReservationOut(BaseModel):
    reservation_id: str
    order_id: str
    status: str
    warehouse_zone: str
    items: list[dict]


@app.get("/skus", response_model=list[SKUOut])
def list_skus(db: Session = Depends(get_sim_db)) -> list[SKUOut]:
    rows = db.scalars(select(SimSKU).order_by(SimSKU.sku)).all()
    return [
        SKUOut(
            sku=r.sku,
            name=r.name,
            unit_price_cents=r.unit_price_cents,
            available_qty=r.available_qty,
            warehouse_zone=r.warehouse_zone,
        )
        for r in rows
    ]


@app.get("/skus/{sku}", response_model=SKUOut)
def get_sku(sku: str, db: Session = Depends(get_sim_db)) -> SKUOut:
    row = db.get(SimSKU, sku)
    if row is None:
        raise ServiceError(status_code=404, code="SKU_NOT_FOUND", message=f"SKU '{sku}' not found.")
    return SKUOut(
        sku=row.sku,
        name=row.name,
        unit_price_cents=row.unit_price_cents,
        available_qty=row.available_qty,
        warehouse_zone=row.warehouse_zone,
    )


@app.post("/reservations", response_model=ReservationOut, status_code=status.HTTP_201_CREATED)
def create_reservation(
    payload: ReservationCreateIn, db: Session = Depends(get_sim_db)
) -> ReservationOut:
    with tracer.start_as_current_span("inventory.atomic_reserve") as span:
        span.set_attribute("business.order_id", payload.order_id)
        reserved_items: list[dict] = []
        primary_zone = "EU-DE-01"

        try:
            for idx, line in enumerate(payload.items):
                sku_row = db.get(SimSKU, line.sku)
                if sku_row is None:
                    raise ServiceError(
                        status_code=404,
                        code="SKU_NOT_FOUND",
                        message=f"SKU '{line.sku}' not found.",
                    )
                if idx == 0:
                    primary_zone = sku_row.warehouse_zone

                # Atomic conditional UPDATE prevents overselling under concurrent requests.
                result = db.execute(
                    update(SimSKU)
                    .where(SimSKU.sku == line.sku, SimSKU.available_qty >= line.quantity)
                    .values(available_qty=SimSKU.available_qty - line.quantity)
                )
                if result.rowcount != 1:
                    raise ServiceError(
                        status_code=409,
                        code="INSUFFICIENT_STOCK",
                        message=f"Insufficient stock for SKU '{line.sku}'.",
                        details={"sku": line.sku, "requested": line.quantity},
                    )
                reserved_items.append(
                    {"sku": line.sku, "quantity": line.quantity, "zone": sku_row.warehouse_zone}
                )

            reservation_id = f"RES-{uuid.uuid4().hex[:10].upper()}"
            reservation = SimInventoryReservation(
                reservation_id=reservation_id,
                order_id=payload.order_id,
                status="RESERVED",
                items_json=reserved_items,
            )
            db.add(reservation)
            db.commit()
            span.set_attribute("business.reservation_id", reservation_id)
            return ReservationOut(
                reservation_id=reservation_id,
                order_id=payload.order_id,
                status="RESERVED",
                warehouse_zone=primary_zone,
                items=reserved_items,
            )
        except Exception:
            db.rollback()
            raise


@app.post("/reservations/{reservation_id}/release", response_model=ReservationOut)
def release_reservation(reservation_id: str, db: Session = Depends(get_sim_db)) -> ReservationOut:
    """Idempotent compensating action returning reserved quantities to available stock."""
    reservation = db.get(SimInventoryReservation, reservation_id)
    if reservation is None:
        raise ServiceError(
            status_code=404,
            code="RESERVATION_NOT_FOUND",
            message=f"Reservation '{reservation_id}' not found.",
        )

    zone = reservation.items_json[0]["zone"] if reservation.items_json else "EU-DE-01"
    if reservation.status != "RELEASED":
        for line in reservation.items_json:
            db.execute(
                update(SimSKU)
                .where(SimSKU.sku == line["sku"])
                .values(available_qty=SimSKU.available_qty + int(line["quantity"]))
            )
        reservation.status = "RELEASED"
        db.commit()

    return ReservationOut(
        reservation_id=reservation.reservation_id,
        order_id=reservation.order_id,
        status=reservation.status,
        warehouse_zone=zone,
        items=reservation.items_json,
    )
