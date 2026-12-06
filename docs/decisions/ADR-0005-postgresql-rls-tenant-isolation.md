# ADR-0005 — PostgreSQL Row-Level Security for tenant isolation

- **Status:** Accepted — runtime enforcement completed in Phase 01 (see update below)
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

## Update — Phase 01 (2026-12-05)

KI-01 is resolved: the API now connects as `placeme_app` (no superuser, no BYPASSRLS), so the policies are enforced for real traffic. Verified with the runtime credentials (no `SET ROLE`): no context ⇒ 0 rows; tenant A context ⇒ only tenant A rows; inserting a tenant B row under tenant A context ⇒ `new row violates row-level security policy`; rollback and pooled-connection reuse leave no context behind (`tests/test_rls_runtime.py`). Phase 01 also split the membership policy (writes require tenant context), added self-only RLS to `users` and owner-only RLS to `refresh_sessions`, and added `audit_logs` — see [ADR-0011](ADR-0011-table-classification-and-preauth-lookups.md).


## Update — Phase 01 remediation (2026-12-06): scope of the guarantee

- **What RLS protects against here:** application code that forgets a tenant filter or issues an unscoped query, and requests that never bound a verified context (fail closed: 0 rows / rejected writes).
- **What it does not protect against:** arbitrary SQL executed as `placeme_app` (SQL injection, a compromised API process). The context lives in custom settings (`app.current_tenant_id`, `app.current_user_id`) that the runtime role can set itself, so such SQL can choose any tenant. The review demonstrated this, including inserting a `tnp_admin` membership under a forged context. Mitigations: parameterised SQL is mandatory (EC-TEN-9); runtime membership inserts are now limited to `role = 'student'` for the context user (`0005`); the API holds no migrator or administrator credential; runtime grants are minimal (no DELETE/TRUNCATE, INSERT-only audit).
- **Context lifetime:** values are set transaction-locally (`set_config(..., true)`), and every pooled connection is cleaned on check-in (`RESET app.current_tenant_id; RESET app.current_user_id`, committed; on failure the connection is discarded). The review showed that a session-level value could previously survive into the next request on the same pooled connection; `test_session_level_context_is_cleared_on_pool_checkin` now covers it. Evidence: [PHASES/PHASE_01_REMEDIATION.md](../PHASES/PHASE_01_REMEDIATION.md).

## Update — Phase 01 final corrections (2026-12-06): demonstrated impact of forged context (KI-24, KI-28, KI-32)

The second independent review reproduced, on a disposable database, what arbitrary SQL as `placeme_app` can do with forged `app.current_user_id` / `app.current_tenant_id`. The earlier wording ("can choose any tenant") understated it. **Precondition** for everything below: arbitrary SQL execution as the shared runtime role `placeme_app`, or compromise of the API process. The second independent review found no SQL-injection surface in the inspected code; the exposure is an architectural boundary limitation, not an observed exploit path.

- **Session forgery / account takeover (KI-24):** the runtime role has direct `INSERT` on `refresh_sessions`, whose policy only checks `user_id = ctx_user`. Such SQL can insert a session for **any** user with a token it chose and then call `POST /api/v1/auth/refresh` to obtain an authenticated session as that user — including a **T&P Admin**. The `0005` student-only membership rule does not prevent this: it stops *new* privileged memberships, not takeover of *existing* privileged accounts.
- **Cross-tenant writes (KI-24):** it can create users, student memberships and student profiles in other tenants.
- **Credential enumeration (KI-28):** it can read every user's email and Argon2id hash through ordinary `SELECT` under forged context (all 1,067 users in the reviewer's test DB), without knowing any email.

**Decision:** accepted as a documented residual limitation for the Phase 01 hackathon demo candidate; **not resolved**. Tracked production hardening (**KI-32**): issue/rotate/revoke refresh sessions only through narrow `SECURITY DEFINER` functions owned by `placeme_owner`, and revoke the runtime role's direct `INSERT` (and broad `UPDATE`) on `refresh_sessions`; review direct runtime `INSERT` on `users`/`student_profiles` likewise; separate credential verification for KI-28. Not implemented in Phase 01.
