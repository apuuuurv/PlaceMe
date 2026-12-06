"""Global default function ACL for placeme_owner; student-only runtime membership inserts

Revision ID: 0005_default_acl_member_insert
Revises: 0004_role_separation_rls_audit
Create Date: 2026-12-05 23:55:00

Phase 01 security remediation (docs/PHASES/PHASE_01_REMEDIATION.md):

1. R-05: 0004 ran ``ALTER DEFAULT PRIVILEGES FOR ROLE placeme_owner IN SCHEMA public
   REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC``. A schema-scoped default ACL can only
   *add* to the global defaults, so that statement stored nothing (pg_default_acl stayed
   empty) and new functions created by placeme_owner remained executable by PUBLIC.
   The global form below records a real default ACL: functions created by
   placeme_owner from now on are executable only by their owner until a migration
   grants EXECUTE explicitly. Existing functions keep their explicit ACLs (already
   revoked from PUBLIC in 0004; only the two auth lookups are granted to placeme_app).

2. R-09A: the 0004 INSERT policy on tenant_memberships accepted any role for any
   row in the tenant context, so a forged context could create a tnp_admin
   membership through the runtime role. Runtime (placeme_app) inserts are now limited
   to the self-registration shape: a ``student`` membership for the context user in
   the context tenant. Privileged memberships are provisioned only by trusted tooling
   running as placeme_owner (FORCE RLS applies to the owner, hence its own policy).

Must run as placeme_owner (Alembic: placeme_migrator + SET ROLE placeme_owner).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_default_acl_member_insert"
down_revision: str | Sequence[str] | None = "0004_role_separation_rls_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_CTX = "NULLIF(current_setting('app.current_tenant_id', true), '')::uuid"
_USER_CTX = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF current_user <> 'placeme_owner' THEN
                RAISE EXCEPTION
                    'Migration 0005 must run as placeme_owner (current_user=%)', current_user;
            END IF;
        END
        $$;
        """
    )

    # 1. Global (not schema-scoped) default ACL for functions created by placeme_owner.
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE placeme_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;"
    )

    # 2. Runtime membership inserts: student self-registration shape only.
    op.execute("DROP POLICY IF EXISTS tenant_memberships_insert ON tenant_memberships;")
    op.execute(
        f"""
        CREATE POLICY tenant_memberships_insert_runtime_student ON tenant_memberships
        FOR INSERT TO placeme_app
        WITH CHECK (
            tenant_id = {_TENANT_CTX}
            AND user_id = {_USER_CTX}
            AND role = 'student'
        );
        """
    )
    op.execute(
        f"""
        CREATE POLICY tenant_memberships_insert_provisioning ON tenant_memberships
        FOR INSERT TO placeme_owner
        WITH CHECK (tenant_id = {_TENANT_CTX});
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS tenant_memberships_insert_provisioning ON tenant_memberships;"
    )
    op.execute(
        "DROP POLICY IF EXISTS tenant_memberships_insert_runtime_student ON tenant_memberships;"
    )
    op.execute(
        f"""
        CREATE POLICY tenant_memberships_insert ON tenant_memberships FOR INSERT
        WITH CHECK (tenant_id = {_TENANT_CTX});
        """
    )
    # Restores the built-in default (EXECUTE for PUBLIC on new functions).
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE placeme_owner GRANT EXECUTE ON FUNCTIONS TO PUBLIC;"
    )
