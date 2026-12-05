"""Tenant-scoped student profile endpoints for RBAC and isolation verification."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.modules.identity.dependencies import TenantContext, require_roles
from app.modules.identity.models import Role
from app.modules.students import service as student_service
from app.modules.students.schemas import StudentProfileCreate, StudentProfileOut

router = APIRouter(prefix="/api/v1/students", tags=["Students"])


@router.get("/me", response_model=StudentProfileOut, status_code=status.HTTP_200_OK)
async def get_my_student_profile(
    tenant_ctx: TenantContext = Depends(require_roles(Role.STUDENT)),
    db: AsyncSession = Depends(get_db_session),
) -> StudentProfileOut:
    return await student_service.get_my_profile(db, tenant_ctx=tenant_ctx)


@router.get("", response_model=list[StudentProfileOut], status_code=status.HTTP_200_OK)
async def list_tenant_students(
    tenant_ctx: TenantContext = Depends(
        require_roles(
            Role.TNP_ADMIN,
            Role.UNIVERSITY_ADMIN,
            Role.ASSESSOR,
            Role.RECRUITER,
        )
    ),
    db: AsyncSession = Depends(get_db_session),
) -> list[StudentProfileOut]:
    return await student_service.list_profiles(db, tenant_ctx=tenant_ctx)


@router.post("", response_model=StudentProfileOut, status_code=status.HTTP_201_CREATED)
async def create_tenant_student(
    payload: StudentProfileCreate,
    tenant_ctx: TenantContext = Depends(require_roles(Role.TNP_ADMIN, Role.UNIVERSITY_ADMIN)),
    db: AsyncSession = Depends(get_db_session),
) -> StudentProfileOut:
    return await student_service.create_profile(db, tenant_ctx=tenant_ctx, payload=payload)


@router.get("/{student_id}", response_model=StudentProfileOut, status_code=status.HTTP_200_OK)
async def get_tenant_student(
    student_id: uuid.UUID,
    tenant_ctx: TenantContext = Depends(
        require_roles(
            Role.STUDENT,
            Role.TNP_ADMIN,
            Role.UNIVERSITY_ADMIN,
            Role.ASSESSOR,
            Role.RECRUITER,
        )
    ),
    db: AsyncSession = Depends(get_db_session),
) -> StudentProfileOut:
    return await student_service.get_profile_by_id(db, tenant_ctx=tenant_ctx, student_id=student_id)
