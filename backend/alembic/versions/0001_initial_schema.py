"""Initial Phase 0 + Phase 1a schema for PulseTrace Enterprise.

Revision ID: 0001_initial_schema
Revises: None
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("industry", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_organizations_slug", "organizations", ["slug"], unique=True)

    op.create_table(
        "business_units",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("region", sa.String(length=60), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "code", name="uq_bu_org_code"),
    )
    op.create_index("ix_business_units_organization_id", "business_units", ["organization_id"])

    op.create_table(
        "teams",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("business_unit_id", sa.Integer(), nullable=True),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("on_call_email_synthetic", sa.String(length=160), nullable=False),
        sa.ForeignKeyConstraint(["business_unit_id"], ["business_units.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "code", name="uq_team_org_code"),
    )
    op.create_index("ix_teams_organization_id", "teams", ["organization_id"])

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=True),
        sa.Column("email_synthetic", sa.String(length=160), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email_synthetic"),
    )
    op.create_index("ix_users_organization_id", "users", ["organization_id"])

    op.create_table(
        "config_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("ci_key", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("ci_type", sa.String(length=50), nullable=False),
        sa.Column("layer", sa.String(length=40), nullable=False),
        sa.Column("criticality", sa.String(length=20), nullable=False),
        sa.Column("environment", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("owner_team_id", sa.Integer(), nullable=True),
        sa.Column("business_unit_id", sa.Integer(), nullable=True),
        sa.Column("endpoint_url", sa.String(length=255), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["business_unit_id"], ["business_units.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_team_id"], ["teams.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "ci_key", name="uq_ci_org_key"),
    )
    op.create_index("ix_config_items_ci_key", "config_items", ["ci_key"])
    op.create_index("ix_config_items_ci_type", "config_items", ["ci_type"])
    op.create_index("ix_config_items_organization_id", "config_items", ["organization_id"])

    op.create_table(
        "ci_relationships",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("source_ci_id", sa.Integer(), nullable=False),
        sa.Column("target_ci_id", sa.Integer(), nullable=False),
        sa.Column("relationship_type", sa.String(length=40), nullable=False),
        sa.Column("criticality", sa.String(length=20), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_ci_id"], ["config_items.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_ci_id"], ["config_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_ci_id",
            "target_ci_id",
            "relationship_type",
            name="uq_ci_rel_edge",
        ),
    )
    op.create_index("ix_ci_relationships_organization_id", "ci_relationships", ["organization_id"])
    op.create_index("ix_ci_relationships_source_ci_id", "ci_relationships", ["source_ci_id"])
    op.create_index("ix_ci_relationships_target_ci_id", "ci_relationships", ["target_ci_id"])

    op.create_table(
        "business_processes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("business_unit_id", sa.Integer(), nullable=True),
        sa.Column("owner_team_id", sa.Integer(), nullable=True),
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("template_type", sa.String(length=60), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("is_live", sa.Boolean(), nullable=False),
        sa.Column("sla_target_seconds", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["business_unit_id"], ["business_units.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_team_id"], ["teams.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "code", name="uq_proc_org_code"),
    )
    op.create_index("ix_business_processes_code", "business_processes", ["code"])
    op.create_index(
        "ix_business_processes_organization_id", "business_processes", ["organization_id"]
    )

    op.create_table(
        "process_stages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("process_id", sa.Integer(), nullable=False),
        sa.Column("stage_order", sa.Integer(), nullable=False),
        sa.Column("stage_code", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("responsible_ci_id", sa.Integer(), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["process_id"], ["business_processes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["responsible_ci_id"], ["config_items.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("process_id", "stage_code", name="uq_stage_proc_code"),
    )
    op.create_index("ix_process_stages_process_id", "process_stages", ["process_id"])

    op.create_table(
        "process_transactions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("process_id", sa.Integer(), nullable=False),
        sa.Column("transaction_key", sa.String(length=100), nullable=False),
        sa.Column("order_id", sa.String(length=80), nullable=True),
        sa.Column("invoice_id", sa.String(length=80), nullable=True),
        sa.Column("payment_id", sa.String(length=80), nullable=True),
        sa.Column("shipment_id", sa.String(length=80), nullable=True),
        sa.Column("purchase_order_id", sa.String(length=80), nullable=True),
        sa.Column("integration_message_id", sa.String(length=80), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.Column("customer_ref", sa.String(length=80), nullable=True),
        sa.Column("currency", sa.String(length=10), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("current_stage_code", sa.String(length=60), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["process_id"], ["business_processes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transaction_key"),
    )
    op.create_index(
        "ix_proc_tx_org_proc", "process_transactions", ["organization_id", "process_id"]
    )
    op.create_index("ix_proc_tx_status_started", "process_transactions", ["status", "started_at"])
    op.create_index(
        "ix_process_transactions_integration_message_id",
        "process_transactions",
        ["integration_message_id"],
    )
    op.create_index("ix_process_transactions_invoice_id", "process_transactions", ["invoice_id"])
    op.create_index("ix_process_transactions_order_id", "process_transactions", ["order_id"])
    op.create_index("ix_process_transactions_payment_id", "process_transactions", ["payment_id"])
    op.create_index(
        "ix_process_transactions_purchase_order_id", "process_transactions", ["purchase_order_id"]
    )
    op.create_index("ix_process_transactions_shipment_id", "process_transactions", ["shipment_id"])
    op.create_index("ix_process_transactions_trace_id", "process_transactions", ["trace_id"])

    op.create_table(
        "process_stage_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("transaction_id", sa.Integer(), nullable=False),
        sa.Column("stage_code", sa.String(length=60), nullable=False),
        sa.Column("ci_key", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.Column("span_id", sa.String(length=32), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["process_transactions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_process_stage_events_trace_id", "process_stage_events", ["trace_id"])
    op.create_index(
        "ix_process_stage_events_transaction_id", "process_stage_events", ["transaction_id"]
    )

    op.create_table(
        "telemetry_spans",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=False),
        sa.Column("span_id", sa.String(length=32), nullable=False),
        sa.Column("parent_span_id", sa.String(length=32), nullable=True),
        sa.Column("service_name", sa.String(length=100), nullable=False),
        sa.Column("operation_name", sa.String(length=160), nullable=False),
        sa.Column("status_code", sa.String(length=20), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("attributes_json", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_tel_spans_service_started", "telemetry_spans", ["service_name", "started_at"]
    )
    op.create_index("ix_tel_spans_trace_started", "telemetry_spans", ["trace_id", "started_at"])
    op.create_index("ix_telemetry_spans_organization_id", "telemetry_spans", ["organization_id"])

    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("actor_type", sa.String(length=30), nullable=False),
        sa.Column("actor_id", sa.String(length=100), nullable=False),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("resource_type", sa.String(length=60), nullable=False),
        sa.Column("resource_id", sa.String(length=120), nullable=False),
        sa.Column("request_id", sa.String(length=80), nullable=True),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index("ix_audit_events_organization_id", "audit_events", ["organization_id"])
    op.create_index("ix_audit_occurred", "audit_events", ["occurred_at"])
    op.create_index("ix_audit_resource", "audit_events", ["resource_type", "resource_id"])


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("telemetry_spans")
    op.drop_table("process_stage_events")
    op.drop_table("process_transactions")
    op.drop_table("process_stages")
    op.drop_table("business_processes")
    op.drop_table("ci_relationships")
    op.drop_table("config_items")
    op.drop_table("users")
    op.drop_table("teams")
    op.drop_table("business_units")
    op.drop_table("organizations")
