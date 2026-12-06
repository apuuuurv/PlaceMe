"""Phase 01 (A): database role separation, ownership and least-privilege grants."""

import os
import subprocess
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.core.database import (
    PrivilegedDatabaseRoleError,
    build_async_engine,
    build_owner_engine,
)
from app.main import create_app
from tests.conftest import live_db, make_settings

pytestmark = live_db

BACKEND_DIR = Path(__file__).resolve().parents[1]

# Exact runtime privilege matrix (EC-TEN-8). A new table must be added here deliberately.
EXPECTED_APP_PRIVILEGES: dict[str, set[str]] = {
    "alembic_version": set(),
    "audit_logs": {"INSERT"},
    "refresh_sessions": {"SELECT", "INSERT", "UPDATE"},
    "student_profiles": {"SELECT", "INSERT"},
    "tenant_memberships": {"SELECT", "INSERT"},
    "tenants": {"SELECT"},
    "users": {"SELECT", "INSERT"},
}
_ALL_PRIVS = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


async def _scalar(engine: AsyncEngine, sql: str, **params: object):
    async with engine.connect() as conn:
        return (await conn.execute(text(sql), params)).scalar_one()


async def test_role_attributes(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT rolname, rolcanlogin, rolsuper, rolbypassrls, rolinherit, "
                    "rolcreaterole, rolcreatedb FROM pg_roles "
                    "WHERE rolname IN ('placeme_app', 'placeme_migrator', 'placeme_owner')"
                )
            )
        ).all()
    roles = {r.rolname: r for r in rows}
    assert set(roles) == {"placeme_app", "placeme_migrator", "placeme_owner"}

    app = roles["placeme_app"]
    assert app.rolcanlogin and not app.rolsuper and not app.rolbypassrls
    assert not app.rolcreaterole and not app.rolcreatedb and not app.rolinherit

    migrator = roles["placeme_migrator"]
    assert migrator.rolcanlogin and not migrator.rolsuper and not migrator.rolbypassrls
    assert not migrator.rolcreaterole and not migrator.rolcreatedb

    owner = roles["placeme_owner"]
    assert not owner.rolcanlogin and not owner.rolsuper and not owner.rolbypassrls


async def test_runtime_connection_identity(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT current_user, session_user, "
                    "current_setting('application_name') AS app_name"
                )
            )
        ).one()
    assert row.current_user == "placeme_app"
    assert row.session_user == "placeme_app"
    assert row.app_name == "placeme-api"


async def test_fastapi_app_connects_as_runtime_role(test_settings: Settings) -> None:
    app = create_app(test_settings)
    async with app.router.lifespan_context(app):
        engine: AsyncEngine = app.state.db_engine
        assert await _scalar(engine, "SELECT current_user") == "placeme_app"


async def test_runtime_role_memberships_and_ownership(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        member_of = (
            (
                await conn.execute(
                    text(
                        "SELECT r.rolname FROM pg_roles r "
                        "WHERE pg_has_role('placeme_app', r.oid, 'MEMBER') "
                        "AND r.rolname <> 'placeme_app'"
                    )
                )
            )
            .scalars()
            .all()
        )
        owners = dict(
            (
                await conn.execute(
                    text(
                        "SELECT c.relname, pg_get_userbyid(c.relowner) FROM pg_class c "
                        "WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'"
                    )
                )
            ).all()
        )
    assert member_of == []
    assert owners and set(owners.values()) == {"placeme_owner"}


async def test_migrator_can_assume_owner_but_does_not_inherit(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT m.inherit_option, m.set_option FROM pg_auth_members m "
                    "JOIN pg_roles g ON g.oid = m.roleid JOIN pg_roles u ON u.oid = m.member "
                    "WHERE g.rolname = 'placeme_owner' AND u.rolname = 'placeme_migrator'"
                )
            )
        ).one()
    assert row.inherit_option is False
    assert row.set_option is True


async def test_runtime_privilege_matrix(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        tables = (
            (
                await conn.execute(
                    text(
                        "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace "
                        "AND relkind = 'r' ORDER BY relname"
                    )
                )
            )
            .scalars()
            .all()
        )
        actual: dict[str, set[str]] = {}
        for table in tables:
            actual[table] = set()
            for priv in _ALL_PRIVS:
                granted = (
                    await conn.execute(
                        text("SELECT has_table_privilege('placeme_app', :t, :p)"),
                        {"t": f"public.{table}", "p": priv},
                    )
                ).scalar_one()
                if granted:
                    actual[table].add(priv)
        schema_create = (
            await conn.execute(
                text("SELECT has_schema_privilege('placeme_app', 'public', 'CREATE')")
            )
        ).scalar_one()
    assert actual == EXPECTED_APP_PRIVILEGES
    assert schema_create is False


INSUFFICIENT_PRIVILEGE = "42501"


def sqlstate(exc: DBAPIError) -> str | None:
    """SQLSTATE of the underlying asyncpg error."""
    orig = exc.orig
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


@pytest.mark.parametrize(
    ("statement", "message"),
    [
        ("CREATE TABLE public.should_not_exist (id int)", "permission denied for schema public"),
        ("ALTER TABLE student_profiles DISABLE ROW LEVEL SECURITY", "must be owner of table"),
        (
            "DROP POLICY student_profiles_tenant_isolation ON student_profiles",
            "must be owner of",
        ),
        ("SET ROLE placeme_owner", "permission denied to set role"),
        ("CREATE ROLE intruder", "permission denied to create role"),
        ("TRUNCATE audit_logs", "permission denied for table audit_logs"),
        ("DELETE FROM alembic_version", "permission denied for table alembic_version"),
    ],
)
async def test_runtime_role_cannot_perform_admin_operations(
    app_engine: AsyncEngine, statement: str, message: str
) -> None:
    """Each statement must fail with insufficient_privilege, not any arbitrary error."""
    async with app_engine.connect() as conn:
        with pytest.raises(DBAPIError) as caught:
            await conn.execute(text(statement))
    assert sqlstate(caught.value) == INSUFFICIENT_PRIVILEGE, caught.value
    assert message in str(caught.value.orig)


def test_migrator_runs_alembic_as_owner() -> None:
    env = {**os.environ}
    result = subprocess.run(
        ["alembic", "upgrade", "head"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr[-2000:]
    current = subprocess.run(
        ["alembic", "current"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )
    assert "0005_default_acl_member_insert (head)" in current.stdout
    heads = subprocess.run(
        ["alembic", "heads"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )
    assert heads.stdout.strip().splitlines() == ["0005_default_acl_member_insert (head)"]


def test_alembic_refuses_without_migration_url() -> None:
    env = {k: v for k, v in os.environ.items() if k != "MIGRATION_DATABASE_URL"}
    result = subprocess.run(
        ["alembic", "current"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )
    assert result.returncode != 0
    assert "MIGRATION_DATABASE_URL must be configured" in result.stderr


ADMIN_URL = os.getenv("TEST_ADMIN_DATABASE_URL")


@pytest.mark.skipif(not ADMIN_URL, reason="TEST_ADMIN_DATABASE_URL not provided")
async def test_privileged_role_is_refused_by_engine_guard() -> None:
    settings = make_settings(database_url=ADMIN_URL)
    engine = build_async_engine(settings)
    try:
        with pytest.raises(PrivilegedDatabaseRoleError):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
    finally:
        await engine.dispose()


@pytest.mark.skipif(not ADMIN_URL, reason="TEST_ADMIN_DATABASE_URL not provided")
async def test_app_configured_with_superuser_does_not_serve_data() -> None:
    app = create_app(make_settings(database_url=ADMIN_URL))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
        ) as client,
    ):
        ready = await client.get("/health/ready")
        assert ready.status_code == 503
        # Any DB-backed endpoint fails closed instead of running as the superuser.
        tenants = await client.get("/api/v1/tenants")
        assert tenants.status_code == 500


# --- R-05: default function ACL (migration 0005) -------------------------------------


async def test_global_default_acl_revokes_public_execute_for_owner_functions(
    app_engine: AsyncEngine,
) -> None:
    async with app_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT defaclnamespace, defaclacl::text AS acl FROM pg_default_acl "
                    "WHERE defaclrole = 'placeme_owner'::regrole AND defaclobjtype = 'f'"
                )
            )
        ).all()
    # Exactly one *global* (namespace 0) entry, granting EXECUTE only to the owner.
    assert [(r.defaclnamespace, r.acl) for r in rows] == [(0, "{placeme_owner=X/placeme_owner}")]


async def test_new_owner_function_is_not_executable_by_runtime_role(
    owner_engine: AsyncEngine, app_engine: AsyncEngine
) -> None:
    fn = f"zz_acl_probe_{uuid.uuid4().hex[:8]}"
    async with owner_engine.connect() as conn:
        await conn.execute(
            text(f"CREATE FUNCTION public.{fn}() RETURNS int LANGUAGE sql AS 'SELECT 1'")
        )
        await conn.commit()
    try:
        async with app_engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT p.proacl::text AS acl, pg_get_userbyid(p.proowner) AS owner, "
                        "has_function_privilege('placeme_app', p.oid, 'EXECUTE') AS app_exec, "
                        "has_function_privilege('public', p.oid, 'EXECUTE') AS public_exec "
                        "FROM pg_proc p WHERE p.proname = :fn"
                    ),
                    {"fn": fn},
                )
            ).one()
            assert row.owner == "placeme_owner"
            # NULL proacl would mean the built-in default (EXECUTE for PUBLIC).
            assert row.acl == "{placeme_owner=X/placeme_owner}"
            assert row.app_exec is False and row.public_exec is False
            with pytest.raises(DBAPIError) as caught:
                await conn.execute(text(f"SELECT public.{fn}()"))
            assert sqlstate(caught.value) == INSUFFICIENT_PRIVILEGE
    finally:
        async with owner_engine.connect() as conn:
            await conn.execute(text(f"DROP FUNCTION IF EXISTS public.{fn}()"))
            await conn.commit()


async def test_required_functions_keep_their_explicit_grants(app_engine: AsyncEngine) -> None:
    expected = {
        "auth_lookup_user_credentials(text)": True,
        "auth_lookup_refresh_session(text)": True,
        "audit_logs_block_mutation()": False,  # trigger function; never called directly
    }
    async with app_engine.connect() as conn:
        for signature, allowed in expected.items():
            granted = (
                await conn.execute(
                    text("SELECT has_function_privilege('placeme_app', :f, 'EXECUTE')"),
                    {"f": signature},
                )
            ).scalar_one()
            public = (
                await conn.execute(
                    text("SELECT has_function_privilege('public', :f, 'EXECUTE')"),
                    {"f": signature},
                )
            ).scalar_one()
            assert granted is allowed, signature
            assert public is False, signature
        # The granted lookup still works for the runtime role.
        assert (
            await conn.execute(
                text("SELECT count(*) FROM auth_lookup_refresh_session('no-such-hash')")
            )
        ).scalar_one() == 0


# --- R-07: owner engine keeps placeme_owner across rollback and pool reuse ----------


async def test_owner_engine_role_survives_rollback_and_reuse(test_settings: Settings) -> None:
    engine = build_owner_engine(
        test_settings.model_copy(update={"db_pool_size": 1, "db_max_overflow": 0})
    )
    try:
        async with engine.connect() as conn:
            first = (
                await conn.execute(text("SELECT current_user, session_user, pg_backend_pid()"))
            ).one()
            await conn.rollback()
            after_rollback = (await conn.execute(text("SELECT current_user"))).scalar_one()
        async with engine.connect() as conn:
            second = (
                await conn.execute(text("SELECT current_user, session_user, pg_backend_pid()"))
            ).one()
            # Owner privileges actually work on the reused connection.
            await conn.execute(text("SELECT count(*) FROM audit_logs"))
        assert first[0] == after_rollback == second[0] == "placeme_owner"
        assert first[1] == second[1] == "placeme_migrator"
        assert first[2] == second[2]  # same physical connection
    finally:
        await engine.dispose()


async def test_runtime_engine_never_assumes_owner_role(app_engine: AsyncEngine) -> None:
    for _ in range(2):
        async with app_engine.connect() as conn:
            assert (await conn.execute(text("SELECT current_user"))).scalar_one() == "placeme_app"
            await conn.rollback()


def test_engines_hide_bound_parameters(test_settings: Settings) -> None:
    engine = build_async_engine(test_settings)
    try:
        assert engine.sync_engine.hide_parameters is True
    finally:
        engine.sync_engine.dispose()
