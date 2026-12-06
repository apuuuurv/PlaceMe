"""Audit event writer with metadata sanitisation."""

import json
import re
import uuid
from enum import StrEnum

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import request_id_ctx
from app.modules.audit.models import AuditLog


class AuditEvent(StrEnum):
    """Catalogue of audit event types (documented in docs/DATABASE_SCHEMA.md)."""

    LOGIN_SUCCEEDED = "auth.login.succeeded"
    LOGIN_FAILED = "auth.login.failed"
    LOGOUT = "auth.logout"
    CONTEXT_SWITCHED = "auth.context.switched"
    REGISTRATION_SUCCEEDED = "auth.registration.succeeded"
    MEMBERSHIP_CREATED = "membership.created"
    STUDENT_PROFILE_CREATED = "student_profile.created"


MAX_METADATA_KEYS = 20
MAX_KEY_LENGTH = 64
MAX_STRING_LENGTH = 200
MAX_METADATA_BYTES = 2048

_SENSITIVE_KEY_RE = re.compile(
    r"pass|secret|token|jwt|cookie|authori[sz]|credential|hash|otp|session_key|api_key",
    re.IGNORECASE,
)

_Scalar = str | int | float | bool | None


def sanitize_metadata(metadata: dict[str, object] | None) -> dict[str, _Scalar]:
    """Return a flat, bounded, secret-free copy of event metadata.

    Keys that look sensitive are dropped, nested structures are rejected, strings are
    truncated, and oversize payloads are replaced with a marker. Callers should still
    pass only the fields an auditor needs.
    """
    if not metadata:
        return {}

    clean: dict[str, _Scalar] = {}
    for raw_key, value in list(metadata.items())[:MAX_METADATA_KEYS]:
        key = str(raw_key)[:MAX_KEY_LENGTH]
        if _SENSITIVE_KEY_RE.search(key):
            continue
        if isinstance(value, uuid.UUID):
            value = str(value)
        if isinstance(value, StrEnum):
            value = value.value
        if isinstance(value, str):
            clean[key] = value[:MAX_STRING_LENGTH]
        elif value is None or isinstance(value, bool | int | float):
            clean[key] = value
        # Lists, dicts and arbitrary objects are dropped deliberately.

    if len(json.dumps(clean, default=str).encode("utf-8")) > MAX_METADATA_BYTES:
        return {"_truncated": True}
    return clean


async def record_event(
    session: AsyncSession,
    *,
    event_type: AuditEvent,
    tenant_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    """Insert one audit row in the caller's transaction.

    RLS only accepts the row when ``tenant_id`` matches the transaction's tenant
    context (or is NULL) and ``actor_user_id`` matches the user context (or is NULL),
    so callers must write events before committing.
    """
    # Already validated by the request middleware (^[A-Za-z0-9._-]{1,64}$ or a UUID).
    request_id = request_id_ctx.get()
    await session.execute(
        insert(AuditLog.__table__).values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            event_type=event_type.value,
            entity_type=entity_type,
            entity_id=entity_id,
            request_id=request_id[:64] if request_id else None,
            metadata=sanitize_metadata(metadata),
        )
    )
