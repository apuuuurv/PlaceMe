"""Authentication, registration, session rotation, and tenant/role switching logic.

Transaction rule: each public service function is one unit of work and commits once.
Audit rows are written inside that transaction, before ``commit()``, because the
transaction-local RLS context (needed by the audit policy) ends at commit.
"""

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import log_event
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.modules.audit.service import AuditEvent, record_event
from app.modules.identity import repository as identity_repo
from app.modules.identity.dependencies import AuthContext
from app.modules.identity.models import Role, TenantMembership, User
from app.modules.identity.schemas import (
    AuthSessionOut,
    LoginRequest,
    MembershipOut,
    RegisterRequest,
    UserOut,
)
from app.modules.students.models import StudentProfile

logger = logging.getLogger(__name__)

# Application-log event (not an audit row) for rejected public registration attempts.
REGISTRATION_REJECTED_LOG_EVENT = "auth.registration.rejected"

# Verified against when the email is unknown so response time does not reveal whether
# an account exists.
_DUMMY_PASSWORD_HASH = hash_password("timing-equaliser-not-a-real-password-1A")
_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,63}")


@dataclass
class IssuedTokens:
    access_token: str
    refresh_token: str
    csrf_token: str
    session_out: AuthSessionOut


def _invalid_credentials() -> AppError:
    return AppError(
        status_code=status.HTTP_401_UNAUTHORIZED,
        title="Invalid Credentials",
        detail="Invalid email or password.",
        error_code="AUTH_INVALID_CREDENTIALS",
    )


def roles_in_tenant(memberships: list[TenantMembership], tenant_id: uuid.UUID | None) -> list[Role]:
    """Distinct active roles the user holds in ``tenant_id`` (sorted, deterministic)."""
    if tenant_id is None:
        return []
    return sorted({Role(m.role) for m in memberships if m.tenant_id == tenant_id}, key=str)


def resolve_active_role(available: list[Role], requested: Role | None) -> Role | None:
    """Keep a still-valid requested role; auto-select only when exactly one role exists.

    Never picks among several roles on the user's behalf.
    """
    if requested is not None and requested in available:
        return requested
    if len(available) == 1:
        return available[0]
    return None


def build_session_out(
    *,
    user: User,
    memberships: list[TenantMembership],
    active_tenant_id: uuid.UUID | None,
    active_role: Role | None,
) -> AuthSessionOut:
    available = roles_in_tenant(memberships, active_tenant_id)
    verified_role = active_role if active_role in available else None
    return AuthSessionOut(
        user=UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
        ),
        active_tenant_id=active_tenant_id,
        active_role=verified_role,
        available_roles=available,
        role_selection_required=bool(available) and verified_role is None,
        memberships=[
            MembershipOut(
                tenant_id=m.tenant_id,
                tenant_slug=m.tenant.slug,
                tenant_name=m.tenant.name,
                role=Role(m.role),
                status=m.status,
            )
            for m in memberships
        ],
    )


async def _issue_tokens_for_user(
    session: AsyncSession,
    *,
    settings: Settings,
    user: User,
    memberships: list[TenantMembership],
    active_tenant_id: uuid.UUID | None,
    active_role: Role | None,
) -> IssuedTokens:
    raw_refresh = generate_opaque_token(48)
    expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)

    refresh_record = await identity_repo.create_refresh_session(
        session,
        user_id=user.id,
        active_tenant_id=active_tenant_id,
        active_role=active_role.value if active_role else None,
        token_hash=hash_token(raw_refresh),
        expires_at=expires_at,
    )

    session_out = build_session_out(
        user=user,
        memberships=memberships,
        active_tenant_id=active_tenant_id,
        active_role=active_role,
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


async def _audit_and_commit(session: AsyncSession, **event: object) -> None:
    """Persist a security event for a request that is about to fail."""
    await record_event(session, **event)  # type: ignore[arg-type]
    await session.commit()


async def register_student(
    session: AsyncSession,
    *,
    settings: Settings,
    payload: RegisterRequest,
) -> IssuedTokens:
    """Register a student in an existing tenant — only when explicitly enabled."""
    if not settings.allow_public_registration:
        # Logged, not audited: while registration is disabled every request is
        # unauthenticated and rejected before any state change, so a database row per
        # attempt would let anyone grow audit_logs at will (Phase 01 remediation, R-08).
        slug = payload.tenant_slug.strip().lower()
        logger.warning(
            "Public registration rejected",
            extra=log_event(
                REGISTRATION_REJECTED_LOG_EVENT,
                reason="registration_disabled",
                tenant_slug=slug if _SLUG_RE.fullmatch(slug) else "invalid",
            ),
        )
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Registration Disabled",
            detail="Self-registration is not available. Contact your Training & Placement office.",
            error_code="AUTH_REGISTRATION_DISABLED",
        )

    tenant = await identity_repo.get_tenant_by_slug(session, payload.tenant_slug)
    if tenant is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            title="Tenant Not Found",
            detail="No active college found for that identifier.",
            error_code="TENANT_NOT_FOUND",
        )

    normalized_email = payload.email.strip().lower()
    if await identity_repo.lookup_login_credentials(session, normalized_email) is not None:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            title="Email Already Registered",
            detail="An account with this email address already exists.",
            error_code="AUTH_EMAIL_EXISTS",
        )

    user = User(
        id=uuid.uuid4(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        is_active=True,
    )
    await identity_repo.set_rls_user_context(session, user.id)
    await identity_repo.set_rls_tenant_context(session, tenant.id)

    roll_number = (
        payload.roll_number.strip()
        if payload.roll_number and payload.roll_number.strip()
        else f"STU-{str(user.id)[:8].upper()}"
    )
    try:
        session.add(user)
        await session.flush()
        membership = TenantMembership(
            tenant_id=tenant.id, user_id=user.id, role=Role.STUDENT.value, status="active"
        )
        profile = StudentProfile(
            tenant_id=tenant.id,
            user_id=user.id,
            roll_number=roll_number,
            department=payload.department.strip(),
            graduation_year=payload.graduation_year,
        )
        session.add_all([membership, profile])
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            title="Registration Conflict",
            detail="The email address or roll number is already in use.",
            error_code="AUTH_REGISTRATION_CONFLICT",
        ) from exc

    memberships = await identity_repo.list_user_memberships(session, user.id)
    issued = await _issue_tokens_for_user(
        session,
        settings=settings,
        user=user,
        memberships=memberships,
        active_tenant_id=tenant.id,
        active_role=Role.STUDENT,
    )
    await record_event(
        session,
        event_type=AuditEvent.REGISTRATION_SUCCEEDED,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
    )
    await record_event(
        session,
        event_type=AuditEvent.MEMBERSHIP_CREATED,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        entity_type="tenant_membership",
        entity_id=membership.id,
        metadata={"role": Role.STUDENT, "source": "self_registration", "user_id": user.id},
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
    credentials = await identity_repo.lookup_login_credentials(session, payload.email)
    if credentials is None:
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        await _audit_and_commit(
            session,
            event_type=AuditEvent.LOGIN_FAILED,
            tenant_id=None,
            actor_user_id=None,
            metadata={"reason": "invalid_credentials"},
        )
        raise _invalid_credentials()

    if not verify_password(payload.password, credentials.password_hash):
        await _audit_and_commit(
            session,
            event_type=AuditEvent.LOGIN_FAILED,
            tenant_id=None,
            actor_user_id=None,
            metadata={"reason": "invalid_credentials"},
        )
        raise _invalid_credentials()

    await identity_repo.set_rls_user_context(session, credentials.user_id)

    if not credentials.is_active:
        await _audit_and_commit(
            session,
            event_type=AuditEvent.LOGIN_FAILED,
            tenant_id=None,
            actor_user_id=credentials.user_id,
            metadata={"reason": "account_disabled"},
        )
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Account Disabled",
            detail="This user account is disabled.",
            error_code="AUTH_ACCOUNT_DISABLED",
        )

    user = await identity_repo.get_user_by_id(session, credentials.user_id)
    if user is None:
        raise _invalid_credentials()

    memberships = await identity_repo.list_user_memberships(session, user.id)
    if not memberships:
        await _audit_and_commit(
            session,
            event_type=AuditEvent.LOGIN_FAILED,
            tenant_id=None,
            actor_user_id=user.id,
            metadata={"reason": "no_membership"},
        )
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="No Tenant Membership",
            detail="Your account does not have an active college membership.",
            error_code="AUTH_NO_MEMBERSHIP",
        )

    active_tenant_id = memberships[0].tenant_id
    if payload.tenant_slug:
        requested_slug = payload.tenant_slug.strip().lower()
        matched = next((m for m in memberships if m.tenant.slug == requested_slug), None)
        if matched is None:
            raise AppError(
                status_code=status.HTTP_403_FORBIDDEN,
                title="Tenant Access Denied",
                detail="You do not belong to the requested college.",
                error_code="AUTH_TENANT_FORBIDDEN",
            )
        active_tenant_id = matched.tenant_id

    available = roles_in_tenant(memberships, active_tenant_id)
    if payload.role is not None and payload.role not in available:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Role Not Available",
            detail="You do not hold the requested role in this college.",
            error_code="AUTH_ROLE_FORBIDDEN",
            extensions={"available_roles": [r.value for r in available]},
        )
    active_role = resolve_active_role(available, payload.role)

    await identity_repo.set_rls_tenant_context(session, active_tenant_id)
    issued = await _issue_tokens_for_user(
        session,
        settings=settings,
        user=user,
        memberships=memberships,
        active_tenant_id=active_tenant_id,
        active_role=active_role,
    )
    await record_event(
        session,
        event_type=AuditEvent.LOGIN_SUCCEEDED,
        tenant_id=active_tenant_id,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        metadata={
            "active_role": active_role,
            "role_selection_required": issued.session_out.role_selection_required,
        },
    )
    await session.commit()
    return issued


async def refresh_user_session(
    session: AsyncSession,
    *,
    settings: Settings,
    raw_refresh_token: str | None,
) -> IssuedTokens:
    """Rotate a valid refresh session cookie and re-verify tenant and role context."""
    expired = AppError(
        status_code=status.HTTP_401_UNAUTHORIZED,
        title="Session Expired",
        detail="Your session has expired or been revoked. Please sign in again.",
        error_code="AUTH_SESSION_EXPIRED",
    )
    if not raw_refresh_token:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Unauthenticated",
            detail="Missing refresh session.",
            error_code="AUTH_UNAUTHENTICATED",
        )

    owner = await identity_repo.lookup_refresh_session_owner(session, hash_token(raw_refresh_token))
    if owner is None:
        raise expired
    session_id, user_id = owner
    await identity_repo.set_rls_user_context(session, user_id)

    existing = await identity_repo.get_refresh_session_by_id(session, session_id)
    now = datetime.now(UTC)
    if existing is None or existing.revoked_at is not None or existing.expires_at <= now:
        raise expired

    user = await identity_repo.get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Unauthenticated",
            detail="User account is unavailable.",
            error_code="AUTH_UNAUTHENTICATED",
        )

    existing.revoked_at = now
    memberships = await identity_repo.list_user_memberships(session, user.id)
    member_tenants = {m.tenant_id for m in memberships}
    active_tenant_id = existing.active_tenant_id
    if active_tenant_id not in member_tenants:
        active_tenant_id = memberships[0].tenant_id if memberships else None

    previous_role = Role(existing.active_role) if existing.active_role else None
    active_role = resolve_active_role(roles_in_tenant(memberships, active_tenant_id), previous_role)

    issued = await _issue_tokens_for_user(
        session,
        settings=settings,
        user=user,
        memberships=memberships,
        active_tenant_id=active_tenant_id,
        active_role=active_role,
    )
    await session.commit()
    return issued


async def logout_session(session: AsyncSession, *, auth: AuthContext) -> None:
    """Revoke the active refresh session in the database."""
    record = await identity_repo.get_refresh_session_by_id(session, auth.session_id)
    if record is not None and record.revoked_at is None:
        record.revoked_at = datetime.now(UTC)
    # User-scoped event: the logout itself is not tenant-scoped.
    await record_event(
        session,
        event_type=AuditEvent.LOGOUT,
        tenant_id=None,
        actor_user_id=auth.user_id,
        entity_type="refresh_session",
        entity_id=auth.session_id,
    )
    await session.commit()


async def get_session_state(session: AsyncSession, *, auth: AuthContext) -> AuthSessionOut:
    """Current session view with tenant and role re-verified against the database."""
    user = await identity_repo.get_user_by_id(session, auth.user_id)
    if user is None:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Unauthenticated",
            detail="User account is unavailable.",
            error_code="AUTH_UNAUTHENTICATED",
        )
    memberships = await identity_repo.list_user_memberships(session, auth.user_id)
    active_tenant_id = auth.active_tenant_id
    if active_tenant_id not in {m.tenant_id for m in memberships}:
        active_tenant_id = None
    return build_session_out(
        user=user,
        memberships=memberships,
        active_tenant_id=active_tenant_id,
        active_role=auth.active_role,
    )


async def switch_active_context(
    session: AsyncSession,
    *,
    settings: Settings,
    auth: AuthContext,
    target_tenant_id: uuid.UUID,
    requested_role: Role | None,
) -> IssuedTokens:
    """Switch active tenant and/or role after verifying membership in the database."""
    target_memberships = [
        m
        for m in await identity_repo.list_tenant_memberships_for_user(
            session, tenant_id=target_tenant_id, user_id=auth.user_id
        )
        if m.status == "active" and m.tenant.status == "active"
    ]
    if not target_memberships:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Tenant Access Denied",
            detail="You do not have an active membership in this college.",
            error_code="AUTH_TENANT_FORBIDDEN",
        )

    available = sorted({Role(m.role) for m in target_memberships}, key=str)
    if requested_role is not None and requested_role not in available:
        raise AppError(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Role Not Available",
            detail="You do not hold the requested role in this college.",
            error_code="AUTH_ROLE_FORBIDDEN",
            extensions={"available_roles": [r.value for r in available]},
        )
    active_role = resolve_active_role(available, requested_role)

    user = await identity_repo.get_user_by_id(session, auth.user_id)
    if user is None or not user.is_active:
        raise AppError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Unauthenticated",
            detail="User account is unavailable.",
            error_code="AUTH_UNAUTHENTICATED",
        )

    old_session = await identity_repo.get_refresh_session_by_id(session, auth.session_id)
    if old_session is not None and old_session.revoked_at is None:
        old_session.revoked_at = datetime.now(UTC)

    await identity_repo.set_rls_tenant_context(session, target_tenant_id)
    memberships = await identity_repo.list_user_memberships(session, user.id)
    issued = await _issue_tokens_for_user(
        session,
        settings=settings,
        user=user,
        memberships=memberships,
        active_tenant_id=target_tenant_id,
        active_role=active_role,
    )
    await record_event(
        session,
        event_type=AuditEvent.CONTEXT_SWITCHED,
        tenant_id=target_tenant_id,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        metadata={
            "from_tenant_id": auth.active_tenant_id,
            "from_role": auth.active_role,
            "to_role": active_role,
            "role_selection_required": issued.session_out.role_selection_required,
        },
    )
    await session.commit()
    return issued
