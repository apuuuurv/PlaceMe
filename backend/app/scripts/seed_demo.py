"""Repeatable idempotent seed script for local demonstration colleges and role accounts."""

import asyncio
import logging
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import build_async_engine, build_session_factory
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.modules.identity.models import Role, Tenant, TenantMembership, User
from app.modules.identity.repository import set_rls_tenant_context, set_rls_user_context
from app.modules.students.models import StudentProfile

logger = logging.getLogger(__name__)

DEMO_TENANTS = [
    ("northbridge-tech", "Northbridge Institute of Technology"),
    ("southgate-univ", "Southgate University"),
]

DEMO_USERS = [
    ("student@northbridge.demo", "Aarav Sharma", "northbridge-tech", Role.STUDENT, "NB-2027-001"),
    ("tnp@northbridge.demo", "Priya Nair", "northbridge-tech", Role.TNP_ADMIN, None),
    ("recruiter@northbridge.demo", "Rohan Mehta", "northbridge-tech", Role.RECRUITER, None),
    ("assessor@northbridge.demo", "Dr. Kavita Rao", "northbridge-tech", Role.ASSESSOR, None),
    ("admin@northbridge.demo", "Vikram Desai", "northbridge-tech", Role.UNIVERSITY_ADMIN, None),
    ("student@southgate.demo", "Meera Iyer", "southgate-univ", Role.STUDENT, "SG-2027-001"),
]


async def _get_or_create_tenant(session: AsyncSession, slug: str, name: str) -> Tenant:
    result = await session.execute(select(Tenant).where(Tenant.slug == slug))
    tenant = result.scalar_one_or_none()
    if tenant is not None:
        return tenant
    tenant = Tenant(slug=slug, name=name, status="active")
    session.add(tenant)
    await session.flush()
    return tenant


async def seed_demo_data() -> None:
    """Create demonstration colleges and synthetic users for all roles."""
    settings = get_settings()
    configure_logging(settings.log_level)

    if settings.is_production:
        raise RuntimeError("Demo seed script must never run in production environment.")

    demo_password = os.getenv("DEMO_SEED_PASSWORD", "PlaceMeDemo!2026")
    password_hash = hash_password(demo_password)

    engine = build_async_engine(settings)
    session_factory = build_session_factory(engine)

    try:
        async with session_factory() as session:
            tenants_by_slug: dict[str, Tenant] = {}
            for slug, name in DEMO_TENANTS:
                tenants_by_slug[slug] = await _get_or_create_tenant(session, slug, name)

            for email, full_name, tenant_slug, role, roll_number in DEMO_USERS:
                tenant = tenants_by_slug[tenant_slug]
                user_res = await session.execute(select(User).where(User.email == email))
                user = user_res.scalar_one_or_none()
                if user is None:
                    user = User(
                        email=email,
                        password_hash=password_hash,
                        full_name=full_name,
                        is_active=True,
                    )
                    session.add(user)
                    await session.flush()

                await set_rls_user_context(session, user.id)
                await set_rls_tenant_context(session, tenant.id)

                mem_res = await session.execute(
                    select(TenantMembership).where(
                        TenantMembership.tenant_id == tenant.id,
                        TenantMembership.user_id == user.id,
                        TenantMembership.role == role.value,
                    )
                )
                if mem_res.scalar_one_or_none() is None:
                    session.add(
                        TenantMembership(
                            tenant_id=tenant.id,
                            user_id=user.id,
                            role=role.value,
                            status="active",
                        )
                    )

                if role == Role.STUDENT and roll_number is not None:
                    prof_res = await session.execute(
                        select(StudentProfile).where(
                            StudentProfile.tenant_id == tenant.id,
                            StudentProfile.user_id == user.id,
                        )
                    )
                    if prof_res.scalar_one_or_none() is None:
                        session.add(
                            StudentProfile(
                                tenant_id=tenant.id,
                                user_id=user.id,
                                roll_number=roll_number,
                                department="Computer Science",
                                graduation_year=2027,
                            )
                        )

            await session.commit()
            logger.info("Seeded %d tenants and %d demo users.", len(DEMO_TENANTS), len(DEMO_USERS))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed_demo_data())
