# ADR-0011 — Table access classification and pre-authentication lookups

- **Status:** Accepted
- **Provenance:** Approved in Phase 01 (owner's Phase 01 instruction: classify every table, protect session data, avoid RLS chicken-and-egg on membership lookup); implemented in migration `0004_role_separation_rls_audit`
- **Date:** 2026-12-05
- **Related phases:** 01, every later phase adding tables

## Context
Once the runtime role stopped bypassing RLS (ADR-0006), each table needed an explicit access model. Two flows run before any user context exists: login (lookup by email) and refresh (lookup by token hash). Tenant membership must also be verifiable *before* a tenant context is bound.

## Decision

| Table | Class | RLS | Runtime (`placeme_app`) grants | Policy |
|---|---|---|---|---|
| `tenants` | Global tenant directory | No | SELECT | — (public directory: slug, name, status) |
| `users` | Global identity | ENABLE (not FORCE) | SELECT, INSERT | self only: `id = app.current_user_id` (SELECT/INSERT/UPDATE) |
| `refresh_sessions` | User-owned session data | ENABLE (not FORCE) | SELECT, INSERT, UPDATE | owner only: `user_id = app.current_user_id` |
| `tenant_memberships` | Tenant-owned | ENABLE + FORCE | SELECT, INSERT | SELECT: tenant ctx **or** own user; INSERT/UPDATE: tenant ctx only |
| `student_profiles` | Tenant-owned | ENABLE + FORCE | SELECT, INSERT | tenant ctx (unchanged from 0002) |
| `audit_logs` | Tenant-or-user-scoped, append-only | ENABLE + FORCE | INSERT only | INSERT: tenant NULL or = ctx **and** actor NULL or = user ctx; SELECT only for `placeme_owner` |
| `alembic_version` | Migration metadata | No | none | — |

- **Pre-auth lookups** use two `SECURITY DEFINER` SQL functions owned by `placeme_owner`, `search_path` pinned to `pg_catalog, pg_temp`, `EXECUTE` revoked from PUBLIC and granted only to `placeme_app`:
  - `auth_lookup_user_credentials(email) → (user_id, password_hash, is_active)`
  - `auth_lookup_refresh_session(token_hash) → (session_id, user_id)`
- `users` and `refresh_sessions` are **not** FORCEd precisely so these owner-defined functions can read them; every other path is RLS-bound.
- **Membership verification without tenant context:** the membership SELECT policy admits the user's own rows, so `get_tenant_context` reads the caller's memberships under user context, verifies the requested tenant/role, and only then binds `app.current_tenant_id`.
- Repository functions never set RLS context implicitly (a staff lookup about another user cannot rebind the acting user's context).

## Alternatives considered
- No RLS on `users`/`refresh_sessions` (simpler; any query bug could enumerate password hashes or sessions) — rejected.
- FORCE everywhere plus a `BYPASSRLS` auth role — reintroduces a bypass-capable login — rejected.
- Separate auth microservice — out of architecture (ADR-0001).

## Consequences and trade-offs
- Staff cannot read other users' names/emails yet (only self). A future "member directory" needs an explicit, tenant-scoped policy or view.
- Definer functions return `password_hash` to the runtime role; an attacker with SQL injection who knows an email could fetch that hash (same exposure as before, now narrower). *(Remediation 2026-12-06: confirmed by review T9 and tracked as KI-28; access is already limited to `placeme_app` + owner and exact-match lookups — see the update below.)* *[Corrected 2026-12-06, second review: "now narrower" is wrong for arbitrary SQL — such SQL can enumerate all emails and hashes through `SELECT` on `users` under forged context, without the function; see the final-corrections update below.]*
- RLS context is a GUC the runtime role can set itself; SQL injection could still forge context. Parameterised queries remain mandatory.
- Every new table must be classified here and granted explicitly (EC-TEN-8; enforced by `tests/test_db_roles.py::test_runtime_privilege_matrix`).

## Update — Phase 01 remediation (2026-12-06)

- **T9 (credential lookup):** `auth_lookup_user_credentials(email)` is executable only by `placeme_owner` and `placeme_app` (not PUBLIC, not the migrator), is `SECURITY DEFINER` with `search_path = pg_catalog, pg_temp`, and matches one exact, normalised email (patterns such as `%` return nothing). It must return the Argon2id hash because verification runs in the API; it cannot be restricted further without moving verification into PostgreSQL (Argon2id unavailable there) or splitting credential checks into a separate service/role. **This is not fully fixed:** arbitrary SQL as `placeme_app` can fetch the hash of a known email (KI-28). *[Corrected below: it can enumerate all of them.]* Hashes are not returned by the API; SQLAlchemy no longer renders bound parameters into logs or error text (`hide_parameters=True`; regression tests). PostgreSQL's own error text can still quote an offending value (e.g. a duplicate-key `DETAIL`), so `hide_parameters` is a mitigation, not a guarantee.
- **Membership inserts:** runtime INSERT on `tenant_memberships` is restricted to the self-registration shape (`role = 'student'`, own user, own tenant); privileged memberships are inserted only by trusted tooling as `placeme_owner` (`0005`).
- Evidence: [PHASES/PHASE_01_REMEDIATION.md](../PHASES/PHASE_01_REMEDIATION.md).

## Update — Phase 01 final corrections (2026-12-06): KI-28 restated

The second independent review showed that the credential function is **not** the limiting factor for an attacker with arbitrary SQL as `placeme_app`. **Precondition** for everything below: arbitrary SQL execution as the shared runtime role `placeme_app`, or compromise of the API process. The second independent review found no SQL-injection surface in the inspected code; the exposure is an architectural boundary limitation, not an observed exploit path.

1. `auth_lookup_user_credentials` is restricted to its intended callers (EXECUTE only `placeme_owner` + `placeme_app`; exact match; pinned `search_path`; regression-tested). This remains true.
2. The API and frontend do not return password hashes in any normal response, and hashes did not appear in logs on tested paths.
3. **However**, such SQL can forge tenant context to read `tenant_memberships` (yielding user IDs), then forge user context to `SELECT` each user's row, including `email` and `password_hash` — **enumerating every account without knowing any email** (the reviewer retrieved all 1,067 hashes in the disposable test DB).
4. This needs arbitrary SQL as the shared runtime role or compromise of the API process; no SQL-injection surface was found in the inspected code.
5. It is an **architectural security boundary limitation** (self-only `users` RLS keyed on a GUC the runtime role can set). Not resolved. Remedy (deferred, before production): a credential-verification path the runtime role cannot reach, and no direct runtime `SELECT` of `password_hash`.
