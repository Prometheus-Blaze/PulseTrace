"""Finance & Accounting Service (port 8106): invoicing & double-entry ledger reconciliation."""

import uuid

from fastapi import Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from simulator.common.app_factory import create_simulator_app
from simulator.common.db import SimInvoice, SimJournalEntry, get_sim_db
from simulator.common.errors import ServiceError

app, tracer = create_simulator_app(
    service_name="finance-service",
    title="Northstar Finance & Accounting Service",
    description="Generates customer invoices and balanced accounting reconciliation entries.",
)


class InvoiceCreateIn(BaseModel):
    order_id: str = Field(min_length=2, max_length=80)
    payment_id: str = Field(min_length=2, max_length=80)
    amount_cents: int = Field(ge=1)
    currency: str = Field(default="USD", min_length=3, max_length=3)


class InvoiceOut(BaseModel):
    invoice_id: str
    journal_entry_id: str
    order_id: str
    payment_id: str
    amount_cents: int
    currency: str
    status: str


@app.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(payload: InvoiceCreateIn, db: Session = Depends(get_sim_db)) -> InvoiceOut:
    with tracer.start_as_current_span("finance.invoice_and_reconcile") as span:
        invoice_id = f"INV-{uuid.uuid4().hex[:10].upper()}"
        journal_entry_id = f"JRN-{uuid.uuid4().hex[:10].upper()}"
        invoice = SimInvoice(
            invoice_id=invoice_id,
            order_id=payload.order_id,
            payment_id=payload.payment_id,
            amount_cents=payload.amount_cents,
            currency=payload.currency.upper(),
            status="RECONCILED",
        )
        journal = SimJournalEntry(
            journal_entry_id=journal_entry_id,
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
            journal_entry_id=journal_entry_id,
            order_id=payload.order_id,
            payment_id=payload.payment_id,
            amount_cents=payload.amount_cents,
            currency=payload.currency.upper(),
            status="RECONCILED",
        )


@app.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: str, db: Session = Depends(get_sim_db)) -> InvoiceOut:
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
