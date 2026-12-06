"""Phase 01 (F): append-only audit log foundation."""

import json
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.main import create_app
from app.modules.audit.service import (
    MAX_STRING_LENGTH,
    AuditEvent,
    record_event,
    sanitize_metadata,
)
from app.modules.identity import repository as identity_repo
from app.modules.identity.dependencies import ACCESS_COOKIE_NAME, REFRESH_COOKIE_NAME
from tests.conftest import TEST_PASSWORD, World, csrf_headers, live_db, login


def test_sanitize_drops_sensitive_keys_and_nested_values() -> None:
    clean = sanitize_metadata(
        {
            "password": "x",
            "new_password": "x",
            "refresh_token": "x",
            "Authorization": "Bearer x",
            "jwt": "x",
            "password_hash": "x",
            "nested": {"a": 1},
            "items": [1, 2],
            "role": "tnp_admin",
            "count": 3,
            "ok": True,
            "id": uuid.UUID(int=1),
        }
    )
    assert clean == {
        "role": "tnp_admin",
        "count": 3,
        "ok": True,
        "id": str(uuid.UUID(int=1)),
    }


def test_sanitize_bounds_size() -> None:
    long = sanitize_metadata({"note": "x" * 10_000})
    assert len(long["note"]) == MAX_STRING_LENGTH
    many = sanitize_metadata({f"k{i}": "y" * 190 for i in range(40)})
    assert many == {"_truncated": True}


@live_db
async def test_login_event_attribution_and_no_secrets(
    world: World, test_settings: Settings, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    request_id = f"req-{world.suffix}"
    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client,
    ):
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": world.emails["tnp_a"], "password": TEST_PASSWORD},
            headers={"X-Request-ID": request_id},
        )
        assert res.status_code == 200
        secrets_seen = [
            client.cookies[ACCESS_COOKIE_NAME],
            client.cookies[REFRESH_COOKIE_NAME],
            TEST_PASSWORD,
        ]
        await client.post("/api/v1/auth/logout", headers=csrf_headers(client))

    async with owner_sessions() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT event_type, tenant_id, actor_user_id, request_id, metadata "
                    "FROM audit_logs WHERE actor_user_id = :u ORDER BY created_at"
                ),
                {"u": world.users["tnp_a"]},
            )
        ).all()
    by_type = {r.event_type: r for r in rows}
    login_row = by_type["auth.login.succeeded"]
    assert login_row.tenant_id == world.tenant_a
    assert login_row.request_id == request_id
    assert login_row.metadata["active_role"] == "tnp_admin"
    assert by_type["auth.logout"].tenant_id is None

    dumped = json.dumps([dict(r._mapping) for r in rows], default=str)
    for secret in secrets_seen:
        assert secret not in dumped


@live_db
async def test_failed_login_is_recorded_without_identity_or_password(
    world: World, test_settings: Settings, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    request_id = f"bad-{world.suffix}"
    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client,
    ):
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": world.emails["tnp_a"], "password": "Wrong-Pass-999"},
            headers={"X-Request-ID": request_id},
        )
    assert res.status_code == 401
    async with owner_sessions() as session:
        row = (
            await session.execute(
                text(
                    "SELECT actor_user_id, metadata FROM audit_logs "
                    "WHERE event_type = 'auth.login.failed' AND request_id = :r"
                ),
                {"r": request_id},
            )
        ).one()
    assert row.actor_user_id is None
    assert row.metadata == {"reason": "invalid_credentials"}


@live_db
async def test_tenant_switch_is_audited(
    world: World, test_settings: Settings, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client,
    ):
        await login(client, world.emails["cross"])
        res = await client.post(
            "/api/v1/auth/switch-tenant",
            json={"tenant_id": str(world.tenant_b)},
            headers=csrf_headers(client),
        )
        assert res.status_code == 200
    async with owner_sessions() as session:
        row = (
            await session.execute(
                text(
                    "SELECT tenant_id, metadata FROM audit_logs WHERE event_type = "
                    "'auth.context.switched' AND actor_user_id = :u"
                ),
                {"u": world.users["cross"]},
            )
        ).one()
    assert row.tenant_id == world.tenant_b
    assert row.metadata["from_tenant_id"] == str(world.tenant_a)
    assert row.metadata["to_role"] == "recruiter"


@live_db
async def test_runtime_role_can_only_insert_in_scope(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    actor = world.users["tnp_a"]
    async with app_sessions() as session:
        await identity_repo.set_rls_user_context(session, actor)
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        await record_event(
            session,
            event_type=AuditEvent.LOGIN_SUCCEEDED,
            tenant_id=world.tenant_a,
            actor_user_id=actor,
        )
        await session.commit()

    async def _expect_denied(fn, match: str) -> None:
        async with app_sessions() as session:
            await identity_repo.set_rls_user_context(session, actor)
            await identity_repo.set_rls_tenant_context(session, world.tenant_a)
            with pytest.raises(DBAPIError, match=match):
                await fn(session)

    # Another tenant's scope.
    await _expect_denied(
        lambda s: record_event(
            s, event_type=AuditEvent.LOGOUT, tenant_id=world.tenant_b, actor_user_id=actor
        ),
        "row-level security",
    )
    # Spoofed actor.
    await _expect_denied(
        lambda s: record_event(
            s,
            event_type=AuditEvent.LOGOUT,
            tenant_id=world.tenant_a,
            actor_user_id=world.users["tnp_b"],
        ),
        "row-level security",
    )
    for statement in (
        "SELECT count(*) FROM audit_logs",
        "UPDATE audit_logs SET event_type = 'x.y'",
        "DELETE FROM audit_logs",
    ):
        await _expect_denied(lambda s, q=statement: s.execute(text(q)), "permission denied")


@live_db
async def test_audit_rows_are_immutable_for_owner(
    world: World, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    """Owner (FORCE RLS, SELECT-only policy): UPDATE/DELETE match no rows; TRUNCATE is
    blocked by the statement trigger."""
    async with owner_sessions() as session:
        total = (await session.execute(text("SELECT count(*) FROM audit_logs"))).scalar_one()
        assert total > 0
        for statement in ("UPDATE audit_logs SET event_type = 'x.y'", "DELETE FROM audit_logs"):
            assert (await session.execute(text(statement))).rowcount == 0
        await session.rollback()
    async with owner_sessions() as session:
        with pytest.raises(DBAPIError, match="append-only"):
            await session.execute(text("TRUNCATE audit_logs"))


ADMIN_URL = os.getenv("TEST_ADMIN_DATABASE_URL")


@live_db
@pytest.mark.skipif(not ADMIN_URL, reason="TEST_ADMIN_DATABASE_URL not provided")
async def test_audit_trigger_blocks_rls_bypassing_superuser(world: World) -> None:
    """Superusers bypass RLS, so the row trigger is the last line of defence."""
    engine = create_async_engine(ADMIN_URL)
    try:
        for statement in (
            "UPDATE audit_logs SET event_type = 'x.y'",
            "DELETE FROM audit_logs",
        ):
            async with engine.connect() as conn:
                with pytest.raises(DBAPIError, match="append-only"):
                    await conn.execute(text(statement))
    finally:
        await engine.dispose()
