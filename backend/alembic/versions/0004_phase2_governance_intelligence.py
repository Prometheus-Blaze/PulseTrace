"""Phase 2 governance, RBAC sessions, problems, changes, runbooks, SLOs, PulseQL, benchmarks.

Revision ID: 0004_phase2_governance_intelligence
Revises: 0003_ops_simulation_incidents
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_phase2_governance_intelligence"
down_revision: str | None = "0003_ops_simulation_incidents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("password_hash", sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column(
                "must_rotate_password", sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )

    with op.batch_alter_table("incidents") as batch_op:
        batch_op.add_column(sa.Column("problem_key", sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column("related_change_key", sa.String(length=60), nullable=True))
        batch_op.add_column(
            sa.Column("recommended_runbook_key", sa.String(length=60), nullable=True)
        )
        batch_op.create_index("ix_incidents_problem_key", ["problem_key"])
        batch_op.create_index("ix_incidents_related_change_key", ["related_change_key"])

    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_auth_sessions_organization_id", "auth_sessions", ["organization_id"])
    op.create_index("ix_auth_sessions_token_hash", "auth_sessions", ["token_hash"])
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])

    op.create_table(
        "problem_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("problem_key", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("root_cause_summary", sa.Text(), nullable=False),
        sa.Column("known_error_ref", sa.String(length=80), nullable=True),
        sa.Column("workaround", sa.Text(), nullable=False),
        sa.Column("corrective_action", sa.Text(), nullable=False),
        sa.Column("owner_team", sa.String(length=80), nullable=True),
        sa.Column("assignee", sa.String(length=160), nullable=True),
        sa.Column("affected_services_json", sa.JSON(), nullable=False),
        sa.Column("affected_processes_json", sa.JSON(), nullable=False),
        sa.Column("linked_incident_keys_json", sa.JSON(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "problem_key", name="uq_prob_org_key"),
    )
    op.create_index("ix_problem_records_organization_id", "problem_records", ["organization_id"])
    op.create_index("ix_problem_records_problem_key", "problem_records", ["problem_key"])
    op.create_index("ix_problem_records_status", "problem_records", ["status"])

    op.create_table(
        "change_requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("change_key", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("target_service", sa.String(length=100), nullable=False),
        sa.Column("owner_email", sa.String(length=160), nullable=False),
        sa.Column("approver_email", sa.String(length=160), nullable=True),
        sa.Column("implementation_plan", sa.Text(), nullable=False),
        sa.Column("validation_plan", sa.Text(), nullable=False),
        sa.Column("rollback_plan", sa.Text(), nullable=False),
        sa.Column("scheduled_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scheduled_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("linked_incident_keys_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "change_key", name="uq_chg_org_key"),
    )
    op.create_index("ix_change_requests_organization_id", "change_requests", ["organization_id"])
    op.create_index("ix_change_requests_change_key", "change_requests", ["change_key"])
    op.create_index("ix_change_requests_status", "change_requests", ["status"])
    op.create_index("ix_change_requests_target_service", "change_requests", ["target_service"])

    op.create_table(
        "runbook_documents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("runbook_key", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("version", sa.String(length=20), nullable=False),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column("requires_approval", sa.Boolean(), nullable=False),
        sa.Column("owner_team", sa.String(length=80), nullable=True),
        sa.Column("target_service", sa.String(length=100), nullable=True),
        sa.Column("prerequisites_json", sa.JSON(), nullable=False),
        sa.Column("steps_json", sa.JSON(), nullable=False),
        sa.Column("expected_outcome", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "runbook_key", name="uq_rbk_org_key"),
    )
    op.create_index("ix_runbook_documents_org_id", "runbook_documents", ["organization_id"])
    op.create_index("ix_runbook_documents_runbook_key", "runbook_documents", ["runbook_key"])
    op.create_index("ix_runbook_documents_target_service", "runbook_documents", ["target_service"])

    op.create_table(
        "runbook_executions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("execution_key", sa.String(length=60), nullable=False),
        sa.Column("runbook_key", sa.String(length=60), nullable=False),
        sa.Column("incident_key", sa.String(length=60), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("requested_by", sa.String(length=160), nullable=False),
        sa.Column("approved_by", sa.String(length=160), nullable=True),
        sa.Column("step_results_json", sa.JSON(), nullable=False),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "execution_key", name="uq_rbe_org_key"),
    )
    op.create_index("ix_runbook_executions_org_id", "runbook_executions", ["organization_id"])
    op.create_index("ix_runbook_executions_execution_key", "runbook_executions", ["execution_key"])
    op.create_index("ix_runbook_executions_runbook_key", "runbook_executions", ["runbook_key"])
    op.create_index("ix_runbook_executions_incident_key", "runbook_executions", ["incident_key"])
    op.create_index("ix_runbook_executions_status", "runbook_executions", ["status"])

    op.create_table(
        "slo_definitions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("slo_key", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("objective_type", sa.String(length=10), nullable=False),
        sa.Column("target_service", sa.String(length=100), nullable=True),
        sa.Column("process_code", sa.String(length=60), nullable=True),
        sa.Column("metric_name", sa.String(length=60), nullable=False),
        sa.Column("target_value", sa.Float(), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "slo_key", name="uq_slo_org_key"),
    )
    op.create_index("ix_slo_definitions_organization_id", "slo_definitions", ["organization_id"])
    op.create_index("ix_slo_definitions_slo_key", "slo_definitions", ["slo_key"])

    op.create_table(
        "pulseql_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("query_key", sa.String(length=60), nullable=False),
        sa.Column("actor_email", sa.String(length=160), nullable=False),
        sa.Column("natural_language", sa.Text(), nullable=True),
        sa.Column("compiled_ast_json", sa.JSON(), nullable=False),
        sa.Column("generated_sql", sa.Text(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("execution_ms", sa.Float(), nullable=False),
        sa.Column("ai_provider", sa.String(length=60), nullable=False),
        sa.Column("ai_tokens_used", sa.Integer(), nullable=False),
        sa.Column("ai_estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "query_key", name="uq_pql_org_key"),
    )
    op.create_index("ix_pulseql_audit_logs_org_id", "pulseql_audit_logs", ["organization_id"])
    op.create_index("ix_pulseql_audit_logs_query_key", "pulseql_audit_logs", ["query_key"])

    op.create_table(
        "ai_action_proposals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("proposal_key", sa.String(length=60), nullable=False),
        sa.Column("incident_key", sa.String(length=60), nullable=True),
        sa.Column("action_code", sa.String(length=80), nullable=False),
        sa.Column("target_service", sa.String(length=100), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("proposed_by", sa.String(length=160), nullable=False),
        sa.Column("approved_by", sa.String(length=160), nullable=True),
        sa.Column("execution_result_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "proposal_key", name="uq_aia_org_key"),
    )
    op.create_index("ix_ai_action_proposals_org_id", "ai_action_proposals", ["organization_id"])
    op.create_index("ix_ai_action_proposals_proposal_key", "ai_action_proposals", ["proposal_key"])

    op.create_table(
        "benchmark_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("benchmark_key", sa.String(length=60), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("report_markdown", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "benchmark_key", name="uq_bmk_org_key"),
    )
    op.create_index("ix_benchmark_runs_organization_id", "benchmark_runs", ["organization_id"])
    op.create_index("ix_benchmark_runs_benchmark_key", "benchmark_runs", ["benchmark_key"])


def downgrade() -> None:
    op.drop_table("benchmark_runs")
    op.drop_table("ai_action_proposals")
    op.drop_table("pulseql_audit_logs")
    op.drop_table("slo_definitions")
    op.drop_table("runbook_executions")
    op.drop_table("runbook_documents")
    op.drop_table("change_requests")
    op.drop_table("problem_records")
    op.drop_table("auth_sessions")
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.drop_index("ix_incidents_related_change_key")
        batch_op.drop_index("ix_incidents_problem_key")
        batch_op.drop_column("recommended_runbook_key")
        batch_op.drop_column("related_change_key")
        batch_op.drop_column("problem_key")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("must_rotate_password")
        batch_op.drop_column("password_hash")
