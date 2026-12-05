"""FastAPI authentication, CSRF, RBAC, and tenant-isolation dependencies."""

import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import jwt
from fastapi import Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import get_db_session
from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.modules.identity import repository as identity_repo
from app.modules.identity.models import Role

ACCESS_COOKIE_NAME = "placeme_access"
REFRESH_COOKIE_NAME = "placeme_refresh"
CSRF_COOKIE_NAME = "placeme_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class AuthContext:
    user_id: uuid.UUID
    email: str
    full_name: str
    session_id: uuid.UUID
    active_tenant_id: uuid.UUID | None
    active_role: Role | None


@dataclass(frozen=True)
class TenantContext:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    role: Role
    membership_id: uuid.UUID


def set_auth_cookies(
    response: Response,
    *,
    settings: Settings,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
) -> None:
    """Attach HttpOnly session cookies and double-submit CSRF cookie."""
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.refresh_token_expire_days * 86400,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.refresh_token_expire_days * 86400,
        path="/",
    )


def clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    """Clear all authentication and CSRF cookies."""
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/", secure=settings.cookie_secure)
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME, path="/api/v1/auth", secure=settings.cookie_secure
    )
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/", secure=settings.cookie_secure)


def verify_csrf_token(request: Request) -> None:
    """Enforce double-submit CSRF header on mutating cookie-authenticated requests."""
    if request.method not in _MUTATING_METHODS:
        return
    cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME)
    header_csrf = request.headers.get(CSRF_HEADER_NAME)
    if not cookie_csrf or not header_csrf or not secrets.compare_digest(cookie_csrf, header_csrf):
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="CSRF Verification Failed",
            detail="Missing or invalid CSRF token.",
            error_code="AUTH_CSRF_INVALID",
        )


async def get_current_auth(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> AuthContext:
    """Validate HttpOnly access cookie, active session state, and user status."""
    settings: Settings = request.app.state.settings
    access_token = request.cookies.get(ACCESS_COOKIE_NAME)
    if not access_token:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Authentication Required",
            detail="You must be signed in to access this resource.",
            error_code="AUTH_UNAUTHENTICATED",
        )

    verify_csrf_token(request)

    try:
        payload = decode_access_token(
            access_token,
            secret=settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Session Expired",
            detail="Your access session has expired.",
            error_code="AUTH_SESSION_EXPIRED",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Invalid Session",
            detail="Authentication token is invalid.",
            error_code="AUTH_UNAUTHENTICATED",
        ) from exc

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        session_id = uuid.UUID(str(payload["sid"]))
        tid_raw = payload.get("tid")
        active_tenant_id = uuid.UUID(str(tid_raw)) if tid_raw else None
        role_raw = payload.get("role")
        active_role = Role(role_raw) if role_raw else None
    except (ValueError, KeyError) as exc:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Invalid Session",
            detail="Malformed authentication claims.",
            error_code="AUTH_UNAUTHENTICATED",
        ) from exc

    refresh_record = await identity_repo.get_refresh_session_by_id(db, session_id)
    now = datetime.now(UTC)
    if (
        refresh_record is None
        or refresh_record.revoked_at is not None
        or refresh_record.expires_at <= now
    ):
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Session Revoked",
            detail="Your session is no longer active.",
            error_code="AUTH_SESSION_EXPIRED",
        )

    user = await identity_repo.get_user_by_id(db, user_id)
    if user is None or not user.is_active:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Unauthenticated",
            detail="User account is inactive or unavailable.",
            error_code="AUTH_UNAUTHENTICATED",
        )

    await identity_repo.set_rls_user_context(db, user.id)

    return AuthContext(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        session_id=session_id,
        active_tenant_id=active_tenant_id,
        active_role=active_role,
    )


async def get_tenant_context(
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db_session),
) -> TenantContext:
    """Resolve and verify tenant membership, then bind PostgreSQL RLS tenant context."""
    header_tenant = request.headers.get("X-Tenant-ID")
    if header_tenant:
        try:
            tenant_id = uuid.UUID(header_tenant.strip())
        except ValueError as exc:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                title="Invalid Tenant Header",
                detail="X-Tenant-ID must be a valid UUID.",
                error_code="INVALID_TENANT_HEADER",
            ) from exc
    elif auth.active_tenant_id is not None:
        tenant_id = auth.active_tenant_id
    else:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            title="Tenant Context Required",
            detail="No active college selected.",
            error_code="TENANT_CONTEXT_REQUIRED",
        )

    membership = await identity_repo.get_active_membership(
        db, tenant_id=tenant_id, user_id=auth.user_id
    )
    if membership is None or membership.tenant.status != "active":
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Tenant Access Denied",
            detail="You do not have access to this college's resources.",
            error_code="AUTH_TENANT_FORBIDDEN",
        )

    await identity_repo.set_rls_tenant_context(db, tenant_id)

    return TenantContext(
        user_id=auth.user_id,
        tenant_id=tenant_id,
        role=Role(membership.role),
        membership_id=membership.id,
    )


def require_roles(*allowed_roles: Role) -> Callable[..., TenantContext]:
    """Dependency enforcing role-based access control within the verified tenant."""

    async def _role_guard(
        tenant_ctx: TenantContext = Depends(get_tenant_context),
    ) -> TenantContext:
        if tenant_ctx.role not in allowed_roles:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                title="Insufficient Permissions",
                detail="Your role is not authorized to perform this action.",
                error_code="AUTH_FORBIDDEN",
            )
        return tenant_ctx

    return _role_guard
