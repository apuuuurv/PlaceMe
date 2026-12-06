"""Shared pytest fixtures for backend tests.

Live-database tests (``RUN_LIVE_DB_TESTS=1``) need:

* ``DATABASE_URL``            runtime role ``placeme_app`` (what the API uses)
* ``MIGRATION_DATABASE_URL``  ``placeme_migrator`` (fixtures act as ``placeme_owner``)
* ``TEST_ADMIN_DATABASE_URL``  a superuser URL of the *disposable* server, only to prove
  the API refuses it (required: a live run fails if any test is skipped)

They must run against a disposable database (docs/TESTING_STRATEGY.md §4). As a guard,
the session aborts if a live run targets a protected database name (default ``placeme``,
the local dev/demo database; override with ``PLACEME_PROTECTED_DATABASES``).

With ``RUN_LIVE_DB_TESTS=1`` a skipped test is a failure (exit status 1), so CI cannot
go green while silently skipping the database suite.
"""

import os

# Ensure Settings can initialize during test collection even outside Docker.
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://placeme:test_only_placeholder@localhost:5432/placeme_test",
)
os.environ.setdefault("JWT_SECRET", "test_only_jwt_secret_minimum_32_characters_long")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("LOG_LEVEL", "WARNING")

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.database import build_async_engine, build_owner_engine, build_session_factory
from app.core.security import hash_password
from app.main import create_app
from app.modules.identity.dependencies import CSRF_COOKIE_NAME, CSRF_HEADER_NAME
from app.modules.identity.models import Role, Tenant, TenantMembership, User
from app.modules.identity.repository import set_rls_tenant_context, set_rls_user_context
from app.modules.students.models import StudentProfile

LIVE_DB = os.getenv("RUN_LIVE_DB_TESTS") == "1"
live_db = pytest.mark.skipif(
    not LIVE_DB, reason="Set RUN_LIVE_DB_TESTS=1 to run PostgreSQL + RLS integration tests"
)
TEST_PASSWORD = "ValidPass123!"


def pytest_sessionstart(session: pytest.Session) -> None:
    if not LIVE_DB:
        return
    protected = {
        name.strip()
        for name in os.getenv("PLACEME_PROTECTED_DATABASES", "placeme").split(",")
        if name.strip()
    }
    for var in ("DATABASE_URL", "MIGRATION_DATABASE_URL"):
        raw = os.getenv(var)
        if raw and make_url(raw).database in protected:
            pytest.exit(
                f"Refusing to run live-DB tests: {var} targets protected database "
                f"'{make_url(raw).database}'. Use a disposable database "
                "(docs/TESTING_STRATEGY.md §4).",
                returncode=2,
            )


_live_skips: list[str] = []


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if LIVE_DB and report.skipped:
        _live_skips.append(report.nodeid)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if LIVE_DB and _live_skips and exitstatus == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, exitstatus: int, config: pytest.Config) -> None:
    if LIVE_DB and _live_skips:
        terminalreporter.section("live-DB run must not skip tests", red=True)
        for nodeid in _live_skips:
            terminalreporter.line(f"SKIPPED (treated as failure): {nodeid}")


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_name": "PlaceME-Test",
        "app_env": "test",
        "log_level": "WARNING",
        "database_url": os.environ["DATABASE_URL"],
        "migration_database_url": os.getenv("MIGRATION_DATABASE_URL"),
        "jwt_secret": os.environ["JWT_SECRET"],
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test Settings (registration disabled, the production default)."""
    return make_settings()


@pytest.fixture
async def async_client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """Provide an AsyncClient wired to a fresh FastAPI app with lifespan."""
    app = create_app(test_settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client


@pytest.fixture
async def app_engine(test_settings: Settings) -> AsyncIterator[AsyncEngine]:
    """Engine using the real runtime credentials (placeme_app)."""
    engine = build_async_engine(test_settings)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def owner_engine(test_settings: Settings) -> AsyncIterator[AsyncEngine]:
    """Engine for fixtures: placeme_migrator acting as placeme_owner."""
    engine = build_owner_engine(test_settings)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def owner_sessions(owner_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return build_session_factory(owner_engine)


@pytest.fixture
def app_sessions(app_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return build_session_factory(app_engine)


@dataclass
class World:
    """Two isolated colleges and users created for a single test."""

    suffix: str
    tenant_a: uuid.UUID
    tenant_b: uuid.UUID
    slug_a: str
    slug_b: str
    users: dict[str, uuid.UUID] = field(default_factory=dict)
    emails: dict[str, str] = field(default_factory=dict)
    profiles: dict[str, uuid.UUID] = field(default_factory=dict)


# name -> list of (tenant key, role, roll_number or None for no profile)
_WORLD_USERS: dict[str, list[tuple[str, Role, str | None]]] = {
    "tnp_a": [("a", Role.TNP_ADMIN, None)],
    "recruiter_a": [("a", Role.RECRUITER, None)],
    "student_a": [("a", Role.STUDENT, "A-001")],
    "student_a2": [("a", Role.STUDENT, None)],  # student membership, no profile yet
    "student_a3": [("a", Role.STUDENT, None)],
    "multi_a": [("a", Role.TNP_ADMIN, None), ("a", Role.ASSESSOR, None)],
    "cross": [("a", Role.STUDENT, None), ("b", Role.RECRUITER, None)],
    "student_b": [("b", Role.STUDENT, "B-001")],
    "tnp_b": [("b", Role.TNP_ADMIN, None)],
    "no_membership": [],
}


@pytest.fixture
async def world(owner_sessions: async_sessionmaker[AsyncSession]) -> World:
    """Create two tenants and role users via the owner role (forced RLS still applies)."""
    suffix = uuid.uuid4().hex[:8]
    password_hash = hash_password(TEST_PASSWORD)
    async with owner_sessions() as session:
        tenant_a = Tenant(slug=f"col-a-{suffix}", name=f"College A {suffix}", status="active")
        tenant_b = Tenant(slug=f"col-b-{suffix}", name=f"College B {suffix}", status="active")
        session.add_all([tenant_a, tenant_b])
        await session.flush()
        tenants = {"a": tenant_a, "b": tenant_b}
        w = World(
            suffix=suffix,
            tenant_a=tenant_a.id,
            tenant_b=tenant_b.id,
            slug_a=tenant_a.slug,
            slug_b=tenant_b.slug,
        )

        for name, grants in _WORLD_USERS.items():
            email = f"{name.replace('_', '-')}-{suffix}@test.demo"
            user = User(email=email, password_hash=password_hash, full_name=name, is_active=True)
            session.add(user)
            await session.flush()
            w.users[name] = user.id
            w.emails[name] = email
            for tenant_key, role, roll in grants:
                tenant = tenants[tenant_key]
                await set_rls_user_context(session, user.id)
                await set_rls_tenant_context(session, tenant.id)
                session.add(
                    TenantMembership(
                        tenant_id=tenant.id, user_id=user.id, role=role.value, status="active"
                    )
                )
                if roll is not None:
                    profile = StudentProfile(
                        tenant_id=tenant.id,
                        user_id=user.id,
                        roll_number=f"{roll}-{suffix}",
                        department="CSE",
                        graduation_year=2027,
                    )
                    session.add(profile)
                    await session.flush()
                    w.profiles[name] = profile.id
                await session.flush()
        await session.commit()
    return w


async def login(client: AsyncClient, email: str, password: str = TEST_PASSWORD, **extra: object):
    return await client.post(
        "/api/v1/auth/login", json={"email": email, "password": password, **extra}
    )


def csrf_headers(client: AsyncClient) -> dict[str, str]:
    return {CSRF_HEADER_NAME: client.cookies[CSRF_COOKIE_NAME]}
