"""Phase 01 (B): PostgreSQL RLS enforced on the real runtime connection (placeme_app)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.database import build_async_engine, build_session_factory
from app.modules.identity import repository as identity_repo
from tests.conftest import World, live_db

pytestmark = live_db


async def _count(session: AsyncSession | AsyncConnection, sql: str, **params: object) -> int:
    return (await session.execute(text(sql), params)).scalar_one()


async def test_tenant_a_sees_only_its_own_profiles(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with app_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        tenants_visible = (
            (await session.execute(text("SELECT DISTINCT tenant_id FROM student_profiles")))
            .scalars()
            .all()
        )
        assert tenants_visible == [world.tenant_a]
        assert (
            await _count(
                session,
                "SELECT count(*) FROM student_profiles WHERE id = :id",
                id=world.profiles["student_b"],
            )
            == 0
        )
        assert (
            await _count(
                session,
                "SELECT count(*) FROM student_profiles WHERE id = :id",
                id=world.profiles["student_a"],
            )
            == 1
        )


async def test_missing_tenant_context_fails_closed(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with app_sessions() as session:
        for table in ("student_profiles", "tenant_memberships", "users", "refresh_sessions"):
            assert await _count(session, f"SELECT count(*) FROM {table}") == 0, table


async def test_cross_tenant_insert_is_rejected(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with app_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        with pytest.raises(DBAPIError, match="row-level security"):
            await session.execute(
                text(
                    "INSERT INTO student_profiles "
                    "(id, tenant_id, user_id, roll_number, department, graduation_year, "
                    "created_at, updated_at) VALUES "
                    "(gen_random_uuid(), :tb, :uid, 'X-1', 'CSE', 2027, now(), now())"
                ),
                {"tb": world.tenant_b, "uid": world.users["student_b"]},
            )


async def test_cross_tenant_update_matches_no_rows_under_policy(
    world: World, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    """The runtime role has no UPDATE on profiles; prove the policy itself as the
    (FORCE-RLS-bound) owner: tenant A context cannot touch tenant B rows."""
    async with owner_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        result = await session.execute(
            text("UPDATE student_profiles SET department = 'HACKED' WHERE id = :id"),
            {"id": world.profiles["student_b"]},
        )
        assert result.rowcount == 0
        await session.rollback()


async def test_runtime_role_cannot_update_profiles_at_all(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with app_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_b)
        with pytest.raises(DBAPIError, match="permission denied"):
            await session.execute(
                text("UPDATE student_profiles SET department = 'X' WHERE id = :id"),
                {"id": world.profiles["student_b"]},
            )


async def test_membership_writes_require_tenant_context(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    """A user context alone cannot create memberships (e.g. self-enrol in another college)."""
    async with app_sessions() as session:
        await identity_repo.set_rls_user_context(session, world.users["student_a"])
        with pytest.raises(DBAPIError, match="row-level security"):
            await session.execute(
                text(
                    "INSERT INTO tenant_memberships (id, tenant_id, user_id, role, status, "
                    "created_at, updated_at) VALUES (gen_random_uuid(), :tb, :uid, "
                    "'tnp_admin', 'active', now(), now())"
                ),
                {"tb": world.tenant_b, "uid": world.users["student_a"]},
            )


async def test_user_context_sees_only_own_identity_and_memberships(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with app_sessions() as session:
        await identity_repo.set_rls_user_context(session, world.users["cross"])
        users = (await session.execute(text("SELECT id FROM users"))).scalars().all()
        assert users == [world.users["cross"]]
        tenants = set(
            (await session.execute(text("SELECT tenant_id FROM tenant_memberships")))
            .scalars()
            .all()
        )
        assert tenants == {world.tenant_a, world.tenant_b}
        others = await _count(
            session,
            "SELECT count(*) FROM tenant_memberships WHERE user_id <> :uid",
            uid=world.users["cross"],
        )
        assert others == 0


async def test_refresh_sessions_are_user_scoped(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with app_sessions() as session:
        await identity_repo.set_rls_user_context(session, world.users["student_b"])
        await identity_repo.create_refresh_session(
            session,
            user_id=world.users["student_b"],
            active_tenant_id=world.tenant_b,
            active_role="student",
            token_hash=uuid.uuid4().hex,
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        await session.commit()

    async with app_sessions() as session:
        await identity_repo.set_rls_user_context(session, world.users["student_a"])
        assert await _count(session, "SELECT count(*) FROM refresh_sessions") == 0
        revoked = await session.execute(
            text("UPDATE refresh_sessions SET revoked_at = now() WHERE user_id = :uid"),
            {"uid": world.users["student_b"]},
        )
        assert revoked.rowcount == 0
        with pytest.raises(DBAPIError, match="row-level security"):
            await identity_repo.create_refresh_session(
                session,
                user_id=world.users["student_b"],
                active_tenant_id=None,
                active_role=None,
                token_hash=uuid.uuid4().hex,
                expires_at=datetime.now(UTC) + timedelta(days=1),
            )


async def test_rollback_clears_transaction_local_context(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with app_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        assert await _count(session, "SELECT count(*) FROM student_profiles") >= 1
        await session.rollback()
        value = (
            await session.execute(text("SELECT current_setting('app.current_tenant_id', true)"))
        ).scalar_one()
        assert value in (None, "")
        assert await _count(session, "SELECT count(*) FROM student_profiles") == 0


async def test_pooled_connection_reuse_does_not_leak_context(
    world: World, test_settings: Settings
) -> None:
    engine = build_async_engine(
        test_settings.model_copy(update={"db_pool_size": 1, "db_max_overflow": 0})
    )
    sessions = build_session_factory(engine)
    try:
        async with sessions() as session:
            await identity_repo.set_rls_tenant_context(session, world.tenant_a)
            await identity_repo.set_rls_user_context(session, world.users["tnp_a"])
            pid_first = (await session.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            await session.commit()
        async with sessions() as session:
            pid_second = (await session.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            row = (
                await session.execute(
                    text(
                        "SELECT current_setting('app.current_tenant_id', true) AS tenant_ctx, "
                        "current_setting('app.current_user_id', true) AS user_ctx"
                    )
                )
            ).one()
            profiles = await _count(session, "SELECT count(*) FROM student_profiles")
        assert pid_first == pid_second  # same physical connection was reused
        assert row.tenant_ctx in (None, "") and row.user_ctx in (None, "")
        assert profiles == 0
    finally:
        await engine.dispose()


async def test_security_definer_lookups_are_narrow(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with app_sessions() as session:
        creds = await identity_repo.lookup_login_credentials(
            session, world.emails["student_a"].upper()
        )
        assert creds is not None and creds.user_id == world.users["student_a"]
        assert await identity_repo.lookup_login_credentials(session, "nobody@x.demo") is None
        # Still no general access to users.
        assert await _count(session, "SELECT count(*) FROM users") == 0


async def test_migrator_cannot_execute_auth_lookups_directly(
    app_sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with app_sessions() as session:
        allowed = (
            await session.execute(
                text(
                    "SELECT has_function_privilege('placeme_migrator', "
                    "'auth_lookup_user_credentials(text)', 'EXECUTE')"
                )
            )
        ).scalar_one()
    assert allowed is False


# --- R-06: session-level context must not survive a pool check-in -------------------


async def _context(session: AsyncSession | AsyncConnection) -> tuple[str | None, str | None]:
    row = (
        await session.execute(
            text(
                "SELECT current_setting('app.current_tenant_id', true) AS tenant_ctx, "
                "current_setting('app.current_user_id', true) AS user_ctx"
            )
        )
    ).one()
    return row.tenant_ctx, row.user_ctx


async def test_session_level_context_is_cleared_on_pool_checkin(
    world: World, test_settings: Settings
) -> None:
    """A session-level (is_local=false) value — e.g. from a bug or injected SQL — must
    not reach the next checkout of the same pooled connection."""
    engine = build_async_engine(
        test_settings.model_copy(update={"db_pool_size": 1, "db_max_overflow": 0})
    )
    try:
        # One explicit checkout (an AsyncSession would release the connection on commit).
        async with engine.connect() as conn:
            await conn.execute(
                text("SELECT set_config('app.current_tenant_id', :t, false)"),
                {"t": str(world.tenant_a)},
            )
            await conn.execute(
                text("SELECT set_config('app.current_user_id', :u, false)"),
                {"u": str(world.users["tnp_a"])},
            )
            await conn.commit()
            # Session-level values persist past commit within the same checkout ...
            assert await _context(conn) == (str(world.tenant_a), str(world.users["tnp_a"]))
            assert await _count(conn, "SELECT count(*) FROM student_profiles") >= 1
            pid_first = (await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            await conn.commit()

        # ... but not into the next checkout of the same physical connection.
        async with engine.connect() as conn:
            pid_second = (await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            tenant_ctx, user_ctx = await _context(conn)
            profiles = await _count(conn, "SELECT count(*) FROM student_profiles")
            memberships = await _count(conn, "SELECT count(*) FROM tenant_memberships")
            users = await _count(conn, "SELECT count(*) FROM users")
        assert pid_first == pid_second  # same physical connection was reused
        assert tenant_ctx in (None, "") and user_ctx in (None, "")
        assert profiles == memberships == users == 0  # next transaction inherits nothing
    finally:
        await engine.dispose()


async def test_failed_context_reset_discards_the_connection(
    world: World, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the RESET fails the connection is invalidated, never returned for reuse."""
    from app.core import database

    engine = build_async_engine(
        test_settings.model_copy(update={"db_pool_size": 1, "db_max_overflow": 0})
    )
    try:
        async with engine.connect() as conn:
            await conn.execute(
                text("SELECT set_config('app.current_tenant_id', :t, false)"),
                {"t": str(world.tenant_a)},
            )
            await conn.commit()
            pid_first = (await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            await conn.commit()
            # Make the check-in cleanup fail for this connection only.
            monkeypatch.setattr(database, "RLS_CONTEXT_SETTINGS", ("not a valid setting!",))
        monkeypatch.undo()

        async with engine.connect() as conn:
            pid_second = (await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            tenant_ctx, _ = await _context(conn)
        assert pid_second != pid_first  # contaminated connection was discarded
        assert tenant_ctx in (None, "")
    finally:
        await engine.dispose()


# --- R-09A: runtime role may only create student memberships ------------------------

_INSERT_MEMBERSHIP = (
    "INSERT INTO tenant_memberships (id, tenant_id, user_id, role, status, created_at, "
    "updated_at) VALUES (gen_random_uuid(), :t, :u, :role, 'active', now(), now())"
)


@pytest.mark.parametrize("role", ["tnp_admin", "assessor", "recruiter", "university_admin"])
async def test_runtime_cannot_insert_privileged_membership_even_with_forged_context(
    world: World, app_sessions: async_sessionmaker[AsyncSession], role: str
) -> None:
    target = world.users["no_membership"]
    async with app_sessions() as session:
        # Forged but fully matching context: tenant A and the target user.
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        await identity_repo.set_rls_user_context(session, target)
        with pytest.raises(DBAPIError, match="row-level security") as caught:
            await session.execute(
                text(_INSERT_MEMBERSHIP), {"t": world.tenant_a, "u": target, "role": role}
            )
        assert getattr(caught.value.orig, "sqlstate", None) == "42501"


async def test_runtime_student_membership_requires_matching_user_context(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    target = world.users["no_membership"]
    async with app_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        await identity_repo.set_rls_user_context(session, world.users["student_a"])
        with pytest.raises(DBAPIError, match="row-level security"):
            await session.execute(
                text(_INSERT_MEMBERSHIP), {"t": world.tenant_a, "u": target, "role": "student"}
            )

    # The self-registration shape (student, own user, own tenant) is accepted.
    async with app_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_a)
        await identity_repo.set_rls_user_context(session, target)
        result = await session.execute(
            text(_INSERT_MEMBERSHIP), {"t": world.tenant_a, "u": target, "role": "student"}
        )
        assert result.rowcount == 1
        await session.rollback()


async def test_trusted_provisioning_can_still_create_privileged_membership(
    world: World, owner_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with owner_sessions() as session:
        await identity_repo.set_rls_tenant_context(session, world.tenant_b)
        result = await session.execute(
            text(_INSERT_MEMBERSHIP),
            {"t": world.tenant_b, "u": world.users["no_membership"], "role": "tnp_admin"},
        )
        assert result.rowcount == 1
        await session.rollback()


# --- T9: credential lookup is exact-match and narrowly granted ----------------------


async def test_credential_lookup_is_exact_match_only(
    world: World, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with app_sessions() as session:
        for probe in ("%", "%@test.demo", f"%{world.suffix}%", "_%", "", " ", "*"):
            rows = (
                await session.execute(
                    text("SELECT count(*) FROM auth_lookup_user_credentials(:e)"), {"e": probe}
                )
            ).scalar_one()
            assert rows == 0, probe
        exact = (
            await session.execute(
                text("SELECT count(*) FROM auth_lookup_user_credentials(:e)"),
                {"e": world.emails["tnp_a"]},
            )
        ).scalar_one()
        assert exact == 1


async def test_credential_lookup_function_definition_is_locked_down(
    app_sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with app_sessions() as session:
        row = (
            await session.execute(
                text(
                    "SELECT p.prosecdef, pg_get_userbyid(p.proowner) AS owner, "
                    "p.proconfig::text AS config, p.proacl::text AS acl "
                    "FROM pg_proc p WHERE p.oid = 'auth_lookup_user_credentials(text)'"
                    "::regprocedure"
                )
            )
        ).one()
    assert row.prosecdef is True and row.owner == "placeme_owner"
    assert row.config == '{"search_path=pg_catalog, pg_temp"}'
    # Only the owner and the runtime role; not PUBLIC, not the migrator.
    assert row.acl == "{placeme_owner=X/placeme_owner,placeme_app=X/placeme_owner}"
