# ADR-0005 — PostgreSQL Row-Level Security for tenant isolation

- **Status:** Accepted *(decision stands; implementation is incomplete — see consequences)*
- **Provenance:** Retrospective (design `ARCHITECTURE.md §9`, `DATABASE_SCHEMA.md §1`; policies verified in migration `0002` and the live database)
- **Date:** 2026-12-05
- **Related phases:** 01 (completion), every later phase adding tenant tables

## Context
Shared-schema multi-tenancy means a missing `WHERE tenant_id = …` would leak data. The blueprint calls for "defense in depth": application filters **plus** PostgreSQL RLS.

## Decision
Tenant-owned tables enable and **force** RLS with a policy comparing `tenant_id` to `current_setting('app.current_tenant_id', true)`. The application sets context per transaction with `set_config(..., true)`. Application repositories also filter by `tenant_id` explicitly.

## Alternatives considered
Application-only filtering; schema-per-tenant; database-per-tenant (not recorded as evaluated historically).

## Reasons
Database-level safety net independent of application bugs.

## Consequences and trade-offs
- **Verified (2026-12-05):** policies exist on `tenant_memberships` and `student_profiles`; under a non-superuser role (`placeme_app`) they fail closed with no context and isolate correctly with context; context does not leak across transactions.
- **Verified defect (KI-01):** the application connects as a superuser with `BYPASSRLS`, so the policies are **not enforced for real traffic**. Today isolation depends solely on application filters. `FORCE ROW LEVEL SECURITY` does not bind superusers.
- The existing test that checks RLS uses `SET LOCAL ROLE placeme_app`, which validates the *policy*, not the *runtime path*.
- `users`, `tenants`, `refresh_sessions` are global and have no RLS by design.
- Correction is recorded in [ADR-0006](ADR-0006-separate-runtime-and-migration-db-roles.md).
