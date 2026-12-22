"""Phase 3 security hash-chained audit columns and native OTLP metrics & logs storage.

Revision ID: 0005_phase3_security_audit_otlp
Revises: 0004_phase2_governance_intelligence
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_phase3_security_audit_otlp"
down_revision: str | None = "0004_phase2_governance_intelligence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GENESIS_HASH = "0" * 64


def upgrade() -> None:
    with op.batch_alter_table("audit_events") as batch_op:
        batch_op.add_column(
            sa.Column("sequence_no", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column(
                "prev_hash", sa.String(length=64), nullable=False, server_default=_GENESIS_HASH
            )
        )
        batch_op.add_column(
            sa.Column("event_hash", sa.String(length=64), nullable=False, server_default="")
        )
        batch_op.create_index("ix_audit_events_sequence_no", ["sequence_no"])

    op.create_table(
        "telemetry_metric_samples",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("service_name", sa.String(length=100), nullable=False),
        sa.Column("metric_name", sa.String(length=160), nullable=False),
        sa.Column("metric_type", sa.String(length=30), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=True),
        sa.Column("attributes_json", sa.JSON(), nullable=False),
        sa.Column("resource_attributes_json", sa.JSON(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_telemetry_metric_samples_organization_id",
        "telemetry_metric_samples",
        ["organization_id"],
    )
    op.create_index(
        "ix_tel_metrics_svc_name_ts",
        "telemetry_metric_samples",
        ["service_name", "metric_name", "recorded_at"],
    )

    op.create_table(
        "telemetry_log_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.Column("span_id", sa.String(length=32), nullable=True),
        sa.Column("service_name", sa.String(length=100), nullable=False),
        sa.Column("severity_text", sa.String(length=20), nullable=False),
        sa.Column("severity_number", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("attributes_json", sa.JSON(), nullable=False),
        sa.Column("resource_attributes_json", sa.JSON(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_telemetry_log_records_organization_id",
        "telemetry_log_records",
        ["organization_id"],
    )
    op.create_index(
        "ix_tel_logs_svc_ts",
        "telemetry_log_records",
        ["service_name", "observed_at"],
    )
    op.create_index(
        "ix_tel_logs_trace_ts",
        "telemetry_log_records",
        ["trace_id", "observed_at"],
    )


def downgrade() -> None:
    op.drop_table("telemetry_log_records")
    op.drop_table("telemetry_metric_samples")
    with op.batch_alter_table("audit_events") as batch_op:
        batch_op.drop_index("ix_audit_events_sequence_no")
        batch_op.drop_column("event_hash")
        batch_op.drop_column("prev_hash")
        batch_op.drop_column("sequence_no")
