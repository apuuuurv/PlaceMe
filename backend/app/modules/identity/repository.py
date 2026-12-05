"""Database access layer for identity, memberships, sessions, and RLS context."""

import uuid
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.modules.identity.models import RefreshSession, Tenant, TenantMembership, User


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


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    result = await session.execute(select(User).where(User.email == email.strip().lower()))
    return result.scalar_one_or_none()


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    result = await session.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def list_user_memberships(
    session: AsyncSession, user_id: uuid.UUID
) -> list[TenantMembership]:
    await set_rls_user_context(session, user_id)
    result = await session.execute(
        select(TenantMembership)
        .options(joinedload(TenantMembership.tenant))
        .where(
            TenantMembership.user_id == user_id,
            TenantMembership.status == "active",
        )
        .order_by(TenantMembership.created_at.asc())
    )
    return list(result.scalars().all())


async def get_active_membership(
    session: AsyncSession, *, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> TenantMembership | None:
    await set_rls_user_context(session, user_id)
    result = await session.execute(
        select(TenantMembership)
        .options(joinedload(TenantMembership.tenant))
        .where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user_id,
            TenantMembership.status == "active",
        )
    )
    return result.scalar_one_or_none()


async def get_refresh_session_by_hash(
    session: AsyncSession, token_hash: str
) -> RefreshSession | None:
    result = await session.execute(
        select(RefreshSession).where(RefreshSession.token_hash == token_hash)
    )
    return result.scalar_one_or_none()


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
    token_hash: str,
    expires_at: datetime,
) -> RefreshSession:
    record = RefreshSession(
        user_id=user_id,
        active_tenant_id=active_tenant_id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    session.add(record)
    await session.flush()
    return record
