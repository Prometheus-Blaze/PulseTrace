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

from simulator.common.config import get_sim_settings


def utc_now() -> datetime:
    return datetime.now(UTC)


class SimBase(DeclarativeBase):
    """Transactional database schema for the simulated Northstar enterprise."""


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


INITIAL_SKUS = [
    ("NS-HYD-100", "Hydraulic Pressure Valve MK-IV", 24500, 500, "EU-DE-01"),
    ("NS-SRV-210", "Brushless Servo Drive 4kW", 89000, 250, "EU-DE-01"),
    ("NS-SNS-305", "Industrial Telemetry Sensor Array", 13200, 800, "NA-OH-02"),
    ("NS-PLC-420", "Programmable Logic Controller X9", 125000, 180, "NA-OH-02"),
    ("NS-CPL-512", "Hardened Steel Flange Coupling", 4800, 1200, "AP-SG-01"),
]

_engines: dict[str, Engine] = {}
_session_factories: dict[str, sessionmaker[Session]] = {}


def get_sim_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_sim_settings().simulator_database_url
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

    _engines[url] = engine
    return engine


def init_sim_db(database_url: str | None = None, *, seed_skus: bool = False) -> None:
    """Create simulator tables and optionally seed catalog SKUs idempotently."""
    engine = get_sim_engine(database_url)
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
    url = get_sim_settings().simulator_database_url
    if url not in _session_factories:
        _session_factories[url] = sessionmaker(
            bind=get_sim_engine(url), autoflush=False, autocommit=False, expire_on_commit=False
        )
    db = _session_factories[url]()
    try:
        yield db
    finally:
        db.close()
