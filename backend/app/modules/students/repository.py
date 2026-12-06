"""Tenant-scoped student profile repository."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.students.models import StudentProfile


async def list_student_profiles(
    session: AsyncSession, *, tenant_id: uuid.UUID
) -> list[StudentProfile]:
    result = await session.execute(
        select(StudentProfile)
        .where(StudentProfile.tenant_id == tenant_id)
        .order_by(StudentProfile.roll_number.asc())
    )
    return list(result.scalars().all())


async def get_student_profile_by_id(
    session: AsyncSession, *, tenant_id: uuid.UUID, student_id: uuid.UUID
) -> StudentProfile | None:
    result = await session.execute(
        select(StudentProfile).where(
            StudentProfile.tenant_id == tenant_id,
            StudentProfile.id == student_id,
        )
    )
    return result.scalar_one_or_none()


async def get_student_profile_by_user_id(
    session: AsyncSession, *, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> StudentProfile | None:
    result = await session.execute(
        select(StudentProfile).where(
            StudentProfile.tenant_id == tenant_id,
            StudentProfile.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def create_student_profile(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    roll_number: str,
    department: str,
    graduation_year: int,
) -> StudentProfile:
    profile = StudentProfile(
        tenant_id=tenant_id,
        user_id=user_id,
        roll_number=roll_number.strip(),
        department=department.strip(),
        graduation_year=graduation_year,
    )
    session.add(profile)
    await session.flush()
    return profile


async def roll_number_exists(
    session: AsyncSession, *, tenant_id: uuid.UUID, roll_number: str
) -> bool:
    result = await session.execute(
        select(StudentProfile.id).where(
            StudentProfile.tenant_id == tenant_id,
            StudentProfile.roll_number == roll_number,
        )
    )
    return result.first() is not None
