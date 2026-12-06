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
TENANT_HEADER_NAME = "X-Tenant-ID"
ROLE_HEADER_NAME = "X-Active-Role"

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class AuthContext:
    user_id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    session_id: uuid.UUID
    # Requested context stored on the server-side session row. Not proof of access:
    # get_tenant_context re-verifies both against tenant_memberships.
    active_tenant_id: uuid.UUID | None
    active_role: Role | None


@dataclass(frozen=True)
class TenantContext:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    role: Role
    membership_id: uuid.UUID
    available_roles: tuple[Role, ...]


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


def _unauthenticated(detail: str, *, title: str = "Invalid Session") -> AppError:
    return AppError(
        status_code=status.HTTP_401_UNAUTHORIZED,
        title=title,
        detail=detail,
        error_code="AUTH_UNAUTHENTICATED",
    )


async def get_current_auth(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> AuthContext:
    """Validate HttpOnly access cookie, active session state, and user status."""
    settings: Settings = request.app.state.settings
    access_token = request.cookies.get(ACCESS_COOKIE_NAME)
    if not access_token:
        raise _unauthenticated(
            "You must be signed in to access this resource.", title="Authentication Required"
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
        raise _unauthenticated("Authentication token is invalid.") from exc

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        session_id = uuid.UUID(str(payload["sid"]))
    except (ValueError, KeyError) as exc:
        raise _unauthenticated("Malformed authentication claims.") from exc

    # The signature-verified subject scopes this transaction; RLS then only exposes
    # this user's session and user rows.
    await identity_repo.set_rls_user_context(db, user_id)

    refresh_record = await identity_repo.get_refresh_session_by_id(db, session_id)
    now = datetime.now(UTC)
    if (
        refresh_record is None
        or refresh_record.user_id != user_id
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
        raise _unauthenticated("User account is inactive or unavailable.", title="Unauthenticated")

    try:
        active_role = Role(refresh_record.active_role) if refresh_record.active_role else None
    except ValueError:
        active_role = None

    return AuthContext(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        session_id=refresh_record.id,
        active_tenant_id=refresh_record.active_tenant_id,
        active_role=active_role,
    )


def _parse_role_header(raw: str | None) -> Role | None:
    if raw is None or not raw.strip():
        return None
    try:
        return Role(raw.strip())
    except ValueError as exc:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            title="Invalid Role Header",
            detail=f"{ROLE_HEADER_NAME} must be one of: {', '.join(r.value for r in Role)}.",
            error_code="INVALID_ROLE_HEADER",
        ) from exc


async def get_tenant_context(
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db_session),
) -> TenantContext:
    """Resolve tenant and active role, verify both against the DB, then bind RLS context.

    ``X-Tenant-ID`` / ``X-Active-Role`` are selectors only. The user's own memberships
    are read under the user-scoped RLS policy, before any tenant context exists.
    """
    header_tenant = request.headers.get(TENANT_HEADER_NAME)
    header_role = _parse_role_header(request.headers.get(ROLE_HEADER_NAME))

    if header_tenant:
        try:
            tenant_id = uuid.UUID(header_tenant.strip())
        except ValueError as exc:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                title="Invalid Tenant Header",
                detail=f"{TENANT_HEADER_NAME} must be a valid UUID.",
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

    if header_role is not None:
        requested_role = header_role
    elif tenant_id == auth.active_tenant_id:
        requested_role = auth.active_role
    else:
        requested_role = None

    memberships = [
        m
        for m in await identity_repo.list_tenant_memberships_for_user(
            db, tenant_id=tenant_id, user_id=auth.user_id
        )
        if m.status == "active" and m.tenant.status == "active"
    ]
    if not memberships:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Tenant Access Denied",
            detail="You do not have access to this college's resources.",
            error_code="AUTH_TENANT_FORBIDDEN",
        )

    by_role = {Role(m.role): m for m in memberships}
    available = tuple(sorted(by_role, key=lambda r: r.value))

    if requested_role is not None:
        if requested_role not in by_role:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                title="Role Not Available",
                detail="Your selected role is not an active membership in this college.",
                error_code="AUTH_ROLE_FORBIDDEN",
                extensions={"available_roles": [r.value for r in available]},
            )
        active_role = requested_role
    elif len(available) == 1:
        active_role = available[0]
    else:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            title="Role Selection Required",
            detail="You hold several roles in this college; select one to continue.",
            error_code="AUTH_ROLE_SELECTION_REQUIRED",
            extensions={"available_roles": [r.value for r in available]},
        )

    await identity_repo.set_rls_tenant_context(db, tenant_id)

    return TenantContext(
        user_id=auth.user_id,
        tenant_id=tenant_id,
        role=active_role,
        membership_id=by_role[active_role].id,
        available_roles=available,
    )


def require_roles(*allowed_roles: Role) -> Callable[..., TenantContext]:
    """Dependency enforcing role-based access control on the verified active role."""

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
