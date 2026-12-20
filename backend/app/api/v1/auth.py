"""Authentication, local admin bootstrap, and 11-role user management endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.deps import get_default_org
from backend.app.core.rbac import (
    ALL_ROLES,
    create_user_session,
    get_current_user,
    hash_password,
    hash_session_token,
    permissions_for_role,
    require_permission,
    verify_password,
)
from backend.app.db.models import AuditEvent, AuthSession, Organization, Team, User
from backend.app.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


class BootstrapAdminRequest(BaseModel):
    email_synthetic: str = Field(default="admin@northstar.example", min_length=5, max_length=160)
    password: str = Field(..., min_length=10, max_length=128)


class LoginRequest(BaseModel):
    email_synthetic: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)


class UserCreateRequest(BaseModel):
    email_synthetic: str = Field(..., min_length=5, max_length=160)
    display_name: str = Field(..., min_length=2, max_length=120)
    role: str = Field(..., min_length=3, max_length=64)
    team_code: str | None = Field(default=None, max_length=50)
    password: str = Field(..., min_length=10, max_length=128)


class UserRoleUpdateRequest(BaseModel):
    role: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None
    team_code: str | None = Field(default=None, max_length=50)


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
        "email_synthetic": user.email_synthetic,
        "display_name": user.display_name,
        "role": user.role,
        "is_active": user.is_active,
        "has_password": bool(user.password_hash),
        "permissions": sorted(permissions_for_role(user.role)),
        "team_id": user.team_id,
    }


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
        "supported_roles": ALL_ROLES,
    }


@router.post("/bootstrap", status_code=status.HTTP_201_CREATED)
def bootstrap_admin(
    payload: BootstrapAdminRequest,
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Initialize password for local Enterprise Administrator when zero credentials exist."""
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
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": sess.expires_at.isoformat(),
        "user": _serialize_user(user),
    }


@router.post("/login")
def login(
    payload: LoginRequest,
    org: Organization = Depends(get_default_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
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
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": sess.expires_at.isoformat(),
        "user": _serialize_user(user),
    }


@router.post("/logout")
def logout(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    auth = request.headers.get("Authorization", "")
    raw_token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if raw_token:
        sess = db.scalar(
            select(AuthSession).where(AuthSession.token_hash == hash_session_token(raw_token))
        )
        if sess is not None:
            sess.revoked_at = datetime.now(UTC)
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
        existing.is_active = True
        user = existing
    else:
        user = User(
            organization_id=org.id,
            email_synthetic=payload.email_synthetic,
            display_name=payload.display_name,
            role=payload.role,
            team_id=team_id,
            password_hash=hash_password(payload.password),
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
    target = db.get(User, user_id)
    if target is None or target.organization_id != org.id:
        raise HTTPException(status_code=404, detail="User not found.")

    changes: dict[str, Any] = {}
    if payload.role is not None:
        if payload.role not in ALL_ROLES:
            raise HTTPException(status_code=422, detail=f"Unsupported role: {payload.role}")
        changes["old_role"] = target.role
        target.role = payload.role
        changes["new_role"] = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active
        changes["is_active"] = payload.is_active
    if payload.team_code is not None:
        team = db.scalar(
            select(Team).where(Team.organization_id == org.id, Team.code == payload.team_code)
        )
        if team is None:
            raise HTTPException(status_code=404, detail=f"Team '{payload.team_code}' not found.")
        target.team_id = team.id
        changes["team_code"] = payload.team_code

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
