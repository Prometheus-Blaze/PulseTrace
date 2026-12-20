"""CLI helper to bootstrap an initial Enterprise Administrator password locally."""

from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

from sqlalchemy import select

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.core.rbac import hash_password
from backend.app.db.models import AuditEvent, Organization, User
from backend.app.db.seed import NORTHSTAR_SLUG, seed_northstar
from backend.app.db.session import SessionLocal


def main() -> None:
    password = os.getenv("PULSETRACE_ADMIN_PASSWORD", "").strip()
    if not password:
        password = getpass.getpass("Enter Enterprise Administrator password (min 10 chars): ")
    if len(password) < 10:
        raise SystemExit("Password must be at least 10 characters.")

    with SessionLocal() as db:
        seed_northstar(db)
        org = db.scalar(select(Organization).where(Organization.slug == NORTHSTAR_SLUG))
        assert org is not None
        admin = db.scalar(
            select(User).where(
                User.organization_id == org.id,
                User.email_synthetic == "admin@northstar.example",
            )
        )
        assert admin is not None
        admin.password_hash = hash_password(password)
        db.add(
            AuditEvent(
                organization_id=org.id,
                actor_type="cli",
                actor_id="bootstrap_admin",
                action="ADMIN_BOOTSTRAPPED",
                resource_type="auth",
                resource_id=admin.email_synthetic,
                details_json={"role": admin.role},
            )
        )
        db.commit()
        print(f"Bootstrapped Enterprise Administrator: {admin.email_synthetic}")


if __name__ == "__main__":
    main()
