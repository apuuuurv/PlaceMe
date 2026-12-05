"""HTTP endpoints for authentication, sessions, and tenant discovery."""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import get_db_session
from app.modules.identity import repository as identity_repo
from app.modules.identity import service as identity_service
from app.modules.identity.dependencies import (
    REFRESH_COOKIE_NAME,
    AuthContext,
    clear_auth_cookies,
    get_current_auth,
    set_auth_cookies,
)
from app.modules.identity.models import Role
from app.modules.identity.schemas import (
    AuthSessionOut,
    LoginRequest,
    MembershipOut,
    RegisterRequest,
    SwitchTenantRequest,
    TenantOut,
    UserOut,
)

auth_router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
tenants_router = APIRouter(prefix="/api/v1/tenants", tags=["Tenants"])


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
    settings: Settings = request.app.state.settings
    issued = await identity_service.register_student(db, settings=settings, payload=payload)
    set_auth_cookies(
        response,
        settings=settings,
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
    )
    return issued.session_out


@auth_router.post("/login", response_model=AuthSessionOut, status_code=status.HTTP_200_OK)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db_session),
) -> AuthSessionOut:
    settings: Settings = request.app.state.settings
    issued = await identity_service.login_user(db, settings=settings, payload=payload)
    set_auth_cookies(
        response,
        settings=settings,
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
    )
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
    set_auth_cookies(
        response,
        settings=settings,
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
    )
    return issued.session_out


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    settings: Settings = request.app.state.settings
    await identity_service.logout_session(
        db,
        session_id=auth.session_id,
        raw_refresh_token=request.cookies.get(REFRESH_COOKIE_NAME),
    )
    clear_auth_cookies(response, settings=settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@auth_router.get("/me", response_model=AuthSessionOut, status_code=status.HTTP_200_OK)
async def me(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db_session),
) -> AuthSessionOut:
    memberships = await identity_repo.list_user_memberships(db, auth.user_id)
    membership_dtos = [
        MembershipOut(
            tenant_id=m.tenant_id,
            tenant_slug=m.tenant.slug,
            tenant_name=m.tenant.name,
            role=Role(m.role),
            status=m.status,
        )
        for m in memberships
    ]
    return AuthSessionOut(
        user=UserOut(
            id=auth.user_id,
            email=auth.email,
            full_name=auth.full_name,
            is_active=True,
        ),
        active_tenant_id=auth.active_tenant_id,
        active_role=auth.active_role,
        memberships=membership_dtos,
    )


@auth_router.post("/switch-tenant", response_model=AuthSessionOut, status_code=status.HTTP_200_OK)
async def switch_tenant(
    payload: SwitchTenantRequest,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db_session),
) -> AuthSessionOut:
    settings: Settings = request.app.state.settings
    issued = await identity_service.switch_active_tenant(
        db,
        settings=settings,
        user_id=auth.user_id,
        session_id=auth.session_id,
        target_tenant_id=payload.tenant_id,
    )
    set_auth_cookies(
        response,
        settings=settings,
        access_token=issued.access_token,
        refresh_token=issued.refresh_token,
        csrf_token=issued.csrf_token,
    )
    return issued.session_out


@tenants_router.get("", response_model=list[TenantOut], status_code=status.HTTP_200_OK)
async def list_tenants(db: AsyncSession = Depends(get_db_session)) -> list[TenantOut]:
    """List active colleges for sign-in and registration selection."""
    tenants = await identity_repo.list_active_tenants(db)
    return [TenantOut(id=t.id, slug=t.slug, name=t.name) for t in tenants]
