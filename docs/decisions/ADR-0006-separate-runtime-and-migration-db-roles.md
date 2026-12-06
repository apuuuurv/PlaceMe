# ADR-0006 — Separate migration (owner) and runtime database roles

- **Status:** Accepted — **implemented in Phase 01** (see update below)
- **Provenance:** Approved in Phase 00 — the project owner's Phase 00 instruction lists this as a "required correction" and requires RLS to be exercised by a non-superuser runtime role (EC-TEN-3)
- **Date:** 2026-12-05
- **Related phases:** 01 (implementation)

## Context
Verified 2026-12-05: the running application's `DATABASE_URL` user equals `POSTGRES_USER`, which the official Postgres image creates as a **superuser** (`rolsuper = t`, `rolbypassrls = t`). Superusers bypass RLS even with `FORCE`. Migration `0003` created `placeme_app` as `NOLOGIN` but nothing uses it, and its grants are blanket and one-time.

## Decision
Use two distinct roles:
1. **Owner/migration role** — owns the schema, runs Alembic, may create objects. Never used by the running API.
2. **Runtime role** — `LOGIN`, `NOSUPERUSER`, `NOBYPASSRLS`, not the table owner, granted only the privileges it needs (with default privileges so future tables are covered deliberately). The API, seed-at-runtime tooling and integration tests connect as this role.

Exact role names, secret handling, compose/CI wiring and the migration that provisions them are **to be decided in Phase 01**. This ADR does not claim any of it exists.

## Alternatives considered
- Keep superuser and rely on application filters (rejected: violates EC-TEN-3).
- `SET ROLE placeme_app` per transaction from a superuser connection (workable but leaves the connection privileged; weaker).
- Make the table owner the runtime role (rejected: owners bypass RLS unless `FORCE`, and own DDL powers).

## Reasons
Only a non-bypass role makes RLS an actual security boundary; separating owner from runtime also limits blast radius of SQL injection.

## Consequences and trade-offs
- Migrations and runtime need separate credentials/URLs (config change in compose, CI, docs).
- Every migration must manage runtime grants (EC-TEN-8).
- Tests that need cross-tenant setup must use the owner role for fixtures and the runtime role for assertions.
- Until Phase 01 completes, **docs must continue to list KI-01/KI-02 as unresolved**.

## Update — Phase 01 (2026-12-05): implemented

Implemented and verified on the local dev database and on disposable test databases:

- Roles (provisioned by `scripts/db/provision_roles.sh` → `scripts/db/provision_roles.sql`, idempotent, run as the PostgreSQL administrator):
  - `placeme_owner` — NOLOGIN, NOSUPERUSER, NOBYPASSRLS; owns every table and function in `public`.
  - `placeme_migrator` — LOGIN, NOSUPERUSER, NOBYPASSRLS, NOINHERIT; member of `placeme_owner` **WITH INHERIT FALSE, SET TRUE** (may `SET ROLE`, does not inherit).
  - `placeme_app` — LOGIN, NOSUPERUSER, NOBYPASSRLS, NOINHERIT; member of no role; owns nothing.
  - The original superuser (`POSTGRES_USER`) remains for administration and provisioning only.
- Connections: FastAPI uses `DATABASE_URL` (`placeme_app`); Alembic and the seed script use `MIGRATION_DATABASE_URL` (`placeme_migrator`) and `SET ROLE placeme_owner` (`MIGRATION_DB_ROLE`). Alembic refuses to run without `MIGRATION_DATABASE_URL` (no fallback to the runtime URL).
- Fail-closed guard: every new pooled connection checks whether the login role is, or can become, a superuser/BYPASSRLS role and refuses it (`core/database.py`, `PrivilegedDatabaseRoleError`); `/health/ready` reports 503.
- The backend container no longer receives the whole `.env` (no administrator password inside the API container).
- Least-privilege grants and default privileges: migration `0004_role_separation_rls_audit`; table classification in [ADR-0011](ADR-0011-table-classification-and-preauth-lookups.md).
- Evidence: `tests/test_db_roles.py` (17 tests) and live `pg_stat_activity` showing the API connected as `placeme_app` / `application_name=placeme-api`.


## Update — Phase 01 remediation (2026-12-06)

Independent review found that the separation was weaker in practice than recorded above. Corrected and verified ([PHASES/PHASE_01_REMEDIATION.md](../PHASES/PHASE_01_REMEDIATION.md)):

- **Migrator credential removed from the API.** Until now the backend container also received `MIGRATION_DATABASE_URL` (so that `docker compose exec backend alembic …` worked), which meant a compromised API process held owner-level DDL power (KI-23). The long-running `backend` service now receives only the runtime `DATABASE_URL`. A one-shot `migrate` service under the `tools` Compose profile is the *only* service with the migrator credential: `docker compose --profile tools run --rm migrate` (Alembic upgrade), `… migrate python -m app.scripts.seed_demo` (seed). It exits after each run. `docker-compose.prod.yml` keeps the same separation. Settings no longer require `JWT_SECRET`/`DATABASE_URL` for tooling (`validate_for_api()` enforces them at API start-up), so the migrate service does not need the JWT secret either.
- **PostgreSQL container** no longer uses `env_file: .env`; it receives only `POSTGRES_DB/USER/PASSWORD` (previously it also saw `JWT_SECRET` and the URLs).
- **Administrator credential.** The local administrator password and `JWT_SECRET` were still the values published in `.env.example` and port 5432 was published on all interfaces (KI-26). The administrator password was rotated in the database (a locally computed SCRAM-SHA-256 verifier was sent, never the plaintext), `JWT_SECRET` was regenerated, and all dev ports are bound to `127.0.0.1`. `.env.example` now contains only invalid `CHANGE_ME_*` placeholders that the code refuses.
- **Owner engine role persistence.** `build_owner_engine` issued `SET ROLE placeme_owner` inside the driver's implicit transaction, so the first rollback reverted the connection to `placeme_migrator`. The `SET ROLE` is now committed on connect (`test_owner_engine_role_survives_rollback_and_reuse`).
- **Default function privileges.** The `0004` statement `ALTER DEFAULT PRIVILEGES FOR ROLE placeme_owner IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC` had no effect (schema-scoped defaults cannot revoke a global default). Migration `0005_default_acl_member_insert` applies the global form.
- **Limits that remain:** the runtime role can still set its own RLS context through `set_config` (see ADR-0005 update, KI-24); keeping the migrator and administrator credentials out of the API bounds what an API compromise can escalate to.
