"""Least-privilege runtime grants, RLS hardening, multi-role sessions and audit log

Revision ID: 0004_role_separation_rls_audit
Revises: 0003_rls_app_role
Create Date: 2026-12-05 21:30:00

Prerequisite: scripts/db/provision_roles.sh has created placeme_owner, placeme_migrator
and placeme_app, and transferred ownership of existing tables to placeme_owner.
This migration must run as placeme_owner (Alembic connects as placeme_migrator and
executes SET ROLE placeme_owner, see alembic/env.py).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_role_separation_rls_audit"
down_revision: str | Sequence[str] | None = "0003_rls_app_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_CTX = "NULLIF(current_setting('app.current_tenant_id', true), '')::uuid"
_USER_CTX = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
_ROLES_SQL = "('student', 'tnp_admin', 'recruiter', 'assessor', 'university_admin')"


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'placeme_owner')
               OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'placeme_app') THEN
                RAISE EXCEPTION
                    'Roles missing: run scripts/db/provision_roles.sh before migrating';
            END IF;
            IF current_user <> 'placeme_owner' THEN
                RAISE EXCEPTION
                    'Migration 0004 must run as placeme_owner (current_user=%)', current_user;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_class c
                WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'
                  AND pg_get_userbyid(c.relowner) <> 'placeme_owner'
            ) THEN
                RAISE EXCEPTION
                    'Tables not owned by placeme_owner: re-run scripts/db/provision_roles.sh';
            END IF;
        END
        $$;
        """
    )

    # 1. Explicit active role on sessions (multi-role memberships) ------------------
    op.add_column("refresh_sessions", sa.Column("active_role", sa.String(length=32), nullable=True))
    op.create_check_constraint(
        op.f("ck_refresh_sessions_valid_active_role"),
        "refresh_sessions",
        f"active_role IS NULL OR active_role IN {_ROLES_SQL}",
    )

    # 2. Audit log -----------------------------------------------------------------
    op.create_table(
        "audit_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=True),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            r"event_type ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'",
            name=op.f("ck_audit_logs_event_type_format"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata) = 'object'", name=op.f("ck_audit_logs_metadata_is_object")
        ),
        sa.CheckConstraint(
            "octet_length(metadata::text) <= 4096", name=op.f("ck_audit_logs_metadata_size")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_audit_logs_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_audit_logs_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index("ix_audit_logs_tenant_id_created_at", "audit_logs", ["tenant_id", "created_at"])
    op.create_index(
        "ix_audit_logs_actor_user_id_created_at", "audit_logs", ["actor_user_id", "created_at"]
    )
    op.create_index(
        "ix_audit_logs_event_type_created_at", "audit_logs", ["event_type", "created_at"]
    )

    op.execute(
        """
        CREATE FUNCTION audit_logs_block_mutation() RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp
        AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only'
                USING ERRCODE = 'insufficient_privilege';
        END
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION audit_logs_block_mutation() FROM PUBLIC;")
    op.execute(
        "CREATE TRIGGER audit_logs_no_update_delete BEFORE UPDATE OR DELETE ON audit_logs "
        "FOR EACH ROW EXECUTE FUNCTION audit_logs_block_mutation();"
    )
    op.execute(
        "CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_block_mutation();"
    )

    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY;")
    op.execute(
        f"""
        CREATE POLICY audit_logs_insert ON audit_logs FOR INSERT
        WITH CHECK (
            (tenant_id IS NULL OR tenant_id = {_TENANT_CTX})
            AND (actor_user_id IS NULL OR actor_user_id = {_USER_CTX})
        );
        """
    )
    op.execute(
        "CREATE POLICY audit_logs_owner_read ON audit_logs FOR SELECT TO placeme_owner "
        "USING (true);"
    )

    # 3. tenant_memberships: reads by tenant OR own user; writes need tenant context --
    op.execute("DROP POLICY IF EXISTS tenant_memberships_isolation ON tenant_memberships;")
    op.execute(
        f"""
        CREATE POLICY tenant_memberships_select ON tenant_memberships FOR SELECT
        USING (tenant_id = {_TENANT_CTX} OR user_id = {_USER_CTX});
        """
    )
    op.execute(
        f"""
        CREATE POLICY tenant_memberships_insert ON tenant_memberships FOR INSERT
        WITH CHECK (tenant_id = {_TENANT_CTX});
        """
    )
    op.execute(
        f"""
        CREATE POLICY tenant_memberships_update ON tenant_memberships FOR UPDATE
        USING (tenant_id = {_TENANT_CTX})
        WITH CHECK (tenant_id = {_TENANT_CTX});
        """
    )

    # 4. users: global identity, visible to the runtime role only as "self".
    #    Not FORCEd so SECURITY DEFINER lookups (owned by placeme_owner) work pre-auth.
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY;")
    op.execute(f"CREATE POLICY users_self_select ON users FOR SELECT USING (id = {_USER_CTX});")
    op.execute(
        f"CREATE POLICY users_self_insert ON users FOR INSERT WITH CHECK (id = {_USER_CTX});"
    )
    op.execute(
        f"CREATE POLICY users_self_update ON users FOR UPDATE "
        f"USING (id = {_USER_CTX}) WITH CHECK (id = {_USER_CTX});"
    )

    # 5. refresh_sessions: user-owned session data.
    op.execute("ALTER TABLE refresh_sessions ENABLE ROW LEVEL SECURITY;")
    op.execute(
        f"CREATE POLICY refresh_sessions_owner ON refresh_sessions "
        f"USING (user_id = {_USER_CTX}) WITH CHECK (user_id = {_USER_CTX});"
    )

    # 6. Narrow pre-authentication lookups (no user context exists yet) ---------------
    op.execute(
        """
        CREATE FUNCTION auth_lookup_user_credentials(p_email text)
        RETURNS TABLE (user_id uuid, password_hash text, is_active boolean)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
            SELECT u.id, u.password_hash, u.is_active
            FROM public.users AS u
            WHERE u.email = lower(btrim(p_email))
        $$;
        """
    )
    op.execute(
        """
        CREATE FUNCTION auth_lookup_refresh_session(p_token_hash text)
        RETURNS TABLE (session_id uuid, user_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
            SELECT s.id, s.user_id
            FROM public.refresh_sessions AS s
            WHERE s.token_hash = p_token_hash
        $$;
        """
    )
    for fn in ("auth_lookup_user_credentials(text)", "auth_lookup_refresh_session(text)"):
        op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC;")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO placeme_app;")

    # 7. Least-privilege runtime grants (replaces the blanket grants of 0003) ---------
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM placeme_app;")
    op.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM placeme_app;")
    op.execute("GRANT SELECT ON tenants TO placeme_app;")
    op.execute("GRANT SELECT, INSERT ON users TO placeme_app;")
    op.execute("GRANT SELECT, INSERT ON tenant_memberships TO placeme_app;")
    op.execute("GRANT SELECT, INSERT, UPDATE ON refresh_sessions TO placeme_app;")
    op.execute("GRANT SELECT, INSERT ON student_profiles TO placeme_app;")
    op.execute("GRANT INSERT ON audit_logs TO placeme_app;")

    # Future functions created by placeme_owner are not executable by PUBLIC by default;
    # tables get no default grants: every migration grants explicitly (EC-TEN-8).
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE placeme_owner IN SCHEMA public "
        "REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;"
    )


def downgrade() -> None:
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE placeme_owner IN SCHEMA public "
        "GRANT EXECUTE ON FUNCTIONS TO PUBLIC;"
    )

    op.execute("DROP FUNCTION IF EXISTS auth_lookup_refresh_session(text);")
    op.execute("DROP FUNCTION IF EXISTS auth_lookup_user_credentials(text);")

    op.execute("DROP POLICY IF EXISTS refresh_sessions_owner ON refresh_sessions;")
    op.execute("ALTER TABLE refresh_sessions DISABLE ROW LEVEL SECURITY;")

    for policy in ("users_self_update", "users_self_insert", "users_self_select"):
        op.execute(f"DROP POLICY IF EXISTS {policy} ON users;")
    op.execute("ALTER TABLE users DISABLE ROW LEVEL SECURITY;")

    for policy in (
        "tenant_memberships_update",
        "tenant_memberships_insert",
        "tenant_memberships_select",
    ):
        op.execute(f"DROP POLICY IF EXISTS {policy} ON tenant_memberships;")
    op.execute(
        f"""
        CREATE POLICY tenant_memberships_isolation ON tenant_memberships
        USING (tenant_id = {_TENANT_CTX} OR user_id = {_USER_CTX})
        WITH CHECK (tenant_id = {_TENANT_CTX} OR user_id = {_USER_CTX});
        """
    )

    op.drop_index("ix_audit_logs_event_type_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_user_id_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_tenant_id_created_at", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.execute("DROP FUNCTION IF EXISTS audit_logs_block_mutation();")

    op.drop_constraint(
        op.f("ck_refresh_sessions_valid_active_role"), "refresh_sessions", type_="check"
    )
    op.drop_column("refresh_sessions", "active_role")

    # Restore the 0003 grant set.
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO placeme_app;"
    )
