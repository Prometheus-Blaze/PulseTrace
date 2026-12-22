"""Authentication, scrypt password hashing, session validation, and 11-role RBAC enforcement."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import AuthSession, Organization, User
from backend.app.db.session import get_db

ALL_ROLES: list[str] = [
    "Enterprise Administrator",
    "Platform Operations Engineer",
    "SRE Engineer",
    "Incident Commander",
    "Application Owner",
    "Database Administrator",
    "Integration Analyst",
    "Business Process Owner",
    "Change Manager",
    "Compliance Auditor",
    "Executive Read-Only User",
]

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "Enterprise Administrator": {"*"},
    "Platform Operations Engineer": {
        "ops:read",
        "simulation:control",
        "faults:inject",
        "incidents:write",
        "incidents:transition",
        "problems:write",
        "changes:write",
        "runbooks:write",
        "runbooks:execute",
        "slos:write",
        "cmdb:write",
        "pulseql:query",
        "ai:investigate",
        "ai:approve_action",
        "benchmarks:run",
        "analytics:read",
        "audit:read",
    },
    "SRE Engineer": {
        "ops:read",
        "simulation:control",
        "faults:inject",
        "incidents:write",
        "incidents:transition",
        "problems:write",
        "changes:write",
        "runbooks:write",
        "runbooks:execute",
        "slos:write",
        "pulseql:query",
        "ai:investigate",
        "ai:approve_action",
        "benchmarks:run",
        "analytics:read",
        "audit:read",
    },
    "Incident Commander": {
        "ops:read",
        "incidents:write",
        "incidents:transition",
        "problems:write",
        "runbooks:execute",
        "pulseql:query",
        "ai:investigate",
        "ai:approve_action",
        "analytics:read",
        "audit:read",
    },
    "Application Owner": {
        "ops:read",
        "incidents:write",
        "changes:write",
        "runbooks:write",
        "pulseql:query",
        "ai:investigate",
        "analytics:read",
    },
    "Database Administrator": {
        "ops:read",
        "faults:inject",
        "incidents:write",
        "incidents:transition",
        "problems:write",
        "runbooks:execute",
        "pulseql:query",
        "ai:investigate",
        "analytics:read",
    },
    "Integration Analyst": {
        "ops:read",
        "incidents:write",
        "problems:write",
        "pulseql:query",
        "ai:investigate",
        "analytics:read",
    },
    "Business Process Owner": {
        "ops:read",
        "incidents:write",
        "changes:write",
        "slos:write",
        "pulseql:query",
        "ai:investigate",
        "analytics:read",
    },
    "Change Manager": {
        "ops:read",
        "incidents:write",
        "changes:write",
        "changes:approve",
        "pulseql:query",
        "ai:investigate",
        "analytics:read",
        "audit:read",
    },
    "Compliance Auditor": {
        "ops:read",
        "pulseql:query",
        "ai:investigate",
        "analytics:read",
        "audit:read",
    },
    "Executive Read-Only User": {
        "ops:read",
        "analytics:read",
        "pulseql:query",
    },
}

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1


def hash_password(password: str) -> str:
    """Hash a password using memory-hard scrypt with per-password cryptographic salt."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_hex(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=bytes.fromhex(salt),
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Constant-time verification against stored scrypt hash."""
    if not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6:
        return False
    _, n_s, r_s, p_s, salt_hex, expected_hex = parts
    try:
        dk = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=32,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk.hex(), expected_hex)


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_user_session(
    db: Session, user: User, *, ttl_hours: int | None = None
) -> tuple[str, AuthSession]:
    from backend.app.core.config import get_settings

    effective_ttl = ttl_hours if ttl_hours is not None else get_settings().auth_session_ttl_hours
    raw_token = f"ptk_{secrets.token_urlsafe(32)}"
    now = datetime.now(UTC)
    session_row = AuthSession(
        organization_id=user.organization_id,
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        expires_at=now + timedelta(hours=effective_ttl),
    )
    db.add(session_row)
    db.commit()
    db.refresh(session_row)
    return raw_token, session_row


def revoke_user_sessions(
    db: Session, user_id: int, *, exclude_token_hash: str | None = None
) -> int:
    """Revoke active bearer sessions for a user upon rotation, deactivation, or downgrade."""
    now = datetime.now(UTC)
    sessions = db.scalars(
        select(AuthSession).where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
        )
    ).all()
    count = 0
    for s in sessions:
        if exclude_token_hash and s.token_hash == exclude_token_hash:
            continue
        s.revoked_at = now
        count += 1
    return count


def permissions_for_role(role: str) -> set[str]:
    return set(ROLE_PERMISSIONS.get(role, set()))


def has_permission(user: User, permission: str) -> bool:
    perms = permissions_for_role(user.role)
    return "*" in perms or permission in perms


def extract_bearer_token(request: Request, token_q: str | None = None) -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    if token_q:
        from backend.app.core.config import get_settings

        if get_settings().pulsetrace_env == "production":
            return None
        return token_q.strip()
    return None


def extract_session_token(request: Request, token_q: str | None = None) -> tuple[str | None, bool]:
    """Return `(raw_token, from_cookie)` preferring Authorization header over HttpOnly cookie."""
    bearer = extract_bearer_token(request, token_q)
    if bearer:
        return bearer, False
    from backend.app.core.config import get_settings

    cookie_val = request.cookies.get(get_settings().auth_cookie_name)
    if cookie_val:
        return cookie_val.strip(), True
    return None, False


def _enforce_csrf_and_origin(request: Request) -> None:
    """Protect cookie-authenticated state-changing requests via double-submit CSRF & Origin."""
    if request.method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return
    from backend.app.core.config import get_settings

    settings = get_settings()
    origin = request.headers.get("Origin", "").strip()
    if origin and origin not in settings.cors_origins_list:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Origin '{origin}' is not permitted for cookie-authenticated mutations.",
        )
    csrf_cookie = request.cookies.get(settings.auth_csrf_cookie_name, "")
    csrf_header = request.headers.get("X-CSRF-Token", "")
    if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing or invalid CSRF token for cookie-authenticated mutation.",
        )


def resolve_authenticated_session(
    request: Request,
    token_q: str | None,
    db: Session,
) -> tuple[User, Organization, AuthSession] | None:
    raw_token, from_cookie = extract_session_token(request, token_q)
    if not raw_token:
        return None
    if from_cookie:
        _enforce_csrf_and_origin(request)

    sess = db.scalar(
        select(AuthSession).where(AuthSession.token_hash == hash_session_token(raw_token))
    )
    if sess is None or sess.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked session token.",
        )

    now = datetime.now(UTC)
    exp = sess.expires_at.replace(tzinfo=UTC) if sess.expires_at.tzinfo is None else sess.expires_at
    if exp <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session token expired.",
        )

    user = db.get(User, sess.user_id)
    if user is None or not user.is_active or user.organization_id != sess.organization_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account inactive or outside tenant boundary.",
        )

    org = db.get(Organization, user.organization_id)
    if org is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tenant organization missing.",
        )

    requested_slug = request.headers.get("X-Organization-Slug", "").strip()
    if requested_slug and requested_slug != org.slug:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Cross-organization access denied: token belongs to '{org.slug}', "
                f"not '{requested_slug}'."
            ),
        )
    return user, org, sess


def get_current_user(
    request: Request,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> User:
    resolved = resolve_authenticated_session(request, token, db)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required.",
        )
    return resolved[0]


def require_permission(permission: str) -> Any:
    """FastAPI dependency enforcing backend-authoritative RBAC checks."""

    def _checker(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' lacks permission '{permission}'.",
            )
        return user

    return _checker
