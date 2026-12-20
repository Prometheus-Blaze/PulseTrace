"""Initialize local PulseTrace control-plane DB (Alembic + seed) and simulator DB."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine
from simulator.common.config import get_sim_settings
from simulator.common.db import init_sim_db


def init_all() -> None:
    settings = get_settings()
    sim_settings = get_sim_settings()

    # Ensure data dir exists before Alembic runs on SQLite
    Path(ROOT / "data").mkdir(parents=True, exist_ok=True)

    alembic_cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(settings.database_url)
    with Session(engine) as db:
        org = seed_northstar(db)
        print(f"Control-plane DB ready & seeded: {org.name} ({org.slug})")

    init_sim_db(sim_settings.simulator_database_url, seed_skus=True)
    print(f"Simulator DB ready & SKU catalog seeded: {sim_settings.simulator_database_url}")


if __name__ == "__main__":
    init_all()
