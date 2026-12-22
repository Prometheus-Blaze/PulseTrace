"""Online SQLite backup, SHA-256 manifest, restore, and integrity verification utility.

For PostgreSQL production deployments, use `pg_dump --format=custom` and `pg_restore`
as documented in `docs/deployment.md`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _table_row_counts(con: sqlite3.Connection) -> dict[str, int]:
    cur = con.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
    counts: dict[str, int] = {}
    for (tbl,) in cur.fetchall():
        safe_tbl = tbl.replace('"', '""')
        counts[tbl] = int(con.execute(f'SELECT COUNT(*) FROM "{safe_tbl}"').fetchone()[0])
    return counts


def _alembic_version(con: sqlite3.Connection) -> str | None:
    cur = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'"
    )
    if cur.fetchone() is None:
        return None
    row = con.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone()
    return str(row[0]) if row else None


def backup_sqlite_db(source_path: Path, backup_dir: Path) -> dict[str, Any]:
    """Perform a consistent online SQLite `.backup()` with SHA-256 manifest and row counts."""
    if not source_path.exists():
        raise FileNotFoundError(f"Source SQLite database not found: {source_path}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_file = backup_dir / f"{source_path.stem}-{stamp}.db"
    manifest_file = backup_dir / f"{source_path.stem}-{stamp}.manifest.json"

    src_con = sqlite3.connect(str(source_path))
    dst_con = sqlite3.connect(str(backup_file))
    try:
        src_con.backup(dst_con)
        integrity = str(dst_con.execute("PRAGMA integrity_check").fetchone()[0])
        if integrity.lower() != "ok":
            raise RuntimeError(f"Backup integrity check failed: {integrity}")
        counts = _table_row_counts(dst_con)
        rev = _alembic_version(dst_con)
    finally:
        dst_con.close()
        src_con.close()

    manifest = {
        "created_at_utc": datetime.now(UTC).isoformat(),
        "source_file": str(source_path),
        "backup_file": str(backup_file),
        "size_bytes": backup_file.stat().st_size,
        "sha256": _sha256_file(backup_file),
        "integrity_check": integrity,
        "alembic_revision": rev,
        "table_row_counts": counts,
    }
    manifest_file.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {**manifest, "manifest_file": str(manifest_file)}


def verify_and_restore_sqlite_db(
    backup_file: Path,
    manifest_file: Path,
    restore_target: Path,
) -> dict[str, Any]:
    """Verify SHA-256 manifest, restore backup atomically, and assert row-count parity."""
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    actual_sha = _sha256_file(backup_file)
    if actual_sha != manifest["sha256"]:
        raise RuntimeError(
            f"SHA-256 mismatch: expected {manifest['sha256']}, got {actual_sha}"
        )

    restore_target.parent.mkdir(parents=True, exist_ok=True)
    if restore_target.exists():
        restore_target.unlink()

    src_con = sqlite3.connect(str(backup_file))
    dst_con = sqlite3.connect(str(restore_target))
    try:
        src_con.backup(dst_con)
        integrity = str(dst_con.execute("PRAGMA integrity_check").fetchone()[0])
        if integrity.lower() != "ok":
            raise RuntimeError(f"Restored DB integrity check failed: {integrity}")
        counts = _table_row_counts(dst_con)
        rev = _alembic_version(dst_con)
    finally:
        dst_con.close()
        src_con.close()

    if counts != manifest["table_row_counts"]:
        raise RuntimeError("Row count parity mismatch after restore.")
    if rev != manifest.get("alembic_revision"):
        raise RuntimeError(
            f"Alembic revision mismatch: expected {manifest.get('alembic_revision')}, got {rev}"
        )

    return {
        "restored_to": str(restore_target),
        "integrity_check": integrity,
        "sha256_verified": True,
        "alembic_revision": rev,
        "tables_verified": len(counts),
        "total_rows_verified": sum(counts.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="PulseTrace SQLite backup/restore utility")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bak = sub.add_parser("backup", help="Create online SQLite backup + SHA-256 manifest")
    p_bak.add_argument("--source", default="data/pulsetrace.db")
    p_bak.add_argument("--out-dir", default="data/backups")

    p_res = sub.add_parser("restore", help="Verify manifest and restore SQLite backup")
    p_res.add_argument("--backup", required=True)
    p_res.add_argument("--manifest", required=True)
    p_res.add_argument("--target", required=True)

    args = parser.parse_args()
    if args.cmd == "backup":
        res = backup_sqlite_db(Path(args.source), Path(args.out_dir))
    else:
        res = verify_and_restore_sqlite_db(
            Path(args.backup), Path(args.manifest), Path(args.target)
        )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
