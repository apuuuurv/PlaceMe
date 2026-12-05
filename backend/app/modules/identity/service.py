"""Authentication, registration, session rotation, and tenant switching logic."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.modules.identity import repository as identity_repo
from app.modules.identity.models import Role, TenantMembership, User
from app.modules.identity.schemas import (
    AuthSessionOut,
    LoginRequest,
    MembershipOut,
    RegisterRequest,
    UserOut,
)
from app.modules.students.models import StudentProfile


@dataclass
class IssuedTokens:
    access_token: str
    refresh_token: str
    csrf_token: str
    session_out: AuthSessionOut


def _build_session_out(
    *,
    user: User,
    memberships: list[TenantMembership],
    active_tenant_id: uuid.UUID | None,
) -> AuthSessionOut:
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
    active_role: Role | None = None
    if active_tenant_id is not None:
        for m in membership_dtos:
            if m.tenant_id == active_tenant_id:
                active_role = m.role
                break

    return AuthSessionOut(
        user=UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
        ),
        active_tenant_id=active_tenant_id,
        active_role=active_role,
        memberships=membership_dtos,
    )


async def _issue_tokens_for_user(
    session: AsyncSession,
    *,
    settings: Settings,
    user: User,
    memberships: list[TenantMembership],
    active_tenant_id: uuid.UUID | None,
) -> IssuedTokens:
    raw_refresh = generate_opaque_token(48)
    refresh_hash = hash_token(raw_refresh)
    expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)

    refresh_record = await identity_repo.create_refresh_session(
        session,
        user_id=user.id,
        active_tenant_id=active_tenant_id,
        token_hash=refresh_hash,
        expires_at=expires_at,
    )

    session_out = _build_session_out(
        user=user,
        memberships=memberships,
        active_tenant_id=active_tenant_id,
    )

    access_token = create_access_token(
        user_id=user.id,
        session_id=refresh_record.id,
        tenant_id=active_tenant_id,
        role=session_out.active_role.value if session_out.active_role else None,
        secret=settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
        expires_minutes=settings.access_token_expire_minutes,
    )

    return IssuedTokens(
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=generate_opaque_token(32),
        session_out=session_out,
    )


async def register_student(
    session: AsyncSession,
    *,
    settings: Settings,
    payload: RegisterRequest,
) -> IssuedTokens:
    """Register a new student user within an existing active tenant."""
    tenant = await identity_repo.get_tenant_by_slug(session, payload.tenant_slug)
    if tenant is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            title="Tenant Not Found",
            detail=f"No active college found for slug '{payload.tenant_slug}'.",
            error_code="TENANT_NOT_FOUND",
        )

    normalized_email = payload.email.strip().lower()
    existing_user = await identity_repo.get_user_by_email(session, normalized_email)
    if existing_user is not None:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            title="Email Already Registered",
            detail="An account with this email address already exists.",
            error_code="AUTH_EMAIL_EXISTS",
        )

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        is_active=True,
    )
    session.add(user)
    await session.flush()

    await identity_repo.set_rls_user_context(session, user.id)
    await identity_repo.set_rls_tenant_context(session, tenant.id)

    membership = TenantMembership(
        tenant_id=tenant.id,
        user_id=user.id,
        role=Role.STUDENT.value,
        status="active",
    )
    session.add(membership)

    roll_number = (
        payload.roll_number.strip()
        if payload.roll_number and payload.roll_number.strip()
        else f"STU-{str(user.id)[:8].upper()}"
    )
    profile = StudentProfile(
        tenant_id=tenant.id,
        user_id=user.id,
        roll_number=roll_number,
        department=payload.department.strip(),
        graduation_year=payload.graduation_year,
    )
    session.add(profile)
    await session.flush()

    memberships = await identity_repo.list_user_memberships(session, user.id)
    issued = await _issue_tokens_for_user(
        session,
        settings=settings,
        user=user,
        memberships=memberships,
        active_tenant_id=tenant.id,
    )
    await session.commit()
    return issued


async def login_user(
    session: AsyncSession,
    *,
    settings: Settings,
    payload: LoginRequest,
) -> IssuedTokens:
    """Authenticate credentials and issue session cookies."""
    user = await identity_repo.get_user_by_email(session, payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Invalid Credentials",
            detail="Invalid email or password.",
            error_code="AUTH_INVALID_CREDENTIALS",
        )

    if not user.is_active:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Account Disabled",
            detail="This user account is disabled.",
            error_code="AUTH_ACCOUNT_DISABLED",
        )

    memberships = await identity_repo.list_user_memberships(session, user.id)
    if not memberships:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="No Tenant Membership",
            detail="Your account does not have an active college membership.",
            error_code="AUTH_NO_MEMBERSHIP",
        )

    active_tenant_id: uuid.UUID | None = memberships[0].tenant_id
    if payload.tenant_slug:
        requested_slug = payload.tenant_slug.strip().lower()
        matched = next(
            (m for m in memberships if m.tenant.slug == requested_slug),
            None,
        )
        if matched is None:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                title="Tenant Access Denied",
                detail="You do not belong to the requested college.",
                error_code="AUTH_TENANT_FORBIDDEN",
            )
        active_tenant_id = matched.tenant_id

    issued = await _issue_tokens_for_user(
        session,
        settings=settings,
        user=user,
        memberships=memberships,
        active_tenant_id=active_tenant_id,
    )
    await session.commit()
    return issued


async def refresh_user_session(
    session: AsyncSession,
    *,
    settings: Settings,
    raw_refresh_token: str | None,
) -> IssuedTokens:
    """Rotate a valid refresh session cookie and issue a fresh access JWT."""
    if not raw_refresh_token:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Unauthenticated",
            detail="Missing refresh session.",
            error_code="AUTH_UNAUTHENTICATED",
        )

    existing = await identity_repo.get_refresh_session_by_hash(
        session, hash_token(raw_refresh_token)
    )
    now = datetime.now(UTC)
    if existing is None or existing.revoked_at is not None or existing.expires_at <= now:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Session Expired",
            detail="Your session has expired or been revoked. Please sign in again.",
            error_code="AUTH_SESSION_EXPIRED",
        )

    user = await identity_repo.get_user_by_id(session, existing.user_id)
    if user is None or not user.is_active:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Unauthenticated",
            detail="User account is unavailable.",
            error_code="AUTH_UNAUTHENTICATED",
        )

    existing.revoked_at = now
    memberships = await identity_repo.list_user_memberships(session, user.id)
    active_tenant_id = existing.active_tenant_id
    if active_tenant_id and not any(m.tenant_id == active_tenant_id for m in memberships):
        active_tenant_id = memberships[0].tenant_id if memberships else None

    issued = await _issue_tokens_for_user(
        session,
        settings=settings,
        user=user,
        memberships=memberships,
        active_tenant_id=active_tenant_id,
    )
    await session.commit()
    return issued


async def logout_session(
    session: AsyncSession,
    *,
    session_id: uuid.UUID | None,
    raw_refresh_token: str | None,
) -> None:
    """Revoke the active refresh session in the database."""
    now = datetime.now(UTC)
    if session_id is not None:
        record = await identity_repo.get_refresh_session_by_id(session, session_id)
        if record is not None and record.revoked_at is None:
            record.revoked_at = now
    elif raw_refresh_token:
        record = await identity_repo.get_refresh_session_by_hash(
            session, hash_token(raw_refresh_token)
        )
        if record is not None and record.revoked_at is None:
            record.revoked_at = now
    await session.commit()


async def switch_active_tenant(
    session: AsyncSession,
    *,
    settings: Settings,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    target_tenant_id: uuid.UUID,
) -> IssuedTokens:
    """Switch active tenant context after verifying membership."""
    membership = await identity_repo.get_active_membership(
        session, tenant_id=target_tenant_id, user_id=user_id
    )
    if membership is None:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Tenant Access Denied",
            detail="You do not have an active membership in this college.",
            error_code="AUTH_TENANT_FORBIDDEN",
        )

    user = await identity_repo.get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Unauthenticated",
            detail="User account is unavailable.",
            error_code="AUTH_UNAUTHENTICATED",
        )

    old_session = await identity_repo.get_refresh_session_by_id(session, session_id)
    if old_session is not None and old_session.revoked_at is None:
        old_session.revoked_at = datetime.now(UTC)

    memberships = await identity_repo.list_user_memberships(session, user.id)
    issued = await _issue_tokens_for_user(
        session,
        settings=settings,
        user=user,
        memberships=memberships,
        active_tenant_id=target_tenant_id,
    )
    await session.commit()
    return issued
