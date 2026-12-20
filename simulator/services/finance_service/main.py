"""Finance & Accounting Service (port 8106): AR, AP 3-way match, GL, reconciliation & close."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from simulator.common.app_factory import create_simulator_app
from simulator.common.db import (
    SimAccountingPeriod,
    SimInvoice,
    SimJournalEntry,
    SimJournalHeader,
    SimJournalLine,
    SimPayable,
    SimSupplierInvoice,
)
from simulator.common.errors import ServiceError
from simulator.common.service_db import make_service_db_dependency

get_db = make_service_db_dependency("finance-service")

app, tracer = create_simulator_app(
    service_name="finance-service",
    title="Northstar Finance & Accounting Service",
    description=(
        "Owns AR invoicing, AP three-way match, balanced double-entry journals, "
        "account reconciliation, period-end close, and financial reporting."
    ),
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _current_period_key() -> str:
    now = _utc_now()
    return f"{now.year:04d}-{now.month:02d}"


def _create_balanced_journal(
    db: Session,
    *,
    posting_reference: str,
    period_key: str,
    source_process: str,
    business_key: str,
    lines: list[tuple[str, int, int, str]],
    status_val: str = "POSTED",
) -> SimJournalHeader:
    """Create a double-entry journal header + lines after enforcing debit == credit."""
    existing = db.scalar(
        select(SimJournalHeader).where(SimJournalHeader.posting_reference == posting_reference)
    )
    if existing is not None:
        raise ServiceError(
            status_code=409,
            code="DUPLICATE_POSTING_REFERENCE",
            message=f"Journal posting reference '{posting_reference}' already exists.",
            details={"journal_id": existing.journal_id},
        )

    period = db.get(SimAccountingPeriod, period_key)
    if period is not None and period.status == "CLOSED":
        raise ServiceError(
            status_code=409,
            code="ACCOUNTING_PERIOD_CLOSED",
            message=f"Accounting period '{period_key}' is CLOSED; new postings are rejected.",
        )
    if period is None:
        db.add(SimAccountingPeriod(period_key=period_key, status="OPEN"))
        db.flush()

    total_debit = sum(d for _, d, _, _ in lines)
    total_credit = sum(c for _, _, c, _ in lines)
    if total_debit <= 0 or total_credit <= 0 or total_debit != total_credit:
        raise ServiceError(
            status_code=422,
            code="UNBALANCED_JOURNAL",
            message=(
                f"Double-entry invariant violated: "
                f"debits ({total_debit}) != credits ({total_credit})."
            ),
        )

    journal_id = f"JRN-{uuid.uuid4().hex[:10].upper()}"
    header = SimJournalHeader(
        journal_id=journal_id,
        posting_reference=posting_reference,
        period_key=period_key,
        source_process=source_process,
        business_key=business_key,
        status=status_val,
        total_debit_cents=total_debit,
        total_credit_cents=total_credit,
        posted_at=_utc_now() if status_val == "POSTED" else None,
    )
    db.add(header)
    db.flush()
    for account_code, debit, credit, desc_txt in lines:
        if debit < 0 or credit < 0:
            raise ServiceError(
                status_code=422,
                code="INVALID_JOURNAL_LINE",
                message="Journal debit/credit amounts must be non-negative.",
            )
        db.add(
            SimJournalLine(
                journal_id=journal_id,
                account_code=account_code,
                debit_cents=debit,
                credit_cents=credit,
                description=desc_txt,
            )
        )
    return header


# --- AR Customer Invoicing (O2C) ---
class InvoiceCreateIn(BaseModel):
    order_id: str = Field(min_length=2, max_length=80)
    payment_id: str = Field(min_length=2, max_length=80)
    amount_cents: int = Field(ge=1)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    period_key: str | None = Field(default=None, max_length=40)


class InvoiceOut(BaseModel):
    invoice_id: str
    journal_entry_id: str
    order_id: str
    payment_id: str
    amount_cents: int
    currency: str
    status: str


@app.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(payload: InvoiceCreateIn, db: Session = Depends(get_db)) -> InvoiceOut:
    with tracer.start_as_current_span("finance.invoice_and_reconcile") as span:
        existing_inv = db.scalar(select(SimInvoice).where(SimInvoice.order_id == payload.order_id))
        if existing_inv is not None:
            jrn = db.scalar(
                select(SimJournalEntry).where(SimJournalEntry.invoice_id == existing_inv.invoice_id)
            )
            return InvoiceOut(
                invoice_id=existing_inv.invoice_id,
                journal_entry_id=jrn.journal_entry_id if jrn else "",
                order_id=existing_inv.order_id,
                payment_id=existing_inv.payment_id,
                amount_cents=existing_inv.amount_cents,
                currency=existing_inv.currency,
                status=existing_inv.status,
            )

        invoice_id = f"INV-{uuid.uuid4().hex[:10].upper()}"
        period_key = payload.period_key or _current_period_key()
        header = _create_balanced_journal(
            db,
            posting_reference=f"AR-INV-{payload.order_id}",
            period_key=period_key,
            source_process="ORDER_TO_CASH",
            business_key=invoice_id,
            lines=[
                (
                    "1100-ACCOUNTS-RECEIVABLE",
                    payload.amount_cents,
                    0,
                    f"AR receivable for {payload.order_id}",
                ),
                (
                    "4000-INDUSTRIAL-REVENUE",
                    0,
                    payload.amount_cents,
                    f"Recognized revenue for {payload.order_id}",
                ),
            ],
            status_val="POSTED",
        )
        invoice = SimInvoice(
            invoice_id=invoice_id,
            order_id=payload.order_id,
            payment_id=payload.payment_id,
            amount_cents=payload.amount_cents,
            currency=payload.currency.upper(),
            status="RECONCILED",
        )
        journal = SimJournalEntry(
            journal_entry_id=header.journal_id,
            invoice_id=invoice_id,
            debit_account="1100-ACCOUNTS-RECEIVABLE",
            credit_account="4000-INDUSTRIAL-REVENUE",
            amount_cents=payload.amount_cents,
            currency=payload.currency.upper(),
        )
        db.add(invoice)
        db.add(journal)
        db.commit()
        span.set_attribute("business.order_id", payload.order_id)
        span.set_attribute("business.invoice_id", invoice_id)
        return InvoiceOut(
            invoice_id=invoice_id,
            journal_entry_id=header.journal_id,
            order_id=payload.order_id,
            payment_id=payload.payment_id,
            amount_cents=payload.amount_cents,
            currency=payload.currency.upper(),
            status="RECONCILED",
        )


@app.get("/invoices", response_model=list[InvoiceOut])
def list_invoices(
    order_id: str | None = Query(default=None, max_length=80),
    db: Session = Depends(get_db),
) -> list[InvoiceOut]:
    stmt = select(SimInvoice)
    if order_id:
        stmt = stmt.where(SimInvoice.order_id == order_id)
    rows = db.scalars(stmt.order_by(desc(SimInvoice.created_at))).all()
    return [
        InvoiceOut(
            invoice_id=inv.invoice_id,
            journal_entry_id="",
            order_id=inv.order_id,
            payment_id=inv.payment_id,
            amount_cents=inv.amount_cents,
            currency=inv.currency,
            status=inv.status,
        )
        for inv in rows
    ]


@app.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: str, db: Session = Depends(get_db)) -> InvoiceOut:
    invoice = db.get(SimInvoice, invoice_id)
    if invoice is None:
        raise ServiceError(
            status_code=404,
            code="INVOICE_NOT_FOUND",
            message=f"Invoice '{invoice_id}' not found.",
        )
    return InvoiceOut(
        invoice_id=invoice.invoice_id,
        journal_entry_id="",
        order_id=invoice.order_id,
        payment_id=invoice.payment_id,
        amount_cents=invoice.amount_cents,
        currency=invoice.currency,
        status=invoice.status,
    )


# --- AP Three-Way Match & Supplier Ledger (P2P) ---
class ThreeWayMatchIn(BaseModel):
    po_id: str = Field(min_length=2, max_length=80)
    supplier_id: str = Field(min_length=2, max_length=80)
    sku: str = Field(min_length=2, max_length=60)
    po_qty: int = Field(ge=1)
    po_unit_price_cents: int = Field(ge=1)
    received_qty: int = Field(ge=0)
    billed_qty: int = Field(ge=1)
    billed_unit_price_cents: int = Field(ge=1)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    override_approved: bool = False


class ThreeWayMatchOut(BaseModel):
    supplier_invoice_id: str
    ap_id: str
    po_id: str
    match_status: str
    payable_status: str
    expected_amount_cents: int
    billed_total_cents: int
    variance_cents: int
    discrepancy_reason: str | None


@app.post(
    "/ap/three-way-match", response_model=ThreeWayMatchOut, status_code=status.HTTP_201_CREATED
)
def three_way_match(payload: ThreeWayMatchIn, db: Session = Depends(get_db)) -> ThreeWayMatchOut:
    """Compare PO vs Goods Receipt vs Supplier Invoice; block on discrepancy unless overridden."""
    with tracer.start_as_current_span("finance.ap_three_way_match") as span:
        span.set_attribute("business.po_id", payload.po_id)
        billed_total = payload.billed_qty * payload.billed_unit_price_cents
        expected_total = payload.received_qty * payload.po_unit_price_cents
        variance = billed_total - expected_total

        discrepancies: list[str] = []
        if payload.billed_qty > payload.received_qty:
            discrepancies.append(
                f"Billed qty ({payload.billed_qty}) exceeds received qty ({payload.received_qty})."
            )
        if payload.received_qty != payload.po_qty:
            discrepancies.append(
                f"Received qty ({payload.received_qty}) != PO qty ({payload.po_qty})."
            )
        if payload.billed_unit_price_cents != payload.po_unit_price_cents:
            discrepancies.append(
                f"Billed unit price ({payload.billed_unit_price_cents}) != "
                f"PO price ({payload.po_unit_price_cents})."
            )

        reason = "; ".join(discrepancies) if discrepancies else None
        has_discrepancy = bool(discrepancies)
        if has_discrepancy and not payload.override_approved:
            match_status = "VARIANCE_EXCEPTION"
            payable_status = "BLOCKED_VARIANCE"
        elif has_discrepancy and payload.override_approved:
            match_status = "OVERRIDE_APPROVED"
            payable_status = "OPEN"
        else:
            match_status = "MATCHED"
            payable_status = "OPEN"

        existing_ap = db.scalar(select(SimPayable).where(SimPayable.po_id == payload.po_id))
        if existing_ap is not None:
            inv_row = db.get(SimSupplierInvoice, existing_ap.supplier_invoice_id)
            if payload.override_approved and existing_ap.status == "BLOCKED_VARIANCE":
                existing_ap.status = "OPEN"
                if inv_row:
                    inv_row.match_status = "OVERRIDE_APPROVED"
                db.commit()
                db.refresh(existing_ap)
            return ThreeWayMatchOut(
                supplier_invoice_id=existing_ap.supplier_invoice_id,
                ap_id=existing_ap.ap_id,
                po_id=existing_ap.po_id,
                match_status=inv_row.match_status if inv_row else match_status,
                payable_status=existing_ap.status,
                expected_amount_cents=expected_total,
                billed_total_cents=existing_ap.amount_cents,
                variance_cents=variance,
                discrepancy_reason=inv_row.discrepancy_reason if inv_row else reason,
            )

        sinv_id = f"SINV-{uuid.uuid4().hex[:10].upper()}"
        ap_id = f"AP-{uuid.uuid4().hex[:10].upper()}"
        db.add(
            SimSupplierInvoice(
                supplier_invoice_id=sinv_id,
                po_id=payload.po_id,
                supplier_id=payload.supplier_id,
                sku=payload.sku,
                billed_qty=payload.billed_qty,
                billed_unit_price_cents=payload.billed_unit_price_cents,
                billed_total_cents=billed_total,
                match_status=match_status,
                discrepancy_reason=reason,
            )
        )
        db.add(
            SimPayable(
                ap_id=ap_id,
                po_id=payload.po_id,
                supplier_invoice_id=sinv_id,
                supplier_id=payload.supplier_id,
                amount_cents=billed_total,
                currency=payload.currency.upper(),
                status=payable_status,
            )
        )
        db.commit()

        if payable_status == "BLOCKED_VARIANCE":
            raise ServiceError(
                status_code=409,
                code="THREE_WAY_MATCH_VARIANCE",
                message=reason or "Three-way match discrepancy detected.",
                details={
                    "ap_id": ap_id,
                    "supplier_invoice_id": sinv_id,
                    "variance_cents": variance,
                },
            )

        return ThreeWayMatchOut(
            supplier_invoice_id=sinv_id,
            ap_id=ap_id,
            po_id=payload.po_id,
            match_status=match_status,
            payable_status=payable_status,
            expected_amount_cents=expected_total,
            billed_total_cents=billed_total,
            variance_cents=variance,
            discrepancy_reason=reason,
        )


class APSettleLedgerIn(BaseModel):
    settlement_id: str = Field(min_length=2, max_length=80)
    period_key: str | None = Field(default=None, max_length=40)


@app.post("/ap/{ap_id}/settle-ledger")
def settle_payable_ledger(
    ap_id: str, payload: APSettleLedgerIn, db: Session = Depends(get_db)
) -> dict[str, Any]:
    with tracer.start_as_current_span("finance.post_ap_settlement"):
        payable = db.get(SimPayable, ap_id)
        if payable is None:
            raise ServiceError(
                status_code=404, code="PAYABLE_NOT_FOUND", message=f"Payable '{ap_id}' not found."
            )
        if payable.status == "BLOCKED_VARIANCE":
            raise ServiceError(
                status_code=409,
                code="PAYABLE_BLOCKED_VARIANCE",
                message="Cannot post AP settlement while payable is blocked on three-way variance.",
            )
        if payable.status == "PAID":
            existing_j = db.scalar(
                select(SimJournalHeader).where(
                    SimJournalHeader.posting_reference == f"AP-SETTLE-{ap_id}"
                )
            )
            return {
                "ap_id": payable.ap_id,
                "status": payable.status,
                "journal_id": existing_j.journal_id if existing_j else "",
            }

        period_key = payload.period_key or _current_period_key()
        header = _create_balanced_journal(
            db,
            posting_reference=f"AP-SETTLE-{ap_id}",
            period_key=period_key,
            source_process="PROCURE_TO_PAY",
            business_key=payable.po_id,
            lines=[
                ("2000-ACCOUNTS-PAYABLE", payable.amount_cents, 0, f"Clear AP for {payable.po_id}"),
                (
                    "1000-CASH-OPERATING",
                    0,
                    payable.amount_cents,
                    f"Pay supplier {payable.supplier_id}",
                ),
            ],
            status_val="POSTED",
        )
        payable.status = "PAID"
        payable.settlement_id = payload.settlement_id
        db.commit()
        return {"ap_id": payable.ap_id, "status": payable.status, "journal_id": header.journal_id}


@app.get("/ap/payables")
def list_payables(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.scalars(select(SimPayable).order_by(desc(SimPayable.created_at)).limit(50)).all()
    return [
        {
            "ap_id": p.ap_id,
            "po_id": p.po_id,
            "supplier_invoice_id": p.supplier_invoice_id,
            "supplier_id": p.supplier_id,
            "amount_cents": p.amount_cents,
            "status": p.status,
            "settlement_id": p.settlement_id,
        }
        for p in rows
    ]


# --- Manufacturing Costing (M2P) ---
class ProductionCostingIn(BaseModel):
    production_order_id: str = Field(min_length=2, max_length=80)
    sku: str = Field(min_length=2, max_length=60)
    total_cost_cents: int = Field(ge=1)
    period_key: str | None = Field(default=None, max_length=40)


@app.post("/costing/production", status_code=status.HTTP_201_CREATED)
def post_production_costing(
    payload: ProductionCostingIn, db: Session = Depends(get_db)
) -> dict[str, Any]:
    with tracer.start_as_current_span("finance.post_production_costing"):
        period_key = payload.period_key or _current_period_key()
        header = _create_balanced_journal(
            db,
            posting_reference=f"M2P-COST-{payload.production_order_id}",
            period_key=period_key,
            source_process="PLAN_TO_PRODUCE",
            business_key=payload.production_order_id,
            lines=[
                (
                    "1400-FINISHED-GOODS-INVENTORY",
                    payload.total_cost_cents,
                    0,
                    f"Capitalize finished goods {payload.sku}",
                ),
                (
                    "1350-WORK-IN-PROGRESS",
                    0,
                    payload.total_cost_cents,
                    f"Absorb WIP for {payload.production_order_id}",
                ),
            ],
            status_val="POSTED",
        )
        db.commit()
        return {
            "journal_id": header.journal_id,
            "production_order_id": payload.production_order_id,
            "total_cost_cents": payload.total_cost_cents,
            "period_key": period_key,
        }


# --- General Ledger, Reconciliation & Period-End Close (R2R) ---
class JournalLineIn(BaseModel):
    account_code: str = Field(min_length=3, max_length=80)
    debit_cents: int = Field(default=0, ge=0)
    credit_cents: int = Field(default=0, ge=0)
    description: str = Field(default="", max_length=200)


class JournalCreateIn(BaseModel):
    posting_reference: str = Field(min_length=3, max_length=120)
    period_key: str = Field(default_factory=_current_period_key, max_length=40)
    source_process: str = Field(default="RECORD_TO_REPORT", max_length=40)
    business_key: str = Field(min_length=2, max_length=80)
    post_immediately: bool = True
    lines: list[JournalLineIn] = Field(min_length=2, max_length=50)


@app.post("/ledger/journals", status_code=status.HTTP_201_CREATED)
def create_journal(payload: JournalCreateIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    with tracer.start_as_current_span("finance.create_journal"):
        header = _create_balanced_journal(
            db,
            posting_reference=payload.posting_reference,
            period_key=payload.period_key,
            source_process=payload.source_process,
            business_key=payload.business_key,
            lines=[
                (ln.account_code, ln.debit_cents, ln.credit_cents, ln.description)
                for ln in payload.lines
            ],
            status_val="POSTED" if payload.post_immediately else "UNPOSTED",
        )
        db.commit()
        return {
            "journal_id": header.journal_id,
            "posting_reference": header.posting_reference,
            "period_key": header.period_key,
            "status": header.status,
            "total_debit_cents": header.total_debit_cents,
            "total_credit_cents": header.total_credit_cents,
        }


@app.post("/ledger/journals/{journal_id}/post")
def post_journal(journal_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    header = db.get(SimJournalHeader, journal_id)
    if header is None:
        raise ServiceError(
            status_code=404, code="JOURNAL_NOT_FOUND", message=f"Journal '{journal_id}' not found."
        )
    if header.total_debit_cents != header.total_credit_cents:
        raise ServiceError(
            status_code=422,
            code="UNBALANCED_JOURNAL",
            message="Cannot post unbalanced journal.",
        )
    if header.status == "UNPOSTED":
        header.status = "POSTED"
        header.posted_at = _utc_now()
        db.commit()
    return {"journal_id": header.journal_id, "status": header.status}


@app.post("/ledger/reconcile")
def reconcile_period(
    period_key: str = Query(default_factory=_current_period_key),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    with tracer.start_as_current_span("finance.reconcile_period"):
        headers = db.scalars(
            select(SimJournalHeader).where(SimJournalHeader.period_key == period_key)
        ).all()
        exceptions: list[dict[str, Any]] = []
        unposted_ids: list[str] = []

        for hdr in headers:
            lines = db.scalars(
                select(SimJournalLine).where(SimJournalLine.journal_id == hdr.journal_id)
            ).all()
            d_sum = sum(ln.debit_cents for ln in lines)
            c_sum = sum(ln.credit_cents for ln in lines)
            if d_sum != c_sum or hdr.total_debit_cents != hdr.total_credit_cents:
                exceptions.append(
                    {
                        "type": "UNBALANCED_JOURNAL",
                        "journal_id": hdr.journal_id,
                        "debit_cents": d_sum,
                        "credit_cents": c_sum,
                    }
                )
            if hdr.status == "UNPOSTED":
                unposted_ids.append(hdr.journal_id)
                exceptions.append({"type": "UNPOSTED_JOURNAL", "journal_id": hdr.journal_id})

        blocked_ap = db.scalars(
            select(SimPayable).where(SimPayable.status == "BLOCKED_VARIANCE")
        ).all()
        for ap in blocked_ap:
            exceptions.append(
                {
                    "type": "BLOCKED_AP_VARIANCE",
                    "ap_id": ap.ap_id,
                    "po_id": ap.po_id,
                }
            )

        period = db.get(SimAccountingPeriod, period_key)
        if period is None:
            period = SimAccountingPeriod(period_key=period_key, status="OPEN")
            db.add(period)

        clean = len(exceptions) == 0
        if clean:
            for hdr in headers:
                if hdr.status == "POSTED":
                    hdr.status = "RECONCILED"
            period.reconciled_at = _utc_now()
            period.notes = f"Clean reconciliation across {len(headers)} journals."
        else:
            period.notes = f"{len(exceptions)} reconciliation exception(s) found."
        db.commit()

        return {
            "period_key": period_key,
            "reconciled": clean,
            "journals_checked": len(headers),
            "unposted_count": len(unposted_ids),
            "exception_count": len(exceptions),
            "exceptions": exceptions,
        }


@app.post("/ledger/periods/{period_key}/close")
def close_period(period_key: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    with tracer.start_as_current_span("finance.close_period"):
        rec = reconcile_period(period_key=period_key, db=db)
        if not rec["reconciled"]:
            raise ServiceError(
                status_code=409,
                code="PERIOD_CLOSE_BLOCKED",
                message=(
                    f"Cannot close period '{period_key}': "
                    f"{rec['exception_count']} unresolved reconciliation exception(s)."
                ),
                details={"exceptions": rec["exceptions"]},
            )
        period = db.get(SimAccountingPeriod, period_key)
        assert period is not None
        period.status = "CLOSED"
        period.closed_at = _utc_now()
        db.commit()
        return {
            "period_key": period.period_key,
            "status": period.status,
            "journals_reconciled": rec["journals_checked"],
            "closed_at": period.closed_at.isoformat() if period.closed_at else None,
        }


@app.post("/ledger/periods/{period_key}/reopen")
def reopen_period(period_key: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Reopen a CLOSED sandbox accounting period (e.g. after R2R close demo or reset)."""
    period = db.get(SimAccountingPeriod, period_key)
    if period is None:
        period = SimAccountingPeriod(period_key=period_key, status="OPEN")
        db.add(period)
    else:
        period.status = "OPEN"
        period.closed_at = None
    db.commit()
    return {"period_key": period.period_key, "status": period.status}


@app.get("/ledger/reports/{period_key}")
def get_period_financial_report(period_key: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    period = db.get(SimAccountingPeriod, period_key)
    headers = db.scalars(
        select(SimJournalHeader).where(SimJournalHeader.period_key == period_key)
    ).all()
    journal_ids = [h.journal_id for h in headers]
    trial_balance: dict[str, dict[str, int]] = {}
    if journal_ids:
        lines = db.scalars(
            select(SimJournalLine).where(SimJournalLine.journal_id.in_(journal_ids))
        ).all()
        for ln in lines:
            acct = trial_balance.setdefault(ln.account_code, {"debit_cents": 0, "credit_cents": 0})
            acct["debit_cents"] += ln.debit_cents
            acct["credit_cents"] += ln.credit_cents

    total_debits = sum(v["debit_cents"] for v in trial_balance.values())
    total_credits = sum(v["credit_cents"] for v in trial_balance.values())
    return {
        "period_key": period_key,
        "period_status": period.status if period else "OPEN",
        "journal_count": len(headers),
        "unposted_count": sum(1 for h in headers if h.status == "UNPOSTED"),
        "total_debit_cents": total_debits,
        "total_credit_cents": total_credits,
        "balanced": total_debits == total_credits,
        "trial_balance": trial_balance,
    }
