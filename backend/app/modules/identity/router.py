"""HTTP endpoints for authentication, sessions, and tenant discovery."""

import logging

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import get_db_session
from app.core.exceptions import AppError
from app.core.logging import log_event
from app.core.rate_limit import LoginRateLimiter
from app.modules.identity import repository as identity_repo
from app.modules.identity import service as identity_service
from app.modules.identity.dependencies import (
    REFRESH_COOKIE_NAME,
    AuthContext,
    clear_auth_cookies,
    get_current_auth,
    set_auth_cookies,
)
from app.modules.identity.schemas import (
    AuthSessionOut,
    LoginRequest,
    RegisterRequest,
    SwitchTenantRequest,
    TenantPublicOut,
)

logger = logging.getLogger(__name__)

auth_router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
tenants_router = APIRouter(prefix="/api/v1/tenants", tags=["Tenants"])


def _set_cookies(response: Response, settings: Settings, issued) -> None:
    set_auth_cookies(
        response,
        settings=settings,
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
    )


@auth_router.post(
    "/register",
    response_model=AuthSessionOut,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
) -> AuthSessionOut:
    """Student self-registration. Disabled unless ALLOW_PUBLIC_REGISTRATION=true."""
    settings: Settings = request.app.state.settings
    issued = await identity_service.register_student(db, settings=settings, payload=payload)
    _set_cookies(response, settings, issued)
    return issued.session_out


@auth_router.post("/login", response_model=AuthSessionOut, status_code=status.HTTP_200_OK)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
) -> AuthSessionOut:
    """Sign in. Failed attempts are throttled per client IP and per email (in-process)."""
    settings: Settings = request.app.state.settings
    limiter: LoginRateLimiter = request.app.state.login_rate_limiter
    # Direct peer address. Behind a proxy this is the proxy's address unless the
    # server is configured to trust forwarded headers (production preparation).
    client_ip = request.client.host if request.client else "unknown"
    email = str(payload.email)

    if settings.login_rate_limit_enabled:
        retry_after = limiter.retry_after(ip=client_ip, email=email)
        if retry_after is not None:
            # Logged, not audited: throttled requests must not grow the audit table.
            logger.warning(
                "Login attempt throttled",
                extra=log_event("auth.login.rate_limited", retry_after=retry_after),
            )
            raise AppError(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                title="Too Many Attempts",
                detail="Too many sign-in attempts. Please wait and try again.",
                error_code="AUTH_RATE_LIMITED",
                headers={"Retry-After": str(retry_after)},
            )

    try:
        issued = await identity_service.login_user(db, settings=settings, payload=payload)
    except AppError as exc:
        if settings.login_rate_limit_enabled and exc.error_code == "AUTH_INVALID_CREDENTIALS":
            limiter.record_failure(ip=client_ip, email=email)
        raise
    _set_cookies(response, settings, issued)
    return issued.session_out


@auth_router.post("/refresh", response_model=AuthSessionOut, status_code=status.HTTP_200_OK)
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
) -> AuthSessionOut:
    settings: Settings = request.app.state.settings
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    issued = await identity_service.refresh_user_session(
        db, settings=settings, raw_refresh_token=raw_refresh
    )
    _set_cookies(response, settings, issued)
    return issued.session_out


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    settings: Settings = request.app.state.settings
    await identity_service.logout_session(db, auth=auth)
    clear_auth_cookies(response, settings=settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@auth_router.get("/me", response_model=AuthSessionOut, status_code=status.HTTP_200_OK)
async def me(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db_session),
) -> AuthSessionOut:
    """Current session; tenant and role are re-verified against the database."""
    return await identity_service.get_session_state(db, auth=auth)


@auth_router.post("/switch-tenant", response_model=AuthSessionOut, status_code=status.HTTP_200_OK)
async def switch_tenant(
    payload: SwitchTenantRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db_session),
) -> AuthSessionOut:
    """Switch active tenant and/or active role (the target tenant may be the current one)."""
    settings: Settings = request.app.state.settings
    issued = await identity_service.switch_active_context(
        db,
        settings=settings,
        auth=auth,
        target_tenant_id=payload.tenant_id,
        requested_role=payload.role,
    )
    _set_cookies(response, settings, issued)
    return issued.session_out


@tenants_router.get("", response_model=list[TenantPublicOut], status_code=status.HTTP_200_OK)
async def list_tenants(db: AsyncSession = Depends(get_db_session)) -> list[TenantPublicOut]:
    """Public college directory for the sign-in form (slug and name only)."""
    tenants = await identity_repo.list_active_tenants(db)
    return [TenantPublicOut(slug=t.slug, name=t.name) for t in tenants]
