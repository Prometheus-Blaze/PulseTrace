"""Authentication, locked admin bootstrap, rate limiting, rotation, and 11-role user API."""

from __future__ import annotations

import secrets
import threading
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_default_org
from backend.app.core.config import get_settings
from backend.app.core.rate_limiter import get_rate_limiter
from backend.app.core.rbac import (
    ALL_ROLES,
    create_user_session,
    extract_session_token,
    get_current_user,
    hash_password,
    hash_session_token,
    permissions_for_role,
    require_permission,
    revoke_user_sessions,
    verify_password,
)
from backend.app.core.self_telemetry import get_self_telemetry
from backend.app.db.models import AuditEvent, AuthSession, Organization, Team, User
from backend.app.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])

_BOOTSTRAP_LOCK = threading.Lock()


def reset_login_rate_limits() -> None:
    """Clear login failure rate-limit buckets (primarily for test isolation)."""
    get_rate_limiter().clear()


def _set_auth_cookies(response: Response, raw_token: str) -> str:
    settings = get_settings()
    csrf_token = secrets.token_urlsafe(24)
    max_age = settings.auth_session_ttl_hours * 3600
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=settings.auth_csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        max_age=max_age,
        path="/",
    )
    return csrf_token


def _clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(key=settings.auth_cookie_name, path="/")
    response.delete_cookie(key=settings.auth_csrf_cookie_name, path="/")


class BootstrapAdminRequest(BaseModel):
    email_synthetic: str = Field(default="admin@northstar.example", min_length=5, max_length=160)
    password: str = Field(..., min_length=10, max_length=128)


class LoginRequest(BaseModel):
    email_synthetic: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=10, max_length=128)


class UserCreateRequest(BaseModel):
    email_synthetic: str = Field(..., min_length=5, max_length=160)
    display_name: str = Field(..., min_length=2, max_length=120)
    role: str = Field(..., min_length=3, max_length=64)
    team_code: str | None = Field(default=None, max_length=50)
    password: str = Field(..., min_length=10, max_length=128)
    must_rotate_password: bool = False


class UserRoleUpdateRequest(BaseModel):
    role: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None
    team_code: str | None = Field(default=None, max_length=50)
    must_rotate_password: bool | None = None


def _audit(
    db: Session,
    org_id: int,
    *,
    actor: str,
    action: str,
    resource_id: str,
    details: dict[str, Any],
) -> None:
    db.add(
        AuditEvent(
            organization_id=org_id,
            actor_type="user",
            actor_id=actor,
            action=action,
            resource_type="auth",
            resource_id=resource_id,
            details_json=details,
        )
    )


def _serialize_user(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "organization_id": user.organization_id,
        "email_synthetic": user.email_synthetic,
        "display_name": user.display_name,
        "role": user.role,
        "is_active": user.is_active,
        "must_rotate_password": user.must_rotate_password,
        "has_password": bool(user.password_hash),
        "permissions": sorted(permissions_for_role(user.role)),
        "team_id": user.team_id,
    }


def _check_and_prune_rate_limit(org_slug: str, email: str) -> tuple[bool, int]:
    settings = get_settings()
    bucket = f"login:{org_slug}:{email.strip().lower()}"
    limited = get_rate_limiter().is_limited(
        bucket,
        limit=settings.auth_rate_limit_max_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
    return limited, settings.auth_rate_limit_window_seconds


def _record_failed_login(org_slug: str, email: str) -> None:
    settings = get_settings()
    bucket = f"login:{org_slug}:{email.strip().lower()}"
    get_rate_limiter().hit(
        bucket,
        limit=settings.auth_rate_limit_max_attempts + 1,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
    get_self_telemetry().record_auth_failure(email.strip().lower())


def _clear_failed_logins(org_slug: str, email: str) -> None:
    get_rate_limiter().clear(f"login:{org_slug}:{email.strip().lower()}")


@router.get("/status")
def auth_status(
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Check whether initial administrator password bootstrap has been completed."""
    configured_users = db.scalars(
        select(User.id).where(
            User.organization_id == org.id,
            User.password_hash.is_not(None),
        )
    ).all()
    return {
        "bootstrap_required": len(configured_users) == 0,
        "organization_slug": org.slug,
        "supported_roles": ALL_ROLES,
    }


@router.post("/bootstrap", status_code=status.HTTP_201_CREATED)
def bootstrap_admin(
    payload: BootstrapAdminRequest,
    response: Response,
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Initialize password for Enterprise Administrator atomically when zero credentials exist."""
    with _BOOTSTRAP_LOCK:
        if db.bind and db.bind.dialect.name == "postgresql":
            db.scalar(select(Organization.id).where(Organization.id == org.id).with_for_update())
        existing_with_pw = db.scalars(
            select(User.id).where(
                User.organization_id == org.id,
                User.password_hash.is_not(None),
            )
        ).all()
        if existing_with_pw:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bootstrap already completed; sign in as Enterprise Administrator.",
            )

        user = db.scalar(
            select(User).where(
                User.organization_id == org.id,
                User.email_synthetic == payload.email_synthetic,
            )
        )
        if user is None:
            user = User(
                organization_id=org.id,
                email_synthetic=payload.email_synthetic,
                display_name="Enterprise Administrator",
                role="Enterprise Administrator",
                is_active=True,
            )
            db.add(user)
        elif user.role != "Enterprise Administrator":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Initial bootstrap must target an Enterprise Administrator account.",
            )

        user.password_hash = hash_password(payload.password)
        user.must_rotate_password = False
        db.flush()
        _audit(
            db,
            org.id,
            actor=user.email_synthetic,
            action="ADMIN_BOOTSTRAPPED",
            resource_id=user.email_synthetic,
            details={"role": user.role},
        )
        token, sess = create_user_session(db, user)
        csrf_token = _set_auth_cookies(response, token)
        return {
            "access_token": token,
            "csrf_token": csrf_token,
            "token_type": "bearer",
            "expires_at": sess.expires_at.isoformat(),
            "user": _serialize_user(user),
        }


@router.post("/login")
def login(
    payload: LoginRequest,
    response: Response,
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    limited, window_s = _check_and_prune_rate_limit(org.slug, payload.email_synthetic)
    if limited:
        _audit(
            db,
            org.id,
            actor=payload.email_synthetic,
            action="LOGIN_RATE_LIMITED",
            resource_id=payload.email_synthetic,
            details={"window_seconds": window_s},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts; retry later.",
            headers={"Retry-After": str(window_s)},
        )

    user = db.scalar(
        select(User).where(
            User.organization_id == org.id,
            User.email_synthetic == payload.email_synthetic,
        )
    )
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        _record_failed_login(org.slug, payload.email_synthetic)
        _audit(
            db,
            org.id,
            actor=payload.email_synthetic,
            action="LOGIN_FAILED",
            resource_id=payload.email_synthetic,
            details={"reason": "invalid_credentials_or_inactive"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid synthetic email or password.",
        )

    _clear_failed_logins(org.slug, payload.email_synthetic)
    token, sess = create_user_session(db, user)
    _audit(
        db,
        org.id,
        actor=user.email_synthetic,
        action="USER_LOGIN",
        resource_id=user.email_synthetic,
        details={"role": user.role},
    )
    db.commit()
    csrf_token = _set_auth_cookies(response, token)
    return {
        "access_token": token,
        "csrf_token": csrf_token,
        "token_type": "bearer",
        "expires_at": sess.expires_at.isoformat(),
        "user": _serialize_user(user),
    }


@router.post("/guest-demo")
def guest_demo_login(
    response: Response,
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Issue a strictly read-only Executive Read-Only User session for public demo tours."""
    settings = get_settings()
    if settings.pulsetrace_env == "production" and not settings.serverless_demo_mode:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Guest demo sign-in is disabled outside sandbox/demo deployments.",
        )
    limited, retry_s = get_rate_limiter().hit(
        f"guest-demo:{org.id}",
        limit=60,
        window_seconds=60,
    )
    if limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many guest demo sign-ins right now; retry in a moment.",
            headers={"Retry-After": str(retry_s)},
        )

    guest_email = "guest@northstar.example"
    guest = db.scalar(
        select(User).where(
            User.organization_id == org.id,
            User.email_synthetic == guest_email,
        )
    )
    if guest is None:
        # Random unguessable secret: nobody can log in with a weak shared password.
        guest = User(
            organization_id=org.id,
            email_synthetic=guest_email,
            display_name="Guest Viewer (Read-Only)",
            role="Executive Read-Only User",
            password_hash=hash_password(secrets.token_urlsafe(32)),
            must_rotate_password=False,
            is_active=True,
        )
        db.add(guest)
        db.flush()
    else:
        guest.role = "Executive Read-Only User"
        guest.is_active = True

    token, sess = create_user_session(db, guest)
    _audit(
        db,
        org.id,
        actor=guest.email_synthetic,
        action="GUEST_DEMO_LOGIN",
        resource_id=guest.email_synthetic,
        details={"role": guest.role, "read_only": True},
    )
    db.commit()
    csrf_token = _set_auth_cookies(response, token)
    return {
        "access_token": token,
        "csrf_token": csrf_token,
        "token_type": "bearer",
        "expires_at": sess.expires_at.isoformat(),
        "user": _serialize_user(guest),
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    token: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    raw_token, _ = extract_session_token(request, token)
    if raw_token:
        sess = db.scalar(
            select(AuthSession).where(AuthSession.token_hash == hash_session_token(raw_token))
        )
        if sess is not None:
            sess.revoked_at = datetime.now(UTC)
    _clear_auth_cookies(response)
    _audit(
        db,
        user.organization_id,
        actor=user.email_synthetic,
        action="USER_LOGOUT",
        resource_id=user.email_synthetic,
        details={},
    )
    db.commit()
    return {"logged_out": True}


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Rotate user's password, invalidate prior sessions, and issue a fresh session token."""
    if not verify_password(payload.current_password, user.password_hash):
        _audit(
            db,
            user.organization_id,
            actor=user.email_synthetic,
            action="PASSWORD_CHANGE_FAILED",
            resource_id=user.email_synthetic,
            details={"reason": "current_password_mismatch"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect.",
        )
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="New password must differ from current password.",
        )

    user.password_hash = hash_password(payload.new_password)
    user.must_rotate_password = False
    revoked = revoke_user_sessions(db, user.id)
    _audit(
        db,
        user.organization_id,
        actor=user.email_synthetic,
        action="PASSWORD_CHANGED",
        resource_id=user.email_synthetic,
        details={"revoked_sessions": revoked},
    )
    token, sess = create_user_session(db, user)
    csrf_token = _set_auth_cookies(response, token)
    return {
        "access_token": token,
        "csrf_token": csrf_token,
        "token_type": "bearer",
        "expires_at": sess.expires_at.isoformat(),
        "revoked_prior_sessions": revoked,
        "user": _serialize_user(user),
    }


@router.post("/rotate-session")
def rotate_session(
    request: Request,
    response: Response,
    token: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Revoke current bearer/cookie session and issue a rotated session."""
    raw_token, _ = extract_session_token(request, token)
    if raw_token:
        cur = db.scalar(
            select(AuthSession).where(AuthSession.token_hash == hash_session_token(raw_token))
        )
        if cur is not None:
            cur.revoked_at = datetime.now(UTC)
    _audit(
        db,
        user.organization_id,
        actor=user.email_synthetic,
        action="SESSION_ROTATED",
        resource_id=user.email_synthetic,
        details={},
    )
    new_token, sess = create_user_session(db, user)
    csrf_token = _set_auth_cookies(response, new_token)
    return {
        "access_token": new_token,
        "csrf_token": csrf_token,
        "token_type": "bearer",
        "expires_at": sess.expires_at.isoformat(),
        "user": _serialize_user(user),
    }


@router.get("/me")
def get_me(user: User = Depends(get_current_user)) -> dict[str, Any]:
    return _serialize_user(user)


@router.get("/users")
def list_users(
    _user: User = Depends(require_permission("users:manage")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    users = db.scalars(select(User).where(User.organization_id == org.id).order_by(User.id)).all()
    return [_serialize_user(u) for u in users]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_or_set_user(
    payload: UserCreateRequest,
    actor: User = Depends(require_permission("users:manage")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    limited, retry_s = get_rate_limiter().hit(
        f"admin:{org.id}:{actor.id}",
        limit=get_settings().rate_limit_admin_per_min,
        window_seconds=60,
    )
    if limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Admin provisioning rate limit exceeded; retry shortly.",
            headers={"Retry-After": str(retry_s)},
        )
    if payload.role not in ALL_ROLES:
        raise HTTPException(status_code=422, detail=f"Unsupported role: {payload.role}")

    team_id: int | None = None
    if payload.team_code:
        team = db.scalar(
            select(Team).where(Team.organization_id == org.id, Team.code == payload.team_code)
        )
        if team is None:
            raise HTTPException(status_code=404, detail=f"Team '{payload.team_code}' not found.")
        team_id = team.id

    existing = db.scalar(
        select(User).where(
            User.organization_id == org.id,
            User.email_synthetic == payload.email_synthetic,
        )
    )
    if existing is not None:
        existing.display_name = payload.display_name
        existing.role = payload.role
        if team_id is not None:
            existing.team_id = team_id
        existing.password_hash = hash_password(payload.password)
        existing.must_rotate_password = payload.must_rotate_password
        existing.is_active = True
        revoke_user_sessions(db, existing.id)
        user = existing
    else:
        user = User(
            organization_id=org.id,
            email_synthetic=payload.email_synthetic,
            display_name=payload.display_name,
            role=payload.role,
            team_id=team_id,
            password_hash=hash_password(payload.password),
            must_rotate_password=payload.must_rotate_password,
            is_active=True,
        )
        db.add(user)
    db.flush()
    _audit(
        db,
        org.id,
        actor=actor.email_synthetic,
        action="USER_UPSERTED",
        resource_id=user.email_synthetic,
        details={"role": user.role, "team_code": payload.team_code},
    )
    db.commit()
    db.refresh(user)
    return _serialize_user(user)


@router.patch("/users/{user_id}")
def update_user_role(
    user_id: int,
    payload: UserRoleUpdateRequest,
    actor: User = Depends(require_permission("users:manage")),
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    limited, retry_s = get_rate_limiter().hit(
        f"admin:{org.id}:{actor.id}",
        limit=get_settings().rate_limit_admin_per_min,
        window_seconds=60,
    )
    if limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Admin update rate limit exceeded; retry shortly.",
            headers={"Retry-After": str(retry_s)},
        )
    target = db.get(User, user_id)
    if target is None or target.organization_id != org.id:
        raise HTTPException(status_code=404, detail="User not found.")

    if target.id == actor.id and (
        payload.is_active is False or (payload.role is not None and payload.role != actor.role)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot deactivate or downgrade their own account.",
        )

    changes: dict[str, Any] = {}
    should_revoke = False
    if payload.role is not None:
        if payload.role not in ALL_ROLES:
            raise HTTPException(status_code=422, detail=f"Unsupported role: {payload.role}")
        changes["old_role"] = target.role
        if payload.role != target.role:
            should_revoke = True
        target.role = payload.role
        changes["new_role"] = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active
        changes["is_active"] = payload.is_active
        if not payload.is_active:
            should_revoke = True
    if payload.team_code is not None:
        team = db.scalar(
            select(Team).where(Team.organization_id == org.id, Team.code == payload.team_code)
        )
        if team is None:
            raise HTTPException(status_code=404, detail=f"Team '{payload.team_code}' not found.")
        target.team_id = team.id
        changes["team_code"] = payload.team_code
    if payload.must_rotate_password is not None:
        target.must_rotate_password = payload.must_rotate_password
        changes["must_rotate_password"] = payload.must_rotate_password

    if should_revoke:
        changes["revoked_sessions"] = revoke_user_sessions(db, target.id)

    _audit(
        db,
        org.id,
        actor=actor.email_synthetic,
        action="PERMISSION_CHANGED",
        resource_id=target.email_synthetic,
        details=changes,
    )
    db.commit()
    db.refresh(target)
    return _serialize_user(target)
