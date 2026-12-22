"""Per-service isolated DB boundary helper (ADR-007)."""

from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from simulator.common.config import get_sim_settings

_svc_engines: dict[tuple[str, str], Engine] = {}
_svc_factories: dict[tuple[str, str], sessionmaker[Session]] = {}


def resolve_service_db_url(service_name: str) -> tuple[str, str | None]:
    """Return (database_url, postgres_schema_or_none) for a given microservice."""
    settings = get_sim_settings()
    explicit = (settings.simulator_database_url or "").strip()
    schema_name = f"sim_{service_name.replace('-', '_')}"

    if explicit:
        if explicit.startswith("postgresql"):
            return explicit, schema_name
        return explicit, None

    db_dir = Path(settings.simulator_db_dir)
    db_dir.mkdir(parents=True, exist_ok=True)
    file_name = f"{service_name.replace('-', '_')}.db"
    return f"sqlite:///{(db_dir / file_name).as_posix()}", None


def get_service_engine(service_name: str) -> Engine:
    url, schema = resolve_service_db_url(service_name)
    cache_key = (url, schema or "")
    if cache_key in _svc_engines:
        return _svc_engines[cache_key]

    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)

    is_sqlite = url.startswith("sqlite")
    connect_args: dict[str, Any] = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=not is_sqlite,
        future=True,
    )
    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _configure_sqlite(dbapi_conn: Any, _rec: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    elif schema:

        @event.listens_for(engine, "connect")
        def _configure_pg_schema(dbapi_conn: Any, _rec: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
            cursor.execute(f'SET search_path TO "{schema}", public')
            cursor.close()
            dbapi_conn.commit()

        @event.listens_for(engine, "checkout")
        def _ensure_pg_search_path(dbapi_conn: Any, _rec: Any, _proxy: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute(f'SET search_path TO "{schema}", public')
            cursor.close()
            dbapi_conn.commit()

    @event.listens_for(engine, "before_cursor_execute")
    def _sandbox_db_fault_hook(
        _conn: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        upper_stmt = statement.lstrip().upper()
        if upper_stmt.startswith(("PRAGMA", "CREATE ", "SET ")):
            return
        from simulator.common.fault_hooks import apply_db_fault_hook

        apply_db_fault_hook(service_name)

    _svc_engines[cache_key] = engine
    return engine


def init_service_tables(
    service_name: str,
    base: type[DeclarativeBase],
    seed_fn: Callable[[Session], None] | None = None,
) -> None:
    engine = get_service_engine(service_name)
    _, schema = resolve_service_db_url(service_name)
    if schema:
        with engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
    base.metadata.create_all(bind=engine)
    if seed_fn is not None:
        with Session(engine) as db:
            seed_fn(db)


def make_service_db_dependency(
    service_name: str,
) -> Callable[[], Generator[Session, None, None]]:
    """Create a FastAPI Depends() generator bound to one service's isolated DB."""

    def _get_db() -> Generator[Session, None, None]:
        url, schema = resolve_service_db_url(service_name)
        cache_key = (url, schema or "")
        if cache_key not in _svc_factories:
            _svc_factories[cache_key] = sessionmaker(
                bind=get_service_engine(service_name),
                autoflush=False,
                autocommit=False,
                expire_on_commit=False,
            )
        db = _svc_factories[cache_key]()
        try:
            yield db
        finally:
            db.close()

    return _get_db
