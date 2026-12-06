"""Database access layer for identity, memberships, sessions, and RLS context.

Functions here never set RLS context implicitly; callers bind
``app.current_user_id`` / ``app.current_tenant_id`` explicitly so a lookup about
another user can never rebind the acting user's context.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.modules.identity.models import RefreshSession, Tenant, TenantMembership, User


@dataclass(frozen=True)
class LoginCredentials:
    user_id: uuid.UUID
    password_hash: str
    is_active: bool


async def set_rls_user_context(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Bind current user ID for PostgreSQL transaction-local RLS evaluation."""
    await session.execute(
        text("SELECT set_config('app.current_user_id', :uid, true)"),
        {"uid": str(user_id)},
    )


async def set_rls_tenant_context(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Bind current tenant ID for PostgreSQL transaction-local RLS evaluation."""
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tid, true)"),
        {"tid": str(tenant_id)},
    )


async def list_active_tenants(session: AsyncSession) -> list[Tenant]:
    result = await session.execute(
        select(Tenant).where(Tenant.status == "active").order_by(Tenant.name.asc())
    )
    return list(result.scalars().all())


async def get_tenant_by_slug(session: AsyncSession, slug: str) -> Tenant | None:
    result = await session.execute(
        select(Tenant).where(Tenant.slug == slug.strip().lower(), Tenant.status == "active")
    )
    return result.scalar_one_or_none()


async def lookup_login_credentials(session: AsyncSession, email: str) -> LoginCredentials | None:
    """Pre-authentication lookup via the SECURITY DEFINER function (no user context yet)."""
    result = await session.execute(
        text("SELECT user_id, password_hash, is_active FROM auth_lookup_user_credentials(:email)"),
        {"email": email},
    )
    row = result.first()
    if row is None:
        return None
    return LoginCredentials(
        user_id=row.user_id, password_hash=row.password_hash, is_active=row.is_active
    )


async def lookup_refresh_session_owner(
    session: AsyncSession, token_hash: str
) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Return ``(session_id, user_id)`` for a refresh-token hash, before user context exists."""
    result = await session.execute(
        text("SELECT session_id, user_id FROM auth_lookup_refresh_session(:token_hash)"),
        {"token_hash": token_hash},
    )
    row = result.first()
    return (row.session_id, row.user_id) if row is not None else None


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    """Requires ``app.current_user_id`` = ``user_id`` under RLS (users are self-visible)."""
    result = await session.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def list_user_memberships(
    session: AsyncSession, user_id: uuid.UUID
) -> list[TenantMembership]:
    """All active memberships (one row per tenant/role) of the user in active tenants."""
    result = await session.execute(
        select(TenantMembership)
        .join(TenantMembership.tenant)
        .options(joinedload(TenantMembership.tenant))
        .where(
            TenantMembership.user_id == user_id,
            TenantMembership.status == "active",
            Tenant.status == "active",
        )
        .order_by(TenantMembership.created_at.asc(), TenantMembership.role.asc())
    )
    return list(result.scalars().all())


async def list_tenant_memberships_for_user(
    session: AsyncSession, *, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> list[TenantMembership]:
    """All memberships (any status) of a user in one tenant; empty if not visible."""
    result = await session.execute(
        select(TenantMembership)
        .options(joinedload(TenantMembership.tenant))
        .where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user_id,
        )
        .order_by(TenantMembership.role.asc())
    )
    return list(result.scalars().all())


async def get_refresh_session_by_id(
    session: AsyncSession, session_id: uuid.UUID
) -> RefreshSession | None:
    result = await session.execute(select(RefreshSession).where(RefreshSession.id == session_id))
    return result.scalar_one_or_none()


async def create_refresh_session(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    active_tenant_id: uuid.UUID | None,
    active_role: str | None,
    token_hash: str,
    expires_at: datetime,
) -> RefreshSession:
    record = RefreshSession(
        user_id=user_id,
        active_tenant_id=active_tenant_id,
        active_role=active_role,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    session.add(record)
    await session.flush()
    return record
