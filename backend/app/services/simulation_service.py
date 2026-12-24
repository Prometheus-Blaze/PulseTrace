"""Simulation traffic controller and sandbox fault-injection orchestrator."""

from __future__ import annotations

import logging
import random
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from analytics.detector import detect_service_anomalies
from backend.app.core.config import get_settings
from backend.app.db.models import (
    Alert,
    AuditEvent,
    EvaluationGroundTruth,
    FaultInjection,
    Incident,
    SimulationRun,
)
from backend.app.db.session import SessionLocal
from backend.app.services.incident_service import correlate_anomalies_to_incidents
from backend.app.services.serverless_demo import run_serverless_demo_burst
from simulator.common.config import get_sim_settings
from simulator.common.fault_hooks import SUPPORTED_FAULT_TYPES

logger = logging.getLogger("pulsetrace.simulation")


def get_service_url_map() -> dict[str, str]:
    s = get_sim_settings()
    return {
        "api-gateway": s.api_gateway_url,
        "order-service": s.order_service_url,
        "inventory-service": s.inventory_service_url,
        "payment-service": s.payment_service_url,
        "warehouse-service": s.warehouse_service_url,
        "finance-service": s.finance_service_url,
        "customer-portal": s.customer_portal_url,
        "procurement-service": s.procurement_service_url,
        "integration-gateway": s.integration_gateway_url,
        "notification-service": s.notification_service_url,
        "job-scheduler": s.job_scheduler_url,
        "analytics-service": s.analytics_service_url,
        "manufacturing-service": s.manufacturing_service_url,
    }


def _record_audit(
    db: Session,
    organization_id: int,
    *,
    actor: str,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict[str, Any],
) -> None:
    db.add(
        AuditEvent(
            organization_id=organization_id,
            actor_type="user",
            actor_id=actor,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details_json=details,
        )
    )


def reconcile_expired_faults(db: Session, organization_id: int) -> int:
    now = datetime.now(UTC)
    active_rows = db.scalars(
        select(FaultInjection).where(
            FaultInjection.organization_id == organization_id,
            FaultInjection.active.is_(True),
        )
    ).all()
    expired_count = 0
    for row in active_rows:
        exp = (
            row.expires_at.replace(tzinfo=UTC) if row.expires_at.tzinfo is None else row.expires_at
        )
        if exp <= now:
            row.active = False
            row.auto_rolled_back = True
            row.deactivated_at = now
            expired_count += 1
    if expired_count:
        db.commit()
    return expired_count


def inject_fault(
    db: Session,
    organization_id: int,
    *,
    target_service: str,
    fault_type: str,
    intensity: float,
    ttl_seconds: int = 120,
    experiment_id: str | None = None,
    params: dict[str, Any] | None = None,
    actor: str = "operator@northstar.sim",
) -> dict[str, Any]:
    if fault_type not in SUPPORTED_FAULT_TYPES:
        raise HTTPException(status_code=422, detail=f"Unsupported fault_type: {fault_type}")
    url_map = get_service_url_map()
    if target_service not in url_map:
        raise HTTPException(status_code=422, detail=f"Unknown target_service: {target_service}")

    reconcile_expired_faults(db, organization_id)
    bounded_ttl = max(5, min(int(ttl_seconds), 900))
    now = datetime.now(UTC)
    fault_id = f"FLT-{now.strftime('%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
    target_url = url_map[target_service]

    delivered = False
    delivery_error: str | None = None
    if get_settings().serverless_demo_mode:
        delivered = True
    else:
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.post(
                    f"{target_url}/admin/faults",
                    json={
                        "fault_id": fault_id,
                        "fault_type": fault_type,
                        "intensity": intensity,
                        "ttl_seconds": bounded_ttl,
                        "params": params or {},
                    },
                )
                delivered = resp.status_code < 300
                if not delivered:
                    delivery_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
        except httpx.HTTPError as exc:
            delivery_error = str(exc)

    row = FaultInjection(
        organization_id=organization_id,
        fault_id=fault_id,
        experiment_id=experiment_id,
        target_service=target_service,
        fault_type=fault_type,
        intensity=float(intensity),
        params_json={
            **(params or {}),
            "delivered_to_service": delivered,
            "delivery_error": delivery_error,
        },
        active=True,
        auto_rolled_back=False,
        started_at=now,
        expires_at=now + timedelta(seconds=bounded_ttl),
        created_by=actor,
    )
    db.add(row)
    _record_audit(
        db,
        organization_id,
        actor=actor,
        action="FAULT_INJECTED",
        resource_type="fault_injection",
        resource_id=fault_id,
        details={
            "target_service": target_service,
            "fault_type": fault_type,
            "intensity": intensity,
            "ttl_seconds": bounded_ttl,
            "delivered": delivered,
            "experiment_id": experiment_id,
        },
    )
    db.commit()
    db.refresh(row)
    return {
        "fault": row,
        "delivered_to_service": delivered,
        "delivery_error": delivery_error,
    }


def deactivate_fault(
    db: Session,
    organization_id: int,
    fault_id: str,
    *,
    actor: str = "operator@northstar.sim",
) -> FaultInjection:
    row = db.scalar(
        select(FaultInjection).where(
            FaultInjection.organization_id == organization_id,
            FaultInjection.fault_id == fault_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Fault {fault_id} not found.")

    if not get_settings().serverless_demo_mode:
        url_map = get_service_url_map()
        target_url = url_map.get(row.target_service)
        if target_url:
            try:
                with httpx.Client(timeout=2.5) as client:
                    client.delete(f"{target_url}/admin/faults/{fault_id}")
            except httpx.HTTPError:
                pass

    row.active = False
    row.deactivated_at = datetime.now(UTC)
    _record_audit(
        db,
        organization_id,
        actor=actor,
        action="FAULT_DEACTIVATED",
        resource_type="fault_injection",
        resource_id=fault_id,
        details={"target_service": row.target_service, "fault_type": row.fault_type},
    )
    db.commit()
    db.refresh(row)
    return row


def reset_all_faults(
    db: Session,
    organization_id: int,
    *,
    actor: str = "operator@northstar.sim",
) -> int:
    now = datetime.now(UTC)
    active_rows = db.scalars(
        select(FaultInjection).where(
            FaultInjection.organization_id == organization_id,
            FaultInjection.active.is_(True),
        )
    ).all()
    url_map = get_service_url_map()
    target_urls = (
        [url_map[r.target_service] for r in active_rows if r.target_service in url_map]
        if active_rows
        else []
    )
    if target_urls:

        def _clear_url(svc_url: str) -> None:
            try:
                with httpx.Client(timeout=0.8) as client:
                    client.delete(f"{svc_url}/admin/faults")
            except httpx.HTTPError:
                pass

        with ThreadPoolExecutor(max_workers=min(len(target_urls), 6)) as pool:
            list(pool.map(_clear_url, set(target_urls)))

    for row in active_rows:
        row.active = False
        row.deactivated_at = now
    _record_audit(
        db,
        organization_id,
        actor=actor,
        action="FAULT_EMERGENCY_RESET",
        resource_type="fault_injection",
        resource_id="ALL",
        details={"deactivated_count": len(active_rows)},
    )
    db.commit()
    return len(active_rows)


class SimulationController:
    """Lightweight single-process background traffic driver for the 8 GB Windows host."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._active_run_key: str | None = None

    def start(
        self,
        db: Session,
        organization_id: int,
        *,
        name: str = "Northstar Live Simulation",
        process_code: str = "ORDER_TO_CASH",
        orders_per_minute: float = 18.0,
        concurrency: int = 2,
        duration_seconds: int = 120,
        random_seed: int = 42,
        min_amount: float = 150.0,
        max_amount: float = 1500.0,
        failure_probability: float = 0.0,
        participating_services: list[str] | None = None,
        actor: str = "operator@northstar.sim",
    ) -> SimulationRun:
        with self._lock:
            self._stop_worker_locked()
            # Mark any leftover RUNNING/PAUSED runs as STOPPED
            prev_runs = db.scalars(
                select(SimulationRun).where(
                    SimulationRun.organization_id == organization_id,
                    SimulationRun.status.in_(["RUNNING", "PAUSED"]),
                )
            ).all()
            now = datetime.now(UTC)
            for pr in prev_runs:
                pr.status = "STOPPED"
                pr.ended_at = now

            run_key = f"SIM-{now.strftime('%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
            bounded_rate = max(1.0, min(float(orders_per_minute), 120.0))
            bounded_conc = max(1, min(int(concurrency), 4))
            bounded_dur = max(10, min(int(duration_seconds), 1800))

            run = SimulationRun(
                organization_id=organization_id,
                run_key=run_key,
                name=name,
                process_code=process_code,
                status="RUNNING",
                orders_per_minute=bounded_rate,
                concurrency=bounded_conc,
                duration_seconds=bounded_dur,
                random_seed=random_seed,
                min_amount=min_amount,
                max_amount=max_amount,
                failure_probability=max(0.0, min(float(failure_probability), 1.0)),
                participating_services_json=participating_services
                or [
                    "api-gateway",
                    "order-service",
                    "inventory-service",
                    "payment-service",
                    "warehouse-service",
                    "finance-service",
                ],
                stats_json={
                    "generated": 0,
                    "succeeded": 0,
                    "failed": 0,
                    "avg_latency_ms": 0.0,
                    "last_error": None,
                },
                started_at=now,
            )
            db.add(run)
            _record_audit(
                db,
                organization_id,
                actor=actor,
                action="SIMULATION_STARTED",
                resource_type="simulation_run",
                resource_id=run_key,
                details={
                    "process_code": process_code,
                    "orders_per_minute": bounded_rate,
                    "concurrency": bounded_conc,
                    "duration_seconds": bounded_dur,
                    "random_seed": random_seed,
                },
            )
            db.commit()
            db.refresh(run)

            if get_settings().serverless_demo_mode:
                burst_stats = run_serverless_demo_burst(db, organization_id, run, count=8)
                run.stats_json = burst_stats
                run.status = "COMPLETED"
                run.ended_at = datetime.now(UTC)
                db.commit()
                db.refresh(run)
                return run

            self._stop_event.clear()
            self._pause_event.clear()
            self._active_run_key = run_key
            self._thread = threading.Thread(
                target=self._worker_loop,
                args=(organization_id, run_key),
                daemon=True,
                name=f"sim-worker-{run_key}",
            )
            self._thread.start()
            return run

    def pause(self, db: Session, organization_id: int) -> SimulationRun:
        run = self._get_latest_active_run(db, organization_id)
        self._pause_event.set()
        run.status = "PAUSED"
        run.paused_at = datetime.now(UTC)
        db.commit()
        db.refresh(run)
        return run

    def resume(self, db: Session, organization_id: int) -> SimulationRun:
        run = self._get_latest_active_run(db, organization_id)
        self._pause_event.clear()
        run.status = "RUNNING"
        db.commit()
        db.refresh(run)
        return run

    def stop(self, db: Session, organization_id: int) -> SimulationRun:
        with self._lock:
            self._stop_worker_locked()
        run = db.scalar(
            select(SimulationRun)
            .where(SimulationRun.organization_id == organization_id)
            .order_by(desc(SimulationRun.created_at))
        )
        if run is None:
            raise HTTPException(status_code=404, detail="No simulation run found.")
        if run.status in {"RUNNING", "PAUSED"}:
            run.status = "STOPPED"
            run.ended_at = datetime.now(UTC)
            db.commit()
            db.refresh(run)
        return run

    def reset(self, db: Session, organization_id: int) -> dict[str, Any]:
        with self._lock:
            self._stop_worker_locked()
        now = datetime.now(UTC)
        runs = db.scalars(
            select(SimulationRun).where(
                SimulationRun.organization_id == organization_id,
                SimulationRun.status.in_(["RUNNING", "PAUSED"]),
            )
        ).all()
        for r in runs:
            r.status = "STOPPED"
            r.ended_at = now
        cleared_faults = reset_all_faults(db, organization_id)
        # Resolve open sandbox alerts & incidents on explicit reset while preserving full DB history
        open_alerts = db.scalars(
            select(Alert).where(
                Alert.organization_id == organization_id,
                Alert.status != "resolved",
            )
        ).all()
        for al in open_alerts:
            al.status = "resolved"
            al.resolved_at = now
        open_incidents = db.scalars(
            select(Incident).where(
                Incident.organization_id == organization_id,
                Incident.status.notin_(["Resolved", "Closed"]),
            )
        ).all()
        for inc in open_incidents:
            inc.status = "Resolved"
            inc.resolved_at = now
            if not inc.resolution_summary:
                inc.resolution_summary = "Resolved on sandbox environment reset."
        stale_exps = db.scalars(
            select(EvaluationGroundTruth).where(
                EvaluationGroundTruth.organization_id == organization_id,
                EvaluationGroundTruth.status == "RUNNING",
            )
        ).all()
        for ex in stale_exps:
            ex.status = "CANCELLED"
            ex.completed_at = now
        # Reopen current accounting period if closed by a prior R2R close run
        settings = get_sim_settings()
        period_key = f"{now.year:04d}-{now.month:02d}"
        try:
            with httpx.Client(timeout=2.0) as client:
                client.post(f"{settings.finance_service_url}/ledger/periods/{period_key}/reopen")
        except httpx.HTTPError:
            pass
        db.commit()
        return {"stopped_runs": len(runs), "cleared_faults": cleared_faults}

    def _get_latest_active_run(self, db: Session, organization_id: int) -> SimulationRun:
        run = db.scalar(
            select(SimulationRun)
            .where(
                SimulationRun.organization_id == organization_id,
                SimulationRun.status.in_(["RUNNING", "PAUSED"]),
            )
            .order_by(desc(SimulationRun.created_at))
        )
        if run is None:
            raise HTTPException(status_code=404, detail="No active simulation run.")
        return run

    def _stop_worker_locked(self) -> None:
        self._stop_event.set()
        self._pause_event.clear()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._active_run_key = None

    def _worker_loop(self, organization_id: int, run_key: str) -> None:
        rng = random.Random(42)
        settings = get_sim_settings()
        gateway_url = settings.api_gateway_url
        skus = ["NS-HYD-100", "NS-SRV-210", "NS-SNS-305", "NS-PLC-420", "NS-CPL-512"]
        customers = [
            "CUST-APEX-MFG",
            "CUST-BOREAL-ENG",
            "CUST-HELIX-AUTO",
            "CUST-KESTREL-IND",
            "CUST-ORION-ROBOTICS",
        ]

        with SessionLocal() as db:
            run = db.scalar(
                select(SimulationRun).where(
                    SimulationRun.organization_id == organization_id,
                    SimulationRun.run_key == run_key,
                )
            )
            if run is None:
                return
            rng = random.Random(run.random_seed)
            interval_s = max(0.35, 60.0 / max(run.orders_per_minute, 1.0))
            deadline = time.monotonic() + run.duration_seconds
            conc = max(1, min(run.concurrency, 4))
            fail_prob = float(run.failure_probability)

        latencies: list[float] = []
        generated = 0
        succeeded = 0
        failed = 0
        last_error: str | None = None
        last_detect_ts = time.monotonic()

        def _send_one(idx: int) -> tuple[bool, float, str | None]:
            t0 = time.perf_counter()
            headers: dict[str, str] = {}
            if rng.random() < fail_prob:
                headers["X-Sim-Fault"] = "warehouse_error"
            payload = {
                "order_id": f"ORD-{run_key[-6:]}-{idx:04d}",
                "customer_ref": rng.choice(customers),
                "currency": "USD",
                "items": [{"sku": rng.choice(skus), "quantity": rng.randint(1, 3)}],
                "idempotency_key": f"sim-{run_key}-{idx}",
            }
            try:
                with httpx.Client(timeout=12.0) as client:
                    resp = client.post(f"{gateway_url}/orders", json=payload, headers=headers)
                    dur = round((time.perf_counter() - t0) * 1000, 2)
                    if resp.status_code < 300:
                        return True, dur, None
                    return False, dur, f"HTTP {resp.status_code}: {resp.text[:140]}"
            except httpx.HTTPError as exc:
                dur = round((time.perf_counter() - t0) * 1000, 2)
                return False, dur, str(exc)

        with ThreadPoolExecutor(max_workers=conc) as pool:
            idx = 0
            while not self._stop_event.is_set() and time.monotonic() < deadline:
                if self._pause_event.is_set():
                    time.sleep(0.25)
                    continue
                idx += 1
                fut = pool.submit(_send_one, idx)
                ok, dur, err = fut.result()
                generated += 1
                latencies.append(dur)
                if ok:
                    succeeded += 1
                else:
                    failed += 1
                    last_error = err

                if generated % 2 == 0 or time.monotonic() - last_detect_ts >= 5.0:
                    with SessionLocal() as db:
                        r = db.scalar(
                            select(SimulationRun).where(
                                SimulationRun.organization_id == organization_id,
                                SimulationRun.run_key == run_key,
                            )
                        )
                        if r is not None:
                            r.stats_json = {
                                "generated": generated,
                                "succeeded": succeeded,
                                "failed": failed,
                                "avg_latency_ms": round(sum(latencies) / len(latencies), 2)
                                if latencies
                                else 0.0,
                                "last_error": last_error,
                            }
                            db.commit()
                        if time.monotonic() - last_detect_ts >= 5.0:
                            last_detect_ts = time.monotonic()
                            reconcile_expired_faults(db, organization_id)
                            anomalies = detect_service_anomalies(
                                db, organization_id, recent_minutes=1
                            )
                            correlate_anomalies_to_incidents(db, organization_id, anomalies)

                time.sleep(interval_s)

        with SessionLocal() as db:
            r = db.scalar(
                select(SimulationRun).where(
                    SimulationRun.organization_id == organization_id,
                    SimulationRun.run_key == run_key,
                )
            )
            if r is not None and r.status == "RUNNING":
                r.status = "COMPLETED" if not self._stop_event.is_set() else "STOPPED"
                r.ended_at = datetime.now(UTC)
                r.stats_json = {
                    "generated": generated,
                    "succeeded": succeeded,
                    "failed": failed,
                    "avg_latency_ms": round(sum(latencies) / len(latencies), 2)
                    if latencies
                    else 0.0,
                    "last_error": last_error,
                }
                db.commit()


simulation_controller = SimulationController()
