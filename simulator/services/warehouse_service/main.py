"""Warehouse Management Service (port 8105): pick, pack, and dispatch shipments."""

import uuid

from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from simulator.common.app_factory import create_simulator_app
from simulator.common.db import SimGoodsReceipt, SimShipment
from simulator.common.errors import ServiceError
from simulator.common.service_db import make_service_db_dependency

get_db = make_service_db_dependency("warehouse-service")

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
def create_shipment(payload: ShipmentCreateIn, db: Session = Depends(get_db)) -> ShipmentOut:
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
def get_shipment(shipment_id: str, db: Session = Depends(get_db)) -> ShipmentOut:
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


class GoodsReceiptCreateIn(BaseModel):
    po_id: str = Field(min_length=2, max_length=80)
    sku: str = Field(min_length=2, max_length=60)
    received_qty: int = Field(ge=0, le=5000)
    warehouse_zone: str = Field(default="EU-DE-01", max_length=40)


class GoodsReceiptOut(BaseModel):
    grn_id: str
    po_id: str
    sku: str
    received_qty: int
    warehouse_zone: str
    status: str


@app.post("/goods-receipts", response_model=GoodsReceiptOut, status_code=status.HTTP_201_CREATED)
def record_goods_receipt(
    payload: GoodsReceiptCreateIn, db: Session = Depends(get_db)
) -> GoodsReceiptOut:
    with tracer.start_as_current_span("warehouse.record_goods_receipt") as span:
        grn_id = f"GRN-{uuid.uuid4().hex[:10].upper()}"
        grn = SimGoodsReceipt(
            grn_id=grn_id,
            po_id=payload.po_id,
            sku=payload.sku,
            received_qty=payload.received_qty,
            warehouse_zone=payload.warehouse_zone,
            status="RECEIVED" if payload.received_qty > 0 else "SHORT_DELIVERY",
        )
        db.add(grn)
        db.commit()
        span.set_attribute("business.po_id", payload.po_id)
        span.set_attribute("business.grn_id", grn_id)
        return GoodsReceiptOut(
            grn_id=grn.grn_id,
            po_id=grn.po_id,
            sku=grn.sku,
            received_qty=grn.received_qty,
            warehouse_zone=grn.warehouse_zone,
            status=grn.status,
        )
