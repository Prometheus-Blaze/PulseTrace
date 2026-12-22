from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.seed import seed_northstar
from backend.app.db.session import create_db_engine, get_db
from backend.app.main import create_app


@pytest.fixture()
def temp_db_url(tmp_path: Path) -> str:
    return f"sqlite:///{(tmp_path / 'test_pulsetrace.db').as_posix()}"


@pytest.fixture()
def migrated_db(temp_db_url: str) -> Generator[Session, None, None]:
    root = Path(__file__).resolve().parent.parent.parent
    cfg = Config(str(root / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "backend" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", temp_db_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(temp_db_url)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as session:
        seed_northstar(session)
        yield session
    engine.dispose()


@pytest.fixture()
def anon_client(migrated_db: Session) -> Generator[TestClient, None, None]:
    from backend.app.api.v1.auth import reset_login_rate_limits

    reset_login_rate_limits()
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        yield migrated_db

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
    reset_login_rate_limits()


@pytest.fixture()
def client(anon_client: TestClient) -> TestClient:
    resp = anon_client.post(
        "/api/v1/auth/bootstrap",
        json={
            "email_synthetic": "admin@northstar.example",
            "password": "Test-Bootstrap-Pass-947!",
        },
    )
    assert resp.status_code in (201, 409)
    if resp.status_code == 201:
        token = resp.json()["access_token"]
    else:
        login = anon_client.post(
            "/api/v1/auth/login",
            json={
                "email_synthetic": "admin@northstar.example",
                "password": "Test-Bootstrap-Pass-947!",
            },
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
    anon_client.headers.update({"Authorization": f"Bearer {token}"})
    return anon_client
