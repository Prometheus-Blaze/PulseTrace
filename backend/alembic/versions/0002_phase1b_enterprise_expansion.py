"""Phase 1b expansion: production/period process IDs, integration messages, scheduled job runs.

Revision ID: 0002_phase1b_enterprise_expansion
Revises: 0001_initial_schema
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_phase1b_enterprise_expansion"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("process_transactions") as batch_op:
        batch_op.add_column(sa.Column("production_order_id", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("period_key", sa.String(length=40), nullable=True))
        batch_op.create_index(
            "ix_process_transactions_production_order_id", ["production_order_id"]
        )
        batch_op.create_index("ix_process_transactions_period_key", ["period_key"])

    op.create_table(
        "integration_message_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.String(length=80), nullable=False),
        sa.Column("correlation_id", sa.String(length=80), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.Column("source_service", sa.String(length=80), nullable=False),
        sa.Column("target_service", sa.String(length=80), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("business_key", sa.String(length=80), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "message_id", name="uq_intg_org_msg"),
    )
    op.create_index(
        "ix_integration_message_records_organization_id",
        "integration_message_records",
        ["organization_id"],
    )
    op.create_index(
        "ix_integration_message_records_message_id",
        "integration_message_records",
        ["message_id"],
    )
    op.create_index(
        "ix_integration_message_records_correlation_id",
        "integration_message_records",
        ["correlation_id"],
    )
    op.create_index(
        "ix_integration_message_records_trace_id", "integration_message_records", ["trace_id"]
    )
    op.create_index(
        "ix_integration_message_records_event_type", "integration_message_records", ["event_type"]
    )
    op.create_index(
        "ix_integration_message_records_business_key",
        "integration_message_records",
        ["business_key"],
    )
    op.create_index(
        "ix_intg_msg_status_updated", "integration_message_records", ["status", "updated_at"]
    )

    op.create_table(
        "scheduled_job_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("job_run_id", sa.String(length=80), nullable=False),
        sa.Column("job_code", sa.String(length=80), nullable=False),
        sa.Column("job_name", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "job_run_id", name="uq_job_org_run"),
    )
    op.create_index(
        "ix_scheduled_job_runs_organization_id", "scheduled_job_runs", ["organization_id"]
    )
    op.create_index("ix_scheduled_job_runs_job_run_id", "scheduled_job_runs", ["job_run_id"])
    op.create_index("ix_scheduled_job_runs_job_code", "scheduled_job_runs", ["job_code"])
    op.create_index("ix_job_code_started", "scheduled_job_runs", ["job_code", "started_at"])


def downgrade() -> None:
    op.drop_table("scheduled_job_runs")
    op.drop_table("integration_message_records")
    with op.batch_alter_table("process_transactions") as batch_op:
        batch_op.drop_index("ix_process_transactions_period_key")
        batch_op.drop_index("ix_process_transactions_production_order_id")
        batch_op.drop_column("period_key")
        batch_op.drop_column("production_order_id")
