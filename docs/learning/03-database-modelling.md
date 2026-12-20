# Learning Guide 03 — Database Modelling & Migrations

## Representing a Directed Dependency Graph in SQL
A CMDB is a directed graph: nodes are `config_items`, edges are `ci_relationships(source_ci_id, target_ci_id, relationship_type)`.
- **Upstream callers / impacted parents:** traverse incoming edges (`target → source`).
- **Downstream dependencies:** traverse outgoing edges (`source → target`).
Because enterprise service graphs are modest in size (dozens to low thousands of CIs), BFS in Python (`cmdb_service.py`) over indexed edge lookups is fast, cycle-safe (`visited` set), readable, and database-portable — avoiding a premature graph database dependency.

## Why Migrations (Alembic) Instead of `create_all()` in Production
`Base.metadata.create_all()` only creates missing tables; it cannot alter columns, add constraints, backfill data, or roll back safely. Alembic tracks ordered versioned migrations (`backend/alembic/versions/0001_initial_schema.py`) so every schema evolution is reproducible and reversible.

## SQLite WAL Mode vs PostgreSQL
In local mode, SQLite runs with:
- `PRAGMA journal_mode=WAL` (concurrent readers with one writer — essential for multi-process services)
- `PRAGMA busy_timeout=5000` (waits instead of throwing immediate `database is locked`)
- `PRAGMA foreign_keys=ON` (SQLite disables FK enforcement by default!)

In Docker/production, switch `DATABASE_URL` to PostgreSQL for true row-level locking, MVCC concurrency, and advanced indexing.
