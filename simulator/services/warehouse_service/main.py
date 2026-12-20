"""Warehouse Management Service (port 8105): pick, pack, and dispatch shipments."""

import uuid

from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from simulator.common.app_factory import create_simulator_app
from simulator.common.db import SimShipment, get_sim_db
from simulator.common.errors import ServiceError

app, tracer = create_simulator_app(
    service_name="warehouse-service",
    title="Northstar Warehouse Management Service",
    description="Creates fulfilment work orders and carrier dispatch records.",
)

ZONE_CARRIERS = {
    "EU-DE-01": "NordFreight-EU",
    "NA-OH-02": "AtlasParcel-NA",
    "AP-SG-01": "PacificLine-AP",
}


class ShipmentCreateIn(BaseModel):
    order_id: str = Field(min_length=2, max_length=80)
    reservation_id: str = Field(min_length=2, max_length=80)
    warehouse_zone: str = Field(default="EU-DE-01", max_length=40)


class ShipmentOut(BaseModel):
    shipment_id: str
    order_id: str
    reservation_id: str
    warehouse_zone: str
    carrier: str
    status: str


@app.post("/shipments", response_model=ShipmentOut, status_code=status.HTTP_201_CREATED)
def create_shipment(payload: ShipmentCreateIn, db: Session = Depends(get_sim_db)) -> ShipmentOut:
    with tracer.start_as_current_span("warehouse.fulfil_and_dispatch") as span:
        shipment_id = f"SHP-{uuid.uuid4().hex[:10].upper()}"
        carrier = ZONE_CARRIERS.get(payload.warehouse_zone, "Northstar-Global-Freight")
        shipment = SimShipment(
            shipment_id=shipment_id,
            order_id=payload.order_id,
            reservation_id=payload.reservation_id,
            warehouse_zone=payload.warehouse_zone,
            carrier=carrier,
            status="DISPATCHED",
        )
        db.add(shipment)
        db.commit()
        span.set_attribute("business.order_id", payload.order_id)
        span.set_attribute("business.shipment_id", shipment_id)
        return ShipmentOut(
            shipment_id=shipment.shipment_id,
            order_id=shipment.order_id,
            reservation_id=shipment.reservation_id,
            warehouse_zone=shipment.warehouse_zone,
            carrier=shipment.carrier,
            status=shipment.status,
        )


@app.get("/shipments/{shipment_id}", response_model=ShipmentOut)
def get_shipment(shipment_id: str, db: Session = Depends(get_sim_db)) -> ShipmentOut:
    shipment = db.get(SimShipment, shipment_id)
    if shipment is None:
        raise ServiceError(
            status_code=404,
            code="SHIPMENT_NOT_FOUND",
            message=f"Shipment '{shipment_id}' not found.",
        )
    return ShipmentOut(
        shipment_id=shipment.shipment_id,
        order_id=shipment.order_id,
        reservation_id=shipment.reservation_id,
        warehouse_zone=shipment.warehouse_zone,
        carrier=shipment.carrier,
        status=shipment.status,
    )
