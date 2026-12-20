"""Initialize PulseTrace control-plane DB (Alembic + seed) and isolated simulator DBs."""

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
from simulator.common.service_db import resolve_service_db_url
from simulator.services.analytics_service.main import init_analytics_db
from simulator.services.customer_portal.main import init_portal_db
from simulator.services.integration_gateway.main import init_integration_db
from simulator.services.job_scheduler.main import init_scheduler_db
from simulator.services.manufacturing_service.main import init_manufacturing_db
from simulator.services.notification_service.main import init_notification_db
from simulator.services.procurement_service.main import init_procurement_db


def init_all() -> None:
    settings = get_settings()
    sim_settings = get_sim_settings()

    Path(ROOT / "data" / "sim").mkdir(parents=True, exist_ok=True)

    alembic_cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(settings.database_url)
    with Session(engine) as db:
        org = seed_northstar(db)
        print(f"Control-plane DB ready & seeded: {org.name} ({org.slug})")
    engine.dispose()

    # Initialize isolated service databases cleanly before spawning processes
    for svc, seed_skus in (
        ("api-gateway", False),
        ("order-service", False),
        ("inventory-service", True),
        ("payment-service", False),
        ("warehouse-service", False),
        ("finance-service", False),
    ):
        url, _ = resolve_service_db_url(svc)
        init_sim_db(url, seed_skus=seed_skus, service_name=svc)

    init_portal_db()
    init_procurement_db()
    init_integration_db()
    init_notification_db()
    init_scheduler_db()
    init_analytics_db()
    init_manufacturing_db()

    db_target = sim_settings.simulator_database_url or sim_settings.simulator_db_dir
    print(f"Isolated simulator DBs ready: {db_target}")


if __name__ == "__main__":
    init_all()
