from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base, utc_now


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    industry: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    business_units: Mapped[list["BusinessUnit"]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )


class BusinessUnit(Base):
    __tablename__ = "business_units"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_bu_org_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    region: Mapped[str] = mapped_column(String(60), nullable=False, default="Global")
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    organization: Mapped[Organization] = relationship(back_populates="business_units")


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_team_org_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_units.id", ondelete="SET NULL"), nullable=True
    )
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    on_call_email_synthetic: Mapped[str] = mapped_column(String(160), nullable=False)


class User(Base):
    """Synthetic enterprise identity record with scrypt-hashed local/sandbox credentials."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    email_synthetic: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    must_rotate_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ConfigItem(Base):
    """CMDB node spanning business processes, services, apps, APIs, microservices, and DBs."""

    __tablename__ = "config_items"
    __table_args__ = (UniqueConstraint("organization_id", "ci_key", name="uq_ci_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ci_key: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    ci_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    layer: Mapped[str] = mapped_column(String(40), nullable=False)
    criticality: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    environment: Mapped[str] = mapped_column(String(40), nullable=False, default="sandbox")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="operational")
    owner_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    business_unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_units.id", ondelete="SET NULL"), nullable=True
    )
    endpoint_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class CIRelationship(Base):
    """Directed edge: source_ci depends on / invokes / contains target_ci."""

    __tablename__ = "ci_relationships"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "source_ci_id",
            "target_ci_id",
            "relationship_type",
            name="uq_ci_rel_edge",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_ci_id: Mapped[int] = mapped_column(
        ForeignKey("config_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_ci_id: Mapped[int] = mapped_column(
        ForeignKey("config_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relationship_type: Mapped[str] = mapped_column(String(40), nullable=False)
    criticality: Mapped[str] = mapped_column(String(20), nullable=False, default="high")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class BusinessProcess(Base):
    __tablename__ = "business_processes"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_proc_org_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_unit_id: Mapped[int | None] = mapped_column(
        ForeignKey("business_units.id", ondelete="SET NULL"), nullable=True
    )
    owner_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    code: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    template_type: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sla_target_seconds: Mapped[int] = mapped_column(Integer, default=30, nullable=False)

    stages: Mapped[list["ProcessStage"]] = relationship(
        back_populates="process",
        order_by="ProcessStage.stage_order",
        cascade="all, delete-orphan",
    )


class ProcessStage(Base):
    __tablename__ = "process_stages"
    __table_args__ = (UniqueConstraint("process_id", "stage_code", name="uq_stage_proc_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    process_id: Mapped[int] = mapped_column(
        ForeignKey("business_processes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage_order: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_code: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    responsible_ci_id: Mapped[int | None] = mapped_column(
        ForeignKey("config_items.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    process: Mapped[BusinessProcess] = relationship(back_populates="stages")


class ProcessTransaction(Base):
    """End-to-end synthetic business transaction searchable by business identifiers."""

    __tablename__ = "process_transactions"
    __table_args__ = (
        Index("ix_proc_tx_status_started", "status", "started_at"),
        Index("ix_proc_tx_org_proc", "organization_id", "process_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    process_id: Mapped[int] = mapped_column(
        ForeignKey("business_processes.id", ondelete="CASCADE"), nullable=False
    )
    transaction_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    order_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    invoice_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    payment_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    shipment_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    purchase_order_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    production_order_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    period_key: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    integration_message_id: Mapped[str | None] = mapped_column(
        String(80), nullable=True, index=True
    )
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    customer_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="IN_PROGRESS", nullable=False)
    current_stage_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    events: Mapped[list["ProcessStageEvent"]] = relationship(
        back_populates="transaction",
        order_by="ProcessStageEvent.occurred_at, ProcessStageEvent.id",
        cascade="all, delete-orphan",
    )


class ProcessStageEvent(Base):
    __tablename__ = "process_stage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("process_transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage_code: Mapped[str] = mapped_column(String(60), nullable=False)
    ci_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    span_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    transaction: Mapped[ProcessTransaction] = relationship(back_populates="events")


class TelemetrySpan(Base):
    """Compact span summary table used ONLY by LocalTelemetryStore in Dockerless mode."""

    __tablename__ = "telemetry_spans"
    __table_args__ = (
        Index("ix_tel_spans_service_started", "service_name", "started_at"),
        Index("ix_tel_spans_trace_started", "trace_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    span_id: Mapped[str] = mapped_column(String(32), nullable=False)
    parent_span_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    service_name: Mapped[str] = mapped_column(String(100), nullable=False)
    operation_name: Mapped[str] = mapped_column(String(160), nullable=False)
    status_code: Mapped[str] = mapped_column(String(20), nullable=False, default="OK")
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    attributes_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class AuditEvent(Base):
    """Append-only audit log for mutations, seeds, investigations, and operational events."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_resource", "resource_type", "resource_id"),
        Index("ix_audit_occurred", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_type: Mapped[str] = mapped_column(String(30), nullable=False, default="system")
    actor_id: Mapped[str] = mapped_column(String(100), nullable=False, default="system")
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(60), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(120), nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    sequence_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True)
    prev_hash: Mapped[str] = mapped_column(String(64), default="0" * 64, nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class TelemetryMetricSample(Base):
    """Ingested OTLP/HTTP metric data point normalized from external SDKs or Collector."""

    __tablename__ = "telemetry_metric_samples"
    __table_args__ = (
        Index("ix_tel_metrics_svc_name_ts", "service_name", "metric_name", "recorded_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    service_name: Mapped[str] = mapped_column(String(100), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(160), nullable=False)
    metric_type: Mapped[str] = mapped_column(String(30), nullable=False, default="gauge")
    unit: Mapped[str] = mapped_column(String(40), nullable=False, default="1")
    value: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sample_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attributes_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    resource_attributes_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class TelemetryLogRecord(Base):
    """Ingested OTLP/HTTP structured log record with trace correlation identifiers."""

    __tablename__ = "telemetry_log_records"
    __table_args__ = (
        Index("ix_tel_logs_svc_ts", "service_name", "observed_at"),
        Index("ix_tel_logs_trace_ts", "trace_id", "observed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    span_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    service_name: Mapped[str] = mapped_column(String(100), nullable=False)
    severity_text: Mapped[str] = mapped_column(String(20), nullable=False, default="INFO")
    severity_number: Mapped[int] = mapped_column(Integer, nullable=False, default=9)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    attributes_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    resource_attributes_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class IntegrationMessageRecord(Base):
    """Control-plane record of asynchronous integration deliveries and DLQ events."""

    __tablename__ = "integration_message_records"
    __table_args__ = (
        UniqueConstraint("organization_id", "message_id", name="uq_intg_org_msg"),
        Index("ix_intg_msg_status_updated", "status", "updated_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    message_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    correlation_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source_service: Mapped[str] = mapped_column(String(80), nullable=False)
    target_service: Mapped[str] = mapped_column(String(80), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    business_key: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ScheduledJobRun(Base):
    """Execution history for scheduled and triggered enterprise batch jobs."""

    __tablename__ = "scheduled_job_runs"
    __table_args__ = (
        UniqueConstraint("organization_id", "job_run_id", name="uq_job_org_run"),
        Index("ix_job_code_started", "job_code", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    job_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    job_name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    scheduled_for: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class SimulationRun(Base):
    """Persisted simulation control run and workload configuration."""

    __tablename__ = "simulation_runs"
    __table_args__ = (UniqueConstraint("organization_id", "run_key", name="uq_sim_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    process_code: Mapped[str] = mapped_column(String(60), nullable=False, default="ORDER_TO_CASH")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="RUNNING", index=True)
    orders_per_minute: Mapped[float] = mapped_column(Float, nullable=False, default=12.0)
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    min_amount: Mapped[float] = mapped_column(Float, nullable=False, default=120.0)
    max_amount: Mapped[float] = mapped_column(Float, nullable=False, default=1800.0)
    failure_probability: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    participating_services_json: Mapped[list[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    stats_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class FaultInjection(Base):
    """Active and historical sandbox fault injections. Never read by analytics/RCA."""

    __tablename__ = "fault_injections"
    __table_args__ = (
        UniqueConstraint("organization_id", "fault_id", name="uq_fault_org_key"),
        Index("ix_fault_active_target", "active", "target_service"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fault_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    experiment_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    target_service: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    fault_type: Mapped[str] = mapped_column(String(60), nullable=False)
    intensity: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    auto_rolled_back: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(
        String(120), nullable=False, default="operator@northstar.sim"
    )


class Incident(Base):
    """Enterprise incident record with 9-state lifecycle."""

    __tablename__ = "incidents"
    __table_args__ = (UniqueConstraint("organization_id", "incident_key", name="uq_inc_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    incident_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="high", index=True)
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="P2", index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="New", index=True)
    affected_service: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    affected_services_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    affected_processes_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    assigned_team: Mapped[str | None] = mapped_column(String(80), nullable=True)
    assigned_to: Mapped[str | None] = mapped_column(String(120), nullable=True)
    problem_key: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    related_change_key: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    recommended_runbook_key: Mapped[str | None] = mapped_column(String(60), nullable=True)
    rca_summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    resolution_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class Alert(Base):
    """Deduplicated operational alert linked to incidents."""

    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("organization_id", "alert_key", name="uq_alert_org_key"),
        Index("ix_alert_fingerprint_status", "fingerprint", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alert_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    fingerprint: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    source_service: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="high")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open", index=True)
    metric_name: Mapped[str] = mapped_column(String(80), nullable=False)
    observed_value: Mapped[float] = mapped_column(Float, nullable=False)
    threshold_value: Mapped[float] = mapped_column(Float, nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IncidentComment(Base):
    __tablename__ = "incident_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class IncidentTimelineEvent(Base):
    __tablename__ = "incident_timeline_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class IncidentEvidence(Base):
    __tablename__ = "incident_evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_type: Mapped[str] = mapped_column(String(60), nullable=False)
    source_service: Mapped[str] = mapped_column(String(100), nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    data_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class EvaluationGroundTruth(Base):
    """Isolated ground-truth record for post-experiment evaluation (ADR-005)."""

    __tablename__ = "evaluation_ground_truth"
    __table_args__ = (UniqueConstraint("organization_id", "experiment_id", name="uq_eval_org_exp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    experiment_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_code: Mapped[str] = mapped_column(String(80), nullable=False)
    injected_service: Mapped[str] = mapped_column(String(100), nullable=False)
    injected_fault_type: Mapped[str] = mapped_column(String(60), nullable=False)
    injected_params_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    baseline_metrics_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    incident_key: Mapped[str | None] = mapped_column(String(60), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="RUNNING")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    fault_injected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    fault_removed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    evaluation_report_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class AuthSession(Base):
    """Revocable hashed bearer token session bound to an enterprise user."""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ProblemRecord(Base):
    """Recurring root-cause problem record distinct from individual incidents."""

    __tablename__ = "problem_records"
    __table_args__ = (UniqueConstraint("organization_id", "problem_key", name="uq_prob_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    problem_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="Open", index=True)
    root_cause_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    known_error_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    workaround: Mapped[str] = mapped_column(Text, default="", nullable=False)
    corrective_action: Mapped[str] = mapped_column(Text, default="", nullable=False)
    owner_team: Mapped[str | None] = mapped_column(String(80), nullable=True)
    assignee: Mapped[str | None] = mapped_column(String(160), nullable=True)
    affected_services_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    affected_processes_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    linked_incident_keys_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ChangeRequest(Base):
    """Operational change, deployment record, approval, and rollback tracking."""

    __tablename__ = "change_requests"
    __table_args__ = (UniqueConstraint("organization_id", "change_key", name="uq_chg_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    change_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False, default="Normal")
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, default="Medium")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="Requested", index=True)
    target_service: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    owner_email: Mapped[str] = mapped_column(String(160), nullable=False)
    approver_email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    implementation_plan: Mapped[str] = mapped_column(Text, default="", nullable=False)
    validation_plan: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rollback_plan: Mapped[str] = mapped_column(Text, default="", nullable=False)
    scheduled_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scheduled_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    linked_incident_keys_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class RunbookDocument(Base):
    """Versioned SOP / Runbook with allowlisted executable sandbox actions."""

    __tablename__ = "runbook_documents"
    __table_args__ = (UniqueConstraint("organization_id", "runbook_key", name="uq_rbk_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    runbook_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="IncidentResponse")
    version: Mapped[str] = mapped_column(String(20), nullable=False, default="1.0.0")
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, default="Low")
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    owner_team: Mapped[str | None] = mapped_column(String(80), nullable=True)
    target_service: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    prerequisites_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    steps_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    expected_outcome: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class RunbookExecution(Base):
    """Audited execution record for allowlisted runbook actions."""

    __tablename__ = "runbook_executions"
    __table_args__ = (UniqueConstraint("organization_id", "execution_key", name="uq_rbe_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    execution_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    runbook_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    incident_key: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="PendingApproval", index=True
    )
    requested_by: Mapped[str] = mapped_column(String(160), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    step_results_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SLODefinition(Base):
    """Configurable technical SLO and contractual SLA objectives."""

    __tablename__ = "slo_definitions"
    __table_args__ = (UniqueConstraint("organization_id", "slo_key", name="uq_slo_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slo_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    objective_type: Mapped[str] = mapped_column(String(10), nullable=False, default="SLO")
    target_service: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    process_code: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    metric_name: Mapped[str] = mapped_column(String(60), nullable=False)
    target_value: Mapped[float] = mapped_column(Float, nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class PulseQLAuditLog(Base):
    """Immutable log of compiled PulseQL queries and AI investigation usage."""

    __tablename__ = "pulseql_audit_logs"
    __table_args__ = (UniqueConstraint("organization_id", "query_key", name="uq_pql_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    query_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    actor_email: Mapped[str] = mapped_column(String(160), nullable=False)
    natural_language: Mapped[str | None] = mapped_column(Text, nullable=True)
    compiled_ast_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    generated_sql: Mapped[str] = mapped_column(Text, default="", nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    execution_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ai_provider: Mapped[str] = mapped_column(String(60), default="disabled", nullable=False)
    ai_tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai_estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="EXECUTED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class AIActionProposal(Base):
    """Human-in-the-loop approval gate for AI-proposed simulation mitigations."""

    __tablename__ = "ai_action_proposals"
    __table_args__ = (UniqueConstraint("organization_id", "proposal_key", name="uq_aia_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    proposal_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    incident_key: Mapped[str | None] = mapped_column(String(60), nullable=True)
    action_code: Mapped[str] = mapped_column(String(80), nullable=False)
    target_service: Mapped[str | None] = mapped_column(String(100), nullable=True)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING_APPROVAL")
    proposed_by: Mapped[str] = mapped_column(String(160), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    execution_result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BenchmarkRun(Base):
    """Persistent aggregate benchmark output across reproducible scenarios."""

    __tablename__ = "benchmark_runs"
    __table_args__ = (UniqueConstraint("organization_id", "benchmark_key", name="uq_bmk_org_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    benchmark_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    report_markdown: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="COMPLETED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
