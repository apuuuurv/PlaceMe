"""Repeatable idempotent seed script for local demonstration colleges and role accounts.

Runs as provisioning tooling: connects with MIGRATION_DATABASE_URL (placeme_migrator)
and SET ROLE placeme_owner, never as the runtime role or the database superuser.
Forced RLS still applies to tenant-owned tables, so tenant/user context is set per row.

Run it through the one-shot tools service (the API container has no migrator URL):

    docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo
    # rotate the demo accounts' password to the current DEMO_SEED_PASSWORD:
    docker compose --profile tools run --rm migrate \
        python -m app.scripts.seed_demo --reset-passwords

DEMO_SEED_PASSWORD is required; there is no built-in default (the repository is public).
"""

import argparse
import asyncio
import logging
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings, is_placeholder_secret
from app.core.database import build_owner_engine, build_session_factory
from app.core.logging import configure_logging
from app.core.security import hash_password, validate_password_strength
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
    # One person holding two roles in the same college (Phase 01 multi-role demo).
    ("multirole@northbridge.demo", "Anil Kapoor", "northbridge-tech", Role.TNP_ADMIN, None),
    ("multirole@northbridge.demo", "Anil Kapoor", "northbridge-tech", Role.ASSESSOR, None),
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


DEMO_PASSWORD_MIN_LENGTH = 12


class DemoSeedConfigError(RuntimeError):
    """Raised when the seed is not explicitly configured with a usable demo password."""


def require_demo_password() -> str:
    """Return DEMO_SEED_PASSWORD, refusing a missing, weak or published value.

    The value is never logged or included in the error message.
    """
    value = os.getenv("DEMO_SEED_PASSWORD", "")
    if not value.strip():
        raise DemoSeedConfigError(
            "DEMO_SEED_PASSWORD is not set. Generate a local-only demo password and put "
            "it in .env (see docs/DEVELOPMENT_GUIDE.md); there is no built-in default."
        )
    if is_placeholder_secret(value):
        raise DemoSeedConfigError(
            "DEMO_SEED_PASSWORD still equals a published placeholder; choose a new value."
        )
    if len(value) < DEMO_PASSWORD_MIN_LENGTH:
        raise DemoSeedConfigError(
            f"DEMO_SEED_PASSWORD must be at least {DEMO_PASSWORD_MIN_LENGTH} characters."
        )
    try:
        validate_password_strength(value)
    except ValueError as exc:
        raise DemoSeedConfigError(f"DEMO_SEED_PASSWORD is too weak: {exc}") from None
    return value


async def seed_demo_data(*, reset_passwords: bool = False) -> None:
    """Create demonstration colleges and synthetic users for all roles.

    With ``reset_passwords`` the existing demo accounts (and only those) get their
    password hash replaced with one for the current DEMO_SEED_PASSWORD.
    """
    settings = get_settings()
    configure_logging(settings.log_level)

    if settings.is_production:
        raise RuntimeError("Demo seed script must never run in production environment.")

    password_hash = hash_password(require_demo_password())
    reset_emails: set[str] = set()

    engine = build_owner_engine(settings)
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
                elif reset_passwords and email not in reset_emails:
                    # users is not FORCE-RLS; the owner role may update it directly.
                    user.password_hash = password_hash
                    reset_emails.add(email)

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

                # Flush while this row's tenant context is still bound (forced RLS).
                await session.flush()

            await session.commit()
            logger.info(
                "Seeded %d tenants and %d demo role memberships (passwords reset: %d).",
                len(DEMO_TENANTS),
                len(DEMO_USERS),
                len(reset_emails),
            )
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Seed local demo colleges and accounts.")
    parser.add_argument(
        "--reset-passwords",
        action="store_true",
        help="Set existing demo accounts' password to the current DEMO_SEED_PASSWORD.",
    )
    args = parser.parse_args(argv)
    asyncio.run(seed_demo_data(reset_passwords=args.reset_passwords))


if __name__ == "__main__":
    main()
