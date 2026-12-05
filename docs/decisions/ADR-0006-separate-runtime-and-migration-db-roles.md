# ADR-0006 — Separate migration (owner) and runtime database roles

- **Status:** Accepted *(decision approved; **NOT yet implemented**)*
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
