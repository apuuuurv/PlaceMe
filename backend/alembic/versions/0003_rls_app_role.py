"""Create non-superuser application role for PostgreSQL RLS enforcement

Revision ID: 0003_rls_app_role
Revises: 0002_identity_and_tenant_rls
Create Date: 2026-12-05 19:22:00

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_rls_app_role"
down_revision: str | Sequence[str] | None = "0002_identity_and_tenant_rls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'placeme_app') THEN
                CREATE ROLE placeme_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
            END IF;
        END
        $$;
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO placeme_app;")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO placeme_app;"
    )


def downgrade() -> None:
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public FROM placeme_app;"
    )
    op.execute("REVOKE USAGE ON SCHEMA public FROM placeme_app;")
    op.execute("DROP ROLE IF EXISTS placeme_app;")
