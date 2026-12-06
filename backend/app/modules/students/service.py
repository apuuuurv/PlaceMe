"""Tenant-isolated student profile service."""

import uuid

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.modules.audit.service import AuditEvent, record_event
from app.modules.identity import repository as identity_repo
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


def _user_not_found() -> AppError:
    # Same response for "no such user" and "user in another college" (RLS hides both).
    return AppError(
        status_code=status.HTTP_404_NOT_FOUND,
        title="User Not Found",
        detail="No member with that ID exists in the active college.",
        error_code="STUDENT_USER_NOT_FOUND",
    )


def _roll_number_conflict() -> AppError:
    return AppError(
        status_code=status.HTTP_409_CONFLICT,
        title="Roll Number In Use",
        detail="Another student in this college already uses that roll number.",
        error_code="STUDENT_ROLL_NUMBER_EXISTS",
    )


def _profile_exists() -> AppError:
    return AppError(
        status_code=status.HTTP_409_CONFLICT,
        title="Profile Already Exists",
        detail="A student profile already exists for this user in this college.",
        error_code="STUDENT_PROFILE_EXISTS",
    )


def _constraint_name(exc: IntegrityError) -> str | None:
    cause = getattr(exc.orig, "__cause__", None)
    name = getattr(cause, "constraint_name", None) or getattr(exc.orig, "constraint_name", None)
    return name if isinstance(name, str) else None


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
    """Create a profile for an existing student member of the active college.

    The tenant comes only from the verified context. The target user must hold an
    active ``student`` membership in that tenant; memberships in other tenants are not
    visible under RLS, so cross-tenant users are indistinguishable from unknown users.
    """
    tenant_id = tenant_ctx.tenant_id
    roll_number = payload.roll_number.strip()

    memberships = await identity_repo.list_tenant_memberships_for_user(
        session, tenant_id=tenant_id, user_id=payload.user_id
    )
    if not memberships:
        raise _user_not_found()
    if not any(m.role == Role.STUDENT.value and m.status == "active" for m in memberships):
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            title="Student Membership Required",
            detail="The user does not hold an active student membership in this college.",
            error_code="STUDENT_MEMBERSHIP_REQUIRED",
        )

    if await student_repo.get_student_profile_by_user_id(
        session, tenant_id=tenant_id, user_id=payload.user_id
    ):
        raise _profile_exists()
    if await student_repo.roll_number_exists(session, tenant_id=tenant_id, roll_number=roll_number):
        raise _roll_number_conflict()

    try:
        profile = await student_repo.create_student_profile(
            session,
            tenant_id=tenant_id,
            user_id=payload.user_id,
            roll_number=roll_number,
            department=payload.department,
            graduation_year=payload.graduation_year,
        )
        await record_event(
            session,
            event_type=AuditEvent.STUDENT_PROFILE_CREATED,
            tenant_id=tenant_id,
            actor_user_id=tenant_ctx.user_id,
            entity_type="student_profile",
            entity_id=profile.id,
            metadata={"student_user_id": payload.user_id, "actor_role": tenant_ctx.role},
        )
        await session.commit()
    except IntegrityError as exc:
        # Concurrent request won the race; nothing from this transaction persists.
        await session.rollback()
        constraint = _constraint_name(exc)
        if constraint == "uq_student_profiles_tenant_roll":
            raise _roll_number_conflict() from exc
        if constraint == "uq_student_profiles_tenant_user":
            raise _profile_exists() from exc
        if constraint == "fk_student_profiles_user_id_users":
            raise _user_not_found() from exc
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            title="Profile Conflict",
            detail="The student profile conflicts with existing data.",
            error_code="STUDENT_PROFILE_CONFLICT",
        ) from exc

    return _to_out(profile)
