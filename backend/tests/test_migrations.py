from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from backend.app.db.models import ConfigItem, Organization, ProcessStage
from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine


def test_alembic_upgrade_downgrade_and_idempotent_seed(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    root = Path(__file__).resolve().parent.parent.parent
    cfg = Config(str(root / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "backend" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")
    engine = create_db_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    expected = {
        "organizations",
        "business_units",
        "teams",
        "users",
        "config_items",
        "ci_relationships",
        "business_processes",
        "process_stages",
        "process_transactions",
        "process_stage_events",
        "telemetry_spans",
        "audit_events",
        "integration_message_records",
        "scheduled_job_runs",
    }
    assert expected.issubset(tables)

    with Session(engine) as db:
        seed_northstar(db)
        first_ci_count = db.scalar(select(func.count(ConfigItem.id)))
        first_stage_count = db.scalar(select(func.count(ProcessStage.id)))
        # Re-running seed must be idempotent
        seed_northstar(db)
        assert db.scalar(select(func.count(Organization.id))) == 1
        assert db.scalar(select(func.count(ConfigItem.id))) == first_ci_count
        assert db.scalar(select(func.count(ProcessStage.id))) == first_stage_count
    engine.dispose()

    command.downgrade(cfg, "base")
    engine2 = create_db_engine(db_url)
    remaining = set(inspect(engine2).get_table_names())
    assert not expected.intersection(remaining)
    engine2.dispose()
