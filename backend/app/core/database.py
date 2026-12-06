"""Asynchronous SQLAlchemy 2.x database engine, metadata, and health checks."""

import asyncio
import logging
from collections.abc import AsyncGenerator

from fastapi import Request
from sqlalchemy import MetaData, event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import Settings

logger = logging.getLogger(__name__)

NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# True when the login role is, or may SET ROLE to, a superuser or BYPASSRLS role.
_PRIVILEGED_ROLE_QUERY = (
    "SELECT EXISTS ("
    " SELECT 1 FROM pg_catalog.pg_roles r"
    " WHERE (r.rolsuper OR r.rolbypassrls)"
    " AND pg_catalog.pg_has_role(current_user, r.oid, 'MEMBER'))"
)


class Base(DeclarativeBase):
    """Shared declarative base for Alembic metadata discovery."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class PrivilegedDatabaseRoleError(RuntimeError):
    """Raised when a connection's login role could bypass row-level security."""


def _install_unprivileged_role_guard(engine: AsyncEngine) -> None:
    @event.listens_for(engine.sync_engine, "connect")
    def _refuse_privileged_role(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(_PRIVILEGED_ROLE_QUERY)
            row = cursor.fetchone()
        finally:
            cursor.close()
        if row is None or row[0]:
            logger.error("Refusing database connection: login role can bypass RLS")
            raise PrivilegedDatabaseRoleError(
                "The configured database role is a superuser or BYPASSRLS role "
                "(or can assume one). Configure DATABASE_URL with the restricted "
                "runtime role placeme_app."
            )


def _install_set_role(engine: AsyncEngine, role: str) -> None:
    @event.listens_for(engine.sync_engine, "connect")
    def _set_role(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            # role is validated against a strict pattern in Settings.
            cursor.execute(f'SET ROLE "{role}"')
        finally:
            cursor.close()
        # The asyncpg adapter opens a transaction implicitly; commit it so the
        # session-level SET ROLE survives later rollbacks and pool checkouts.
        dbapi_connection.commit()


# Custom settings that carry RLS context. Requests set them transaction-locally
# (set_config(..., true)); the pool reset below also clears any session-level value.
RLS_CONTEXT_SETTINGS = ("app.current_tenant_id", "app.current_user_id")


def _install_context_reset(engine: AsyncEngine) -> None:
    """Clear RLS context whenever a connection is returned to the pool.

    Runs on every check-in (PoolEvents.reset): roll back, RESET the context
    settings, and commit the RESET so the pool's own rollback cannot undo it. If any
    step fails the exception propagates and SQLAlchemy invalidates (discards) the
    connection instead of returning a possibly contaminated one to the pool.
    """

    @event.listens_for(engine.sync_engine, "reset")
    def _reset_rls_context(dbapi_connection, _connection_record, reset_state) -> None:
        if reset_state.terminate_only or not reset_state.asyncio_safe:
            return  # the connection is being closed/discarded, not reused
        try:
            dbapi_connection.rollback()
            cursor = dbapi_connection.cursor()
            try:
                for name in RLS_CONTEXT_SETTINGS:
                    cursor.execute(f"RESET {name}")
            finally:
                cursor.close()
            dbapi_connection.commit()
        except Exception:
            logger.warning("Discarding pooled connection: RLS context reset failed")
            raise


def build_async_engine(
    settings: Settings,
    *,
    database_url: str | None = None,
    application_name: str | None = None,
    set_role: str | None = None,
) -> AsyncEngine:
    """Create an async engine; defaults to the runtime DATABASE_URL."""
    url = database_url or settings.database_url
    if not url:
        raise ValueError("DATABASE_URL is not configured.")

    engine = create_async_engine(
        url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        # Never echo bound parameters (e.g. password hashes) into logs or error text.
        hide_parameters=True,
        connect_args={
            "server_settings": {
                "application_name": application_name or settings.db_application_name
            }
        },
    )
    if settings.db_enforce_unprivileged_role:
        _install_unprivileged_role_guard(engine)
    if set_role:
        _install_set_role(engine, set_role)
    _install_context_reset(engine)
    return engine


def build_owner_engine(settings: Settings) -> AsyncEngine:
    """Engine for provisioning tooling (seed, tests): migrator login acting as schema owner.

    Never used by the API: the API container does not receive MIGRATION_DATABASE_URL.
    """
    if not settings.migration_database_url:
        raise ValueError("MIGRATION_DATABASE_URL is not configured.")
    return build_async_engine(
        settings,
        database_url=settings.migration_database_url,
        application_name="placeme-migrator",
        set_role=settings.migration_db_role,
    )


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create an async session factory bound to an engine."""
    return async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


async def check_database_health(
    engine: AsyncEngine, *, timeout_seconds: float = 3.0
) -> tuple[bool, str | None]:
    """Verify live PostgreSQL connectivity via a lightweight SELECT 1 query."""

    async def _ping() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    try:
        await asyncio.wait_for(_ping(), timeout=timeout_seconds)
        return True, None
    except PrivilegedDatabaseRoleError:
        return False, "Database role refused"
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.warning("Database readiness check failed: %s", exc.__class__.__name__)
        return False, "Database connection failed"


async def get_db_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a request-scoped AsyncSession.

    Services own the unit of work and commit explicitly; anything left uncommitted
    (including transaction-local RLS context) is rolled back when the session closes.
    """
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with session_factory() as session:
        yield session
