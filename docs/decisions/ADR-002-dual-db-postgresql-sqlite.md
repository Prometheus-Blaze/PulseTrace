# ADR-002: Dual-Database Portability (PostgreSQL Primary, SQLite WAL Local Fallback)

- **Status:** Accepted
- **Date:** 2026-12-20

## Context
Environment inspection on the development host (Windows 11, 8 GB RAM) revealed that neither Docker nor PostgreSQL (`psql`) is installed locally. At the same time, PulseTrace must target PostgreSQL in production and Docker Compose environments without rewriting application code.

## Decision
Use **SQLAlchemy 2.0** and **Alembic** with strictly portable column types and queries (`String`, `Text`, `Integer`, `Float`, `Boolean`, `DateTime(timezone=True)`, `JSON`). Support PostgreSQL via `DATABASE_URL=postgresql+psycopg://...` (default in Docker Compose) and SQLite WAL mode with `PRAGMA foreign_keys=ON` for local Dockerless execution and fast unit testing.

## Alternatives Considered
- *Require Docker/PostgreSQL immediately:* Rejected — blocks running, migrating, and testing real software on this host.
- *SQLite only:* Rejected — enterprise deployments require PostgreSQL concurrency, row-level locking, and richer indexing.

## Consequences
- Real Alembic migrations and relational foreign-key constraints execute locally right now.
- PostgreSQL-specific optimizations (JSONB GIN indexes, `pg_stat_statements`, partial indexes) must be introduced conditionally in dialect-aware Alembic migrations and validated on a PostgreSQL host before claiming Postgres performance.
