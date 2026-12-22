# Data Lifecycle, Retention & Backup Policy

PulseTrace Enterprise separates mutable operational telemetry from immutable security/audit history.

## 1. Default Retention Policies (Configurable via Environment)

| Record Class | Env Variable | Default | Cleanup Behaviour |
|---|---|---:|---|
| Northstar / external spans | `RETENTION_TELEMETRY_DAYS` | `30` | Purged after expiry via `retention_service.py` |
| OTLP structured logs | `RETENTION_LOGS_DAYS` | `30` | Purged after expiry via `retention_service.py` |
| Expired auth sessions | `RETENTION_SESSIONS_DAYS` | `14` | Purged after `expires_at` cutoff |
| PulseQL & AI audit logs | `RETENTION_AI_LOGS_DAYS` | `90` | Purged after expiry |
| Incidents & timelines | `RETENTION_INCIDENTS_DAYS` | `365` | Retained for post-mortem/recurrence analysis |
| Hash-chained audit events | `RETENTION_AUDIT_DAYS` | `2555` | **NEVER deleted by automated cleanup**; export verified NDJSON archive first |

Running `apply_retention_policy(db, org_id, dry_run=True)` previews eligible row counts without mutating data.

## 2. Backup & Restore Procedures

### Local SQLite WAL Mode (Verified)

```powershell
# Online consistent backup + SHA-256 manifest + integrity check + row-count snapshot
.\.venv\Scripts\python.exe scripts\backup_restore.py backup --source data\pulsetrace.db --out-dir data\backups

# Verify manifest SHA-256, restore, and assert Alembic revision & row-count parity
.\.venv\Scripts\python.exe scripts\backup_restore.py restore `
  --backup data\backups\pulsetrace-YYYYMMDDTHHMMSSZ.db `
  --manifest data\backups\pulsetrace-YYYYMMDDTHHMMSSZ.manifest.json `
  --target data\pulsetrace-restored.db
```

### PostgreSQL Production Deployments (Documented — CI/External Host)

```bash
# Backup (custom compressed format)
pg_dump --format=custom --no-owner --dbname="$DATABASE_URL" --file="pulsetrace-$(date -u +%Y%m%dT%H%M%SZ).dump"
sha256sum pulsetrace-*.dump > pulsetrace.dump.sha256

# Restore into a fresh database
sha256sum -c pulsetrace.dump.sha256
pg_restore --clean --if-exists --no-owner --dbname="$RESTORE_DATABASE_URL" pulsetrace-*.dump
```
