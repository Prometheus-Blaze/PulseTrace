from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Engine,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from simulator.common.service_db import resolve_service_db_url


def utc_now() -> datetime:
    return datetime.now(UTC)


class SimBase(DeclarativeBase):
    """Transactional database schema for the simulated Northstar enterprise."""


# --- API Gateway ownership ---
class SimGatewayIdempotency(SimBase):
    __tablename__ = "sim_gateway_idempotency"

    idempotency_key: Mapped[str] = mapped_column(String(120), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="IN_PROGRESS")
    response_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


from simulator.common.outbox import make_outbox_model  # noqa: E402

SimGatewayOutboxEvent = make_outbox_model(SimBase)


# --- Order Management Service ownership ---
class SimOrder(SimBase):
    __tablename__ = "sim_orders"

    order_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    customer_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="VALIDATED")
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class SimOrderItem(SimBase):
    __tablename__ = "sim_order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(
        ForeignKey("sim_orders.order_id", ondelete="CASCADE"), nullable=False, index=True
    )
    sku: Mapped[str] = mapped_column(String(60), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)


# --- Inventory Management Service ownership ---
class SimSKU(SimBase):
    __tablename__ = "sim_skus"

    sku: Mapped[str] = mapped_column(String(60), primary_key=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    available_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    warehouse_zone: Mapped[str] = mapped_column(String(40), nullable=False)


class SimInventoryReservation(SimBase):
    __tablename__ = "sim_inventory_reservations"

    reservation_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="RESERVED")
    items_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SimStockMovement(SimBase):
    __tablename__ = "sim_stock_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    sku: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    delta_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(60), nullable=False)
    reference_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


# --- Payment Service ownership ---
class SimPayment(SimBase):
    __tablename__ = "sim_payments"

    payment_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    decline_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SimAPSettlement(SimBase):
    __tablename__ = "sim_ap_settlements"

    settlement_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    ap_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    po_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    supplier_id: Mapped[str] = mapped_column(String(80), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="SETTLED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


# --- Warehouse Management Service ownership ---
class SimShipment(SimBase):
    __tablename__ = "sim_shipments"

    shipment_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    reservation_id: Mapped[str] = mapped_column(String(80), nullable=False)
    warehouse_zone: Mapped[str] = mapped_column(String(40), nullable=False)
    carrier: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="DISPATCHED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SimGoodsReceipt(SimBase):
    __tablename__ = "sim_goods_receipts"

    grn_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    po_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(60), nullable=False)
    received_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    warehouse_zone: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="RECEIVED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


# --- Finance & Accounting Service ownership ---
class SimInvoice(SimBase):
    __tablename__ = "sim_invoices"

    invoice_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    payment_id: Mapped[str] = mapped_column(String(80), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="RECONCILED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SimJournalEntry(SimBase):
    __tablename__ = "sim_journal_entries"

    journal_entry_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    invoice_id: Mapped[str] = mapped_column(
        ForeignKey("sim_invoices.invoice_id", ondelete="CASCADE"), nullable=False, index=True
    )
    debit_account: Mapped[str] = mapped_column(String(80), nullable=False)
    credit_account: Mapped[str] = mapped_column(String(80), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SimSupplierInvoice(SimBase):
    __tablename__ = "sim_supplier_invoices"

    supplier_invoice_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    po_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    supplier_id: Mapped[str] = mapped_column(String(80), nullable=False)
    sku: Mapped[str] = mapped_column(String(60), nullable=False)
    billed_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    billed_unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    billed_total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    match_status: Mapped[str] = mapped_column(String(40), nullable=False)
    discrepancy_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SimPayable(SimBase):
    __tablename__ = "sim_ap_payables"

    ap_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    po_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    supplier_invoice_id: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    supplier_id: Mapped[str] = mapped_column(String(80), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    settlement_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SimJournalHeader(SimBase):
    __tablename__ = "sim_journal_headers"

    journal_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    posting_reference: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    period_key: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    source_process: Mapped[str] = mapped_column(String(40), nullable=False)
    business_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="POSTED", index=True)
    total_debit_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    total_credit_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    reconciliation_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class SimJournalLine(SimBase):
    __tablename__ = "sim_journal_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    journal_id: Mapped[str] = mapped_column(
        ForeignKey("sim_journal_headers.journal_id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_code: Mapped[str] = mapped_column(String(80), nullable=False)
    debit_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    credit_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    description: Mapped[str] = mapped_column(String(200), nullable=False, default="")


class SimAccountingPeriod(SimBase):
    __tablename__ = "sim_accounting_periods"

    period_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="OPEN")
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


INITIAL_SKUS = [
    ("NS-HYD-100", "Hydraulic Pressure Valve MK-IV", 24500, 500, "EU-DE-01"),
    ("NS-SRV-210", "Brushless Servo Drive 4kW", 89000, 250, "EU-DE-01"),
    ("NS-SNS-305", "Industrial Telemetry Sensor Array", 13200, 800, "NA-OH-02"),
    ("NS-PLC-420", "Programmable Logic Controller X9", 125000, 180, "NA-OH-02"),
    ("NS-CPL-512", "Hardened Steel Flange Coupling", 4800, 1200, "AP-SG-01"),
    # Raw materials used in Procure-to-Pay & Plan-to-Produce BOMs
    ("RAW-STEEL-BAR", "Precision Alloy Steel Bar", 2500, 1000, "EU-DE-01"),
    ("RAW-SEAL-VITON", "Viton High-Temp Seal Kit", 900, 2000, "EU-DE-01"),
    ("RAW-COPPER-COIL", "Stator Copper Winding Coil", 6500, 600, "NA-OH-02"),
    ("RAW-CHIP-MCU", "Industrial ARM Control MCU", 4200, 900, "NA-OH-02"),
]

_engines: dict[str, Engine] = {}
_session_factories: dict[str, sessionmaker[Session]] = {}


def get_sim_engine(
    database_url: str | None = None, *, service_name: str = "northstar-sim"
) -> Engine:
    url = (database_url or "").strip()
    if not url:
        url, _ = resolve_service_db_url(service_name)
    if url in _engines:
        return _engines[url]

    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)

    is_sqlite = url.startswith("sqlite")
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False} if is_sqlite else {},
        pool_pre_ping=not is_sqlite,
        future=True,
    )
    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _configure_sqlite(dbapi_conn: Any, _connection_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    @event.listens_for(engine, "before_cursor_execute")
    def _sandbox_db_fault_hook(
        _conn: Any,
        _cursor: Any,
        _statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        from simulator.common.fault_hooks import apply_db_fault_hook

        apply_db_fault_hook(service_name)

    _engines[url] = engine
    return engine


def init_sim_db(
    database_url: str | None = None,
    *,
    seed_skus: bool = False,
    service_name: str = "northstar-sim",
) -> None:
    """Create simulator tables and optionally seed catalog SKUs idempotently."""
    resolved_url = (database_url or "").strip()
    if not resolved_url:
        resolved_url, _ = resolve_service_db_url(service_name)
    if resolved_url.startswith("sqlite"):
        engine = get_sim_engine(database_url, service_name=service_name)
    else:
        from simulator.common.service_db import get_service_engine

        engine = get_service_engine(service_name)
    SimBase.metadata.create_all(bind=engine)
    if seed_skus:
        with Session(engine) as db:
            for sku, name, price, qty, zone in INITIAL_SKUS:
                if db.scalar(select(SimSKU).where(SimSKU.sku == sku)) is None:
                    db.add(
                        SimSKU(
                            sku=sku,
                            name=name,
                            unit_price_cents=price,
                            available_qty=qty,
                            warehouse_zone=zone,
                        )
                    )
            db.commit()


def get_sim_db() -> Generator[Session, None, None]:
    url, _ = resolve_service_db_url("northstar-sim")
    if url not in _session_factories:
        _session_factories[url] = sessionmaker(
            bind=get_sim_engine(url), autoflush=False, autocommit=False, expire_on_commit=False
        )
    db = _session_factories[url]()
    try:
        yield db
    finally:
        db.close()
