"""Tenant-isolated student profile service."""

import uuid

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.modules.identity.dependencies import TenantContext
from app.modules.identity.models import Role
from app.modules.students import repository as student_repo
from app.modules.students.models import StudentProfile
from app.modules.students.schemas import StudentProfileCreate, StudentProfileOut


def _to_out(profile: StudentProfile) -> StudentProfileOut:
    return StudentProfileOut(
        id=profile.id,
        tenant_id=profile.tenant_id,
        user_id=profile.user_id,
        roll_number=profile.roll_number,
        department=profile.department,
        graduation_year=profile.graduation_year,
    )


async def get_my_profile(session: AsyncSession, *, tenant_ctx: TenantContext) -> StudentProfileOut:
    profile = await student_repo.get_student_profile_by_user_id(
        session, tenant_id=tenant_ctx.tenant_id, user_id=tenant_ctx.user_id
    )
    if profile is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            title="Student Profile Not Found",
            detail="No student profile exists for your account in this college.",
            error_code="STUDENT_NOT_FOUND",
        )
    return _to_out(profile)


async def list_profiles(
    session: AsyncSession, *, tenant_ctx: TenantContext
) -> list[StudentProfileOut]:
    profiles = await student_repo.list_student_profiles(session, tenant_id=tenant_ctx.tenant_id)
    return [_to_out(p) for p in profiles]


async def get_profile_by_id(
    session: AsyncSession, *, tenant_ctx: TenantContext, student_id: uuid.UUID
) -> StudentProfileOut:
    profile = await student_repo.get_student_profile_by_id(
        session, tenant_id=tenant_ctx.tenant_id, student_id=student_id
    )
    if profile is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            title="Student Profile Not Found",
            detail="Student profile not found in the active college.",
            error_code="STUDENT_NOT_FOUND",
        )

    if tenant_ctx.role == Role.STUDENT and profile.user_id != tenant_ctx.user_id:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Insufficient Permissions",
            detail="Students may only view their own profile.",
            error_code="AUTH_FORBIDDEN",
        )

    return _to_out(profile)


async def create_profile(
    session: AsyncSession,
    *,
    tenant_ctx: TenantContext,
    payload: StudentProfileCreate,
) -> StudentProfileOut:
    existing = await student_repo.get_student_profile_by_user_id(
        session, tenant_id=tenant_ctx.tenant_id, user_id=payload.user_id
    )
    if existing is not None:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            title="Profile Already Exists",
            detail="A student profile already exists for this user in this college.",
            error_code="STUDENT_PROFILE_EXISTS",
        )

    profile = await student_repo.create_student_profile(
        session,
        tenant_id=tenant_ctx.tenant_id,
        user_id=payload.user_id,
        roll_number=payload.roll_number,
        department=payload.department,
        graduation_year=payload.graduation_year,
    )
    return _to_out(profile)
