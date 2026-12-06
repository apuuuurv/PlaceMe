"""Alembic async migration environment.

Migrations connect with MIGRATION_DATABASE_URL (placeme_migrator) and then
SET ROLE to MIGRATION_DB_ROLE (placeme_owner) so every object they create is owned
by the schema-owner role, never by the runtime role or the database superuser.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import get_settings
from app.core.database import Base
from app.modules.audit import models as _audit_models  # noqa: F401
from app.modules.identity import models as _identity_models  # noqa: F401
from app.modules.students import models as _students_models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_database_url() -> str:
    """Resolve the migration database URL; never falls back to the runtime URL."""
    settings = get_settings()
    if not settings.migration_database_url:
        raise RuntimeError(
            "MIGRATION_DATABASE_URL must be configured before running Alembic "
            "(see docs/DEVELOPMENT_GUIDE.md §0)."
        )
    return settings.migration_database_url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Assume the schema-owner role, then run migrations in one transaction."""
    owner_role = get_settings().migration_db_role
    if owner_role:
        # Validated against a strict pattern in Settings; session-level so it
        # survives the commit below and applies to the migration transaction.
        connection.execute(text(f'SET ROLE "{owner_role}"'))
        connection.commit()

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations using an async SQLAlchemy engine."""
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = get_database_url()

    connectable = async_engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args={"server_settings": {"application_name": "placeme-migrator"}},
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
