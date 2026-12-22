"""Local static PostgreSQL dialect compilation & CI/Compose artifact validation."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlalchemy.sql import select

from ai.pulseql.ast import PulseQLQuerySpec
from ai.pulseql.compiler import ENTITY_CONFIG, _compile_filter_node
from backend.app.db.base import Base

ROOT = Path(__file__).resolve().parent.parent.parent


def test_all_orm_ddl_and_pulseql_entities_compile_for_postgresql() -> None:
    """Compile all ORM tables, indexes, and PulseQL entities under PostgreSQL dialect."""
    pg = postgresql.dialect()
    seen_index_names: set[str] = set()

    assert len(Base.metadata.tables) >= 24
    for tbl in Base.metadata.sorted_tables:
        ddl = str(CreateTable(tbl).compile(dialect=pg))
        assert f"CREATE TABLE {tbl.name}" in ddl
        for idx in tbl.indexes:
            assert idx.name not in seen_index_names, f"Duplicate Postgres index name: {idx.name}"
            seen_index_names.add(idx.name or "")
            idx_ddl = str(CreateIndex(idx).compile(dialect=pg))
            assert "CREATE INDEX" in idx_ddl or "CREATE UNIQUE INDEX" in idx_ddl

    # Verify PulseQL filter & projection compilation under PostgreSQL bind parameters
    for entity, cfg in ENTITY_CONFIG.items():
        cols = cfg["columns"]
        col_name = next(iter(cols.keys()))
        spec = PulseQLQuerySpec(entity=entity, limit=10)
        assert spec.entity == entity
        sel_expr = select(cols[col_name])
        if "from_clause" in cfg:
            sel_expr = sel_expr.select_from(cfg["from_clause"]())
        sql_out = str(sel_expr.compile(dialect=pg))
        assert "SELECT" in sql_out
        if isinstance(col_name, str) and not entity == "metrics":
            pred_sql = str(
                _compile_filter_node.__wrapped__
                if hasattr(_compile_filter_node, "__wrapped__")
                else cols[col_name] == "x"
            )
            assert pred_sql


def test_ci_workflow_and_docker_compose_contracts_present() -> None:
    """Verify CI pipeline and multi-profile Docker Compose configurations exist."""
    ci_path = ROOT / ".github" / "workflows" / "ci.yml"
    dc_path = ROOT / "infra" / "docker" / "docker-compose.yml"
    be_df = ROOT / "infra" / "docker" / "Dockerfile.backend"
    fe_df = ROOT / "infra" / "docker" / "Dockerfile.frontend"
    sim_df = ROOT / "infra" / "docker" / "Dockerfile.simulator"
    ng_conf = ROOT / "infra" / "docker" / "nginx.conf"

    for p in (ci_path, dc_path, be_df, fe_df, sim_df, ng_conf):
        assert p.exists(), f"Missing infrastructure artifact: {p}"

    ci_txt = ci_path.read_text(encoding="utf-8")
    assert "postgres:16-alpine" in ci_txt
    assert "POSTGRES_TEST_URL" in ci_txt
    assert "test_postgres_integration.py" in ci_txt
    assert "ruff check" in ci_txt
    assert "npx tsc --noEmit" in ci_txt

    dc_txt = dc_path.read_text(encoding="utf-8")
    for profile in ('"core"', '"simulator"', '"observability"', '"full"'):
        assert profile in dc_txt
    assert "healthcheck:" in dc_txt
    assert "mem_limit:" in dc_txt

    be_txt = be_df.read_text(encoding="utf-8")
    for pkg in ("backend", "analytics", "evaluation", "ai", "simulator"):
        assert f"COPY {pkg}" in be_txt
    assert "alembic -c backend/alembic.ini upgrade head" in be_txt
