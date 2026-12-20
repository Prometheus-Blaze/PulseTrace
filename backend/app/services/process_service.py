from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from backend.app.core.errors import NotFoundError
from backend.app.db.base import utc_now
from backend.app.db.models import (
    BusinessProcess,
    ConfigItem,
    ProcessStageEvent,
    ProcessTransaction,
)
from backend.app.schemas.process import (
    BusinessProcessOut,
    ProcessStageOut,
    ProcessTransactionDetailOut,
    ProcessTransactionOut,
    StageEventIn,
    StageEventOut,
)


def list_processes(db: Session, *, organization_id: int) -> list[BusinessProcessOut]:
    processes = db.scalars(
        select(BusinessProcess)
        .options(selectinload(BusinessProcess.stages))
        .where(BusinessProcess.organization_id == organization_id)
        .order_by(BusinessProcess.id)
    ).all()
    ci_id_to_key = {
        row.id: row.ci_key
        for row in db.scalars(
            select(ConfigItem).where(ConfigItem.organization_id == organization_id)
        ).all()
    }

    counts_rows = db.execute(
        select(
            ProcessTransaction.process_id,
            ProcessTransaction.status,
            func.count(ProcessTransaction.id),
        )
        .where(ProcessTransaction.organization_id == organization_id)
        .group_by(ProcessTransaction.process_id, ProcessTransaction.status)
    ).all()
    counts_by_proc: dict[int, dict[str, int]] = {}
    for proc_id, status, cnt in counts_rows:
        counts_by_proc.setdefault(proc_id, {})[status] = int(cnt)

    result: list[BusinessProcessOut] = []
    for proc in processes:
        stages = [
            ProcessStageOut(
                stage_order=s.stage_order,
                stage_code=s.stage_code,
                name=s.name,
                responsible_ci_key=ci_id_to_key.get(s.responsible_ci_id)
                if s.responsible_ci_id
                else None,
                description=s.description,
            )
            for s in sorted(proc.stages, key=lambda x: x.stage_order)
        ]
        result.append(
            BusinessProcessOut(
                code=proc.code,
                name=proc.name,
                template_type=proc.template_type,
                description=proc.description,
                is_live=proc.is_live,
                sla_target_seconds=proc.sla_target_seconds,
                stages=stages,
                transaction_counts=counts_by_proc.get(proc.id, {}),
            )
        )
    return result


def record_stage_event(
    db: Session,
    *,
    organization_id: int,
    payload: StageEventIn,
) -> ProcessTransactionDetailOut:
    """Create or update a synthetic business transaction and append one stage event."""
    proc = db.scalar(
        select(BusinessProcess).where(
            BusinessProcess.organization_id == organization_id,
            BusinessProcess.code == payload.process_code,
        )
    )
    if proc is None:
        raise NotFoundError("BusinessProcess", payload.process_code)

    now = payload.occurred_at or utc_now()
    tx = db.scalar(
        select(ProcessTransaction).where(
            ProcessTransaction.organization_id == organization_id,
            ProcessTransaction.transaction_key == payload.transaction_key,
        )
    )
    if tx is None:
        tx = ProcessTransaction(
            organization_id=organization_id,
            process_id=proc.id,
            transaction_key=payload.transaction_key,
            order_id=payload.order_id,
            invoice_id=payload.invoice_id,
            payment_id=payload.payment_id,
            shipment_id=payload.shipment_id,
            purchase_order_id=payload.purchase_order_id,
            production_order_id=payload.production_order_id,
            period_key=payload.period_key,
            integration_message_id=payload.integration_message_id,
            trace_id=payload.trace_id,
            customer_ref=payload.customer_ref,
            currency=payload.currency,
            amount_cents=payload.amount_cents or 0,
            status=payload.transaction_status or "IN_PROGRESS",
            current_stage_code=payload.stage_code,
            failure_reason=payload.failure_reason,
            started_at=now,
            updated_at=now,
        )
        db.add(tx)
        db.flush()
    else:
        for field in (
            "order_id",
            "invoice_id",
            "payment_id",
            "shipment_id",
            "purchase_order_id",
            "production_order_id",
            "period_key",
            "integration_message_id",
            "trace_id",
            "customer_ref",
            "failure_reason",
        ):
            val = getattr(payload, field)
            if val is not None:
                setattr(tx, field, val)
        if payload.amount_cents is not None:
            tx.amount_cents = payload.amount_cents
        if payload.transaction_status is not None:
            tx.status = payload.transaction_status
            if payload.transaction_status in {"COMPLETED", "FAILED", "COMPENSATED"}:
                tx.completed_at = now
        tx.current_stage_code = payload.stage_code
        tx.updated_at = now

    event = ProcessStageEvent(
        transaction_id=tx.id,
        stage_code=payload.stage_code,
        ci_key=payload.ci_key,
        status=payload.status,
        trace_id=payload.trace_id or tx.trace_id,
        span_id=payload.span_id,
        duration_ms=payload.duration_ms,
        message=payload.message,
        payload_json=payload.payload_json,
        occurred_at=now,
    )
    db.add(event)
    db.commit()

    return get_transaction_detail(
        db, organization_id=organization_id, transaction_key=tx.transaction_key
    )


def list_transactions(
    db: Session,
    *,
    organization_id: int,
    process_code: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> list[ProcessTransactionOut]:
    stmt = select(ProcessTransaction).where(ProcessTransaction.organization_id == organization_id)
    if process_code:
        proc = db.scalar(
            select(BusinessProcess).where(
                BusinessProcess.organization_id == organization_id,
                BusinessProcess.code == process_code,
            )
        )
        if proc is None:
            raise NotFoundError("BusinessProcess", process_code)
        stmt = stmt.where(ProcessTransaction.process_id == proc.id)
    if status:
        stmt = stmt.where(ProcessTransaction.status == status)
    stmt = stmt.order_by(desc(ProcessTransaction.started_at), desc(ProcessTransaction.id)).limit(
        limit
    )
    return [ProcessTransactionOut.model_validate(row) for row in db.scalars(stmt).all()]


def search_transactions(
    db: Session, *, organization_id: int, query: str, limit: int = 25
) -> list[ProcessTransactionOut]:
    """Search by order, invoice, payment, shipment, PO, integration-message, or trace ID."""
    term = query.strip()
    if not term:
        return []
    like_term = f"%{term}%"
    stmt = (
        select(ProcessTransaction)
        .where(
            ProcessTransaction.organization_id == organization_id,
            or_(
                ProcessTransaction.transaction_key.ilike(like_term),
                ProcessTransaction.order_id.ilike(like_term),
                ProcessTransaction.invoice_id.ilike(like_term),
                ProcessTransaction.payment_id.ilike(like_term),
                ProcessTransaction.shipment_id.ilike(like_term),
                ProcessTransaction.purchase_order_id.ilike(like_term),
                ProcessTransaction.production_order_id.ilike(like_term),
                ProcessTransaction.period_key.ilike(like_term),
                ProcessTransaction.integration_message_id.ilike(like_term),
                ProcessTransaction.trace_id.ilike(like_term),
                ProcessTransaction.customer_ref.ilike(like_term),
            ),
        )
        .order_by(desc(ProcessTransaction.started_at))
        .limit(limit)
    )
    return [ProcessTransactionOut.model_validate(row) for row in db.scalars(stmt).all()]


def get_transaction_detail(
    db: Session, *, organization_id: int, transaction_key: str
) -> ProcessTransactionDetailOut:
    tx = db.scalar(
        select(ProcessTransaction)
        .options(selectinload(ProcessTransaction.events))
        .where(
            ProcessTransaction.organization_id == organization_id,
            ProcessTransaction.transaction_key == transaction_key,
        )
    )
    if tx is None:
        raise NotFoundError("ProcessTransaction", transaction_key)
    proc = db.get(BusinessProcess, tx.process_id)
    base = ProcessTransactionOut.model_validate(tx).model_dump()
    return ProcessTransactionDetailOut(
        **base,
        process_code=proc.code if proc else "UNKNOWN",
        events=[StageEventOut.model_validate(ev) for ev in tx.events],
    )
