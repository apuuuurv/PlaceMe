# PlaceME — Engineering Contracts

> **Purpose:** The non-negotiable rules every PlaceME change must satisfy.
> **Authority:** Established in Phase 00 (2026-12-05). These contracts are *targets the codebase must meet*, not a description of what it already does. The **Compliance** column records the honest current state.
> **Change control:** A contract may only be changed through an Accepted ADR in [`decisions/`](decisions/) and a [DECISIONS.md](DECISIONS.md) entry. Never weaken a contract silently, in code review comments, or in a phase report.

Status labels follow [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md): DONE, PARTIAL, SCAFFOLDED, MOCKED, PLANNED, NOT IMPLEMENTED, UNVERIFIED. In the Compliance columns, **MET** / **NOT MET** / **PARTIAL** / **N/A YET** describe whether the *current repository* satisfies the contract. **Last verified: Phase 01 (2026-12-05), branch `mehul`.** The Phase 00 compliance snapshot (baseline `f001d06`) is preserved in git history (commit `af04625`).

---

## 1. Source-of-truth hierarchy

When two sources disagree, the higher one wins, and the lower one must be corrected (with a dated correction record in [PROJECT_HISTORY.md](PROJECT_HISTORY.md), never a silent edit).

1. Actual source code and database migrations.
2. Verified test results.
3. Current API and schema implementation (live `/openapi.json`, `pg_catalog`).
4. Approved Architecture Decision Records.
5. Project documentation.
6. Proposed roadmap and future ideas.

Documentation must never claim that a planned feature is implemented because it appears in a roadmap or design specification.

---

## 2. Tenant isolation

| ID | Contract | Compliance (2026-12-06, Phase 01 remediation) |
|---|---|---|
| EC-TEN-1 | Every tenant-owned record carries a non-null `tenant_id` referencing `tenants(id)`. | MET — `tenant_memberships`, `student_profiles`; `audit_logs` uses nullable `tenant_id` for user/system-level events by design (ADR-0014). |
| EC-TEN-2 | The database itself enforces the tenant boundary through PostgreSQL RLS (`ENABLE` + `FORCE`) on every tenant-owned table, in addition to application-level scoping. | MET — FORCE RLS on `tenant_memberships`, `student_profiles`, `audit_logs`; every table classified in ADR-0011. |
| EC-TEN-3 | **RLS must be exercised by a non-superuser, non-`BYPASSRLS` runtime role.** Migrations run as a separate owner role. Tests that claim isolation must run as the runtime role. | **MET (Phase 01)** — API connects as `placeme_app` (verified in `pg_stat_activity`); migrations as `placeme_migrator` → `placeme_owner` from the one-shot `migrate` service only (the API container has no `MIGRATION_DATABASE_URL` since the remediation); a connection guard refuses privileged roles; isolation tests use the runtime credentials (`tests/test_rls_runtime.py`). |
| EC-TEN-4 | Missing tenant context fails safe (zero rows / rejected write), never "all rows". | MET — verified on the runtime connection for every RLS table. |
| EC-TEN-5 | No cross-tenant access, via API, direct DB query, background task or shared resource. | MET for existing surfaces (API tests + runtime-role DB tests; no background tasks exist). |
| EC-TEN-6 | Tenant context is set per transaction (`set_config(..., true)`), never per connection/session; in addition every pool check-in `RESET`s `app.current_tenant_id`/`app.current_user_id` (and discards the connection if that fails), so no residual session-level value can reach another request. | MET — `identity/repository.py` (`set_rls_user_context`, `set_rls_tenant_context`); `core/database.py` (`_install_context_reset`); `test_session_level_context_is_cleared_on_pool_checkin`, `test_failed_context_reset_discards_the_connection`. |
| EC-TEN-7 | New tenant-owned tables use composite `(tenant_id, id)` keys so children cannot reference another tenant's parent. | N/A YET — no tenant-owned child tables exist; `UNIQUE(tenant_id, id)` on `student_profiles` is ready for Phase 02. |
| EC-TEN-8 | Every migration that adds a table also grants the runtime role exactly the privileges it needs (no blanket grants, no reliance on one-off `GRANT ... ON ALL TABLES`). The same applies to functions: functions created by `placeme_owner` are not executable by `PUBLIC` by default, so each needed `EXECUTE` is granted explicitly. | MET — `0004` replaced blanket grants with an explicit matrix; no default table grants; `test_runtime_privilege_matrix` fails if grants drift. Function default: the 0004 statement was ineffective (schema-scoped); **`0005` adds the global default ACL** (`test_new_owner_function_is_not_executable_by_runtime_role`). |
| EC-TEN-9 | RLS scope is stated honestly: it protects against unscoped queries and missing tenant filters in application code, **not** against arbitrary SQL executed as `placeme_app` (which can call `set_config` itself). SQL must be parameterised; no endpoint may execute caller-supplied SQL. | MET for current code (all SQL parameterised or ORM-built; the second independent review found no SQL-injection surface in the inspected code). **Residual limitation (KI-24, KI-28; ADR-0005 final update):** with arbitrary SQL as `placeme_app` *or a compromised API process*, forged context lets an attacker insert a refresh session for any user and redeem it via `/auth/refresh` (account takeover, incl. T&P Admin), create users/student enrolments in other tenants, and enumerate all emails + Argon2id hashes. Not resolved; production hardening tracked as KI-32 (definer-only session creation/rotation, no direct runtime `INSERT` on `refresh_sessions`). |

## 3. Authentication and authorisation

| ID | Contract | Compliance |
|---|---|---|
| EC-AUTH-1 | Every protected endpoint depends on `get_current_auth` or `require_roles(...)`. Public endpoints are an explicit, reviewed allow-list. | MET; public set = health, `/tenants` (slug + name only), register (disabled by default), login, refresh. |
| EC-AUTH-2 | Sensitive actions enforce role-based authorisation server-side. The frontend `ProtectedRoute` is a UX convenience only. | MET for current endpoints. |
| EC-AUTH-3 | **JWT claims never replace database-backed membership validation.** Tenant and role are re-derived from `tenant_memberships` on each request. | MET — `get_tenant_context` verifies tenant and active role in the DB; requested context comes from the server-side session row; `/auth/me` reports the DB-verified role. |
| EC-AUTH-4 | Tokens live only in HttpOnly cookies; never in `localStorage`/`sessionStorage`. Mutating cookie-authenticated requests require the CSRF double-submit header. | MET. |
| EC-AUTH-5 | Secrets are never committed, logged, printed in docs or exposed via API/`VITE_*`. `.env` stays untracked. Committed examples hold only invalid `CHANGE_ME_*` placeholders, and the code refuses known placeholders (`JWT_SECRET`, `DEMO_SEED_PASSWORD`, provisioning passwords). Each container receives only the variables it needs. | MET (`.env` untracked, mode 600; admin password and `JWT_SECRET` rotated off the published values in the remediation; engines use `hide_parameters=True` so SQLAlchemy never renders bound values such as password hashes into logs or error text; PostgreSQL's own error text can still quote an offending value (e.g. a duplicate-key `DETAIL`), so `hide_parameters` is a mitigation, not a guarantee.) |
| EC-AUTH-6 | Account creation into a tenant requires an authorisation path (invite, enrolment list or admin action); a public tenant slug alone is not sufficient. | MET by default — self-registration disabled (`ALLOW_PUBLIC_REGISTRATION=false`, ADR-0013). No authorised onboarding path exists yet (dev seed only). |
| EC-AUTH-7 | Authentication endpoints are rate-limited / lockout-protected. | **PARTIAL** — `/auth/login` has an in-process per-IP and per-email failed-attempt limiter (429 `AUTH_RATE_LIMITED`, `Retry-After`; enumeration-safe). Not shared across workers/instances and keyed on the direct peer address (KI-13, KI-30). Refresh/register not limited (register is disabled). |
| EC-AUTH-8 | A user may hold several roles in one tenant, or the model forbids it explicitly; code and schema must agree. | MET — multiple roles with an explicit, DB-verified active role (ADR-0012). |

## 3a. Tenant-context binding (added Phase 01)

- EC-CTX-1: RLS context (`app.current_user_id`, `app.current_tenant_id`) is set only by the auth dependencies or by a service acting for the authenticated user — **never implicitly inside repository functions**.
- EC-CTX-2: A requested tenant or role (header, session row, JWT claim) is a *selector*, not proof; it is verified against active `tenant_memberships` before `app.current_tenant_id` is bound.
- EC-CTX-3: Writes that need RLS context (including audit events) happen **before** the transaction commits; services own one unit of work and commit once.

## 3b. Audit logging (added Phase 01)

- EC-AUD-1: Security-relevant and decision events are recorded in `audit_logs` via `record_event()` in the same transaction as the change. **Exception:** unauthenticated requests rejected before any state change *and* without any rate limit (currently: public registration while disabled) are written to the structured application log (`auth.registration.rejected`), not to `audit_logs`, so anonymous callers cannot grow the table at will. Throttled logins are likewise logged (`auth.login.rate_limited`), not audited.
- EC-AUD-2: Audit records are **append-only against the normal application runtime role**: `placeme_app` has INSERT only and a trigger blocks UPDATE/DELETE/TRUNCATE; no endpoint may update or delete audit rows. This is *not* immutability: `placeme_owner` can disable the triggers, change RLS or drop the table, and a PostgreSQL superuser bypasses everything. Tamper resistance against privileged database users needs external WORM storage or cryptographic anchoring (deferred, KI-27).
- EC-AUD-3: Audit metadata never contains passwords, tokens, cookies, secrets or request bodies; only minimal, flat, bounded fields (`sanitize_metadata`).
- EC-AUD-4: Tenant-owned events carry the tenant from the verified context; the database rejects events for another tenant or a spoofed actor.
- EC-AUD-5: New event types are added to `AuditEvent` and documented in [DATABASE_SCHEMA.md §0](DATABASE_SCHEMA.md).

## 4. Evidence integrity *(PLANNED — no evidence code exists yet)*

- EC-EVD-1: Every evidence record identifies its **student** and **tenant**.
- EC-EVD-2: Every evidence record records its **source** (type) and a **supporting reference** (URL, file, assessment id…).
- EC-EVD-3: Evidence review history is traceable: who reviewed, when, decision, rationale — append-only.
- EC-EVD-4: Competency verification requires valid supporting evidence **and** the required review.
- EC-EVD-5: Evidence records have a *review status* (e.g. draft, submitted, under review, accepted, rejected, revoked). This is **not** the competency state.

## 5. Competency states *(PLANNED)*

A student's competency in a skill is in exactly one of:

`Claimed` → `Observed` → `Evidence-linked` → `Verified` → `Expired`

(Transitions between states, including permitted downgrades and re-verification, are defined in an ADR before implementation — see [ADR-0007](decisions/ADR-0007-evidence-status-vs-competency-state.md).)

- EC-CMP-1: **Competency state ≠ evidence review status.** They are separate columns/concepts and must never be merged or used interchangeably in code, schema, API or UI.
- EC-CMP-2: State transitions are computed/validated in the service layer and covered by state-machine tests.

## 6. Verification *(PLANNED)*

- EC-VER-1: **No skill becomes `Verified` solely because a technology name appears in a repository, README, résumé or self-claim.**
- EC-VER-2: Evidence **confidence** (how strongly an item supports a claim) and **verification status** (whether a qualified reviewer/assessment confirmed it) are separate fields.
- EC-VER-3: Evidence **expiry** is respected: expired evidence stops supporting a `Verified` competency, which moves to `Expired`.
- EC-VER-4: Deterministic logic decides states and gaps. AI/ML may only *suggest*; suggestions are tagged with provenance and never mutate verification state.

## 7. API contracts

- EC-API-1: Every endpoint has explicit Pydantic request and response schemas.
- EC-API-2: Authentication and permission requirements are documented in [API_CONTRACT.md](API_CONTRACT.md) *in the same phase* the endpoint is added.
- EC-API-3: Breaking changes are versioned (`/api/v2`) or migrated with a documented deprecation path.
- EC-API-4: Errors use RFC 7807 `application/problem+json` with a stable `error_code`. Unexpected errors must not surface as unhandled 500s for foreseeable input (e.g. FK/unique violations) *(KI-05 fixed in Phase 01 for student profiles and registration.)*
- EC-API-5: "Implemented" endpoints in docs must match the live `/openapi.json`.

## 8. Database changes

- EC-DB-1: All schema changes go through Alembic migrations. No `create_all()`.
- EC-DB-2: Merged migrations are never edited. Corrections are new migrations.
- EC-DB-3: Destructive migrations (drop/rename/type-narrowing) need written justification and a backup/rollback strategy recorded in the phase report.
- EC-DB-4: Critical integrity rules are enforced by constraints (NOT NULL, FK, UNIQUE, CHECK), not only application code.
- EC-DB-5: Every migration is tested on a fresh database (`upgrade head`) and, where meaningful, `downgrade`. `alembic heads` returns exactly one head.
- EC-DB-6: Migrations run as the **owner role**; the application runs as the **runtime role** (see EC-TEN-3). *(MET since Phase 01: `alembic/env.py` requires `MIGRATION_DATABASE_URL` and does `SET ROLE placeme_owner`; migrations 0004/0005 refuse any other `current_user`.)* The migrator credential is given **only** to the one-shot `migrate` Compose service (`docker compose --profile tools run --rm migrate`), never to the long-running API container.
- EC-DB-7: Roles are provisioned only by the idempotent `scripts/db/provision_roles.sh` (run as the database administrator). Migrations never create roles or grant role memberships.
- EC-DB-8: A logical backup (`pg_dump -Fc`) is taken before any migration that changes roles, privileges or policies or drops data, and is stored outside the repository.

## 9. Testing

- EC-TST-1: Every major feature ships with automated tests in the same phase.
- EC-TST-2: Tenant-sensitive functionality requires isolation tests that run **as the runtime role**.
- EC-TST-3: Regression tests protect existing behaviour; the full suite must pass before a phase is reported complete.
- EC-TST-4: **No feature is declared complete without recorded test results** (exact command, counts, date, commit).
- EC-TST-5: Tests that write to PostgreSQL run only against an isolated throwaway database — never the developer's local demo database. See [TESTING_STRATEGY.md](TESTING_STRATEGY.md). *(Enforced since Phase 01: `tests/conftest.py` aborts live runs whose URLs target a protected database name, default `placeme`.)*
- EC-TST-6: With `RUN_LIVE_DB_TESTS=1` a skipped test is a failure (exit status 1), so CI cannot pass while silently skipping database tests. Security assertions check the specific SQLSTATE/message (e.g. `42501`), not "any database error".

## 10. Documentation

- EC-DOC-1: Documentation is updated in the **same phase** as the implementation.
- EC-DOC-2: Planned and implemented capabilities are visibly separated (status labels, "PLANNED" sections).
- EC-DOC-3: [PROJECT_HISTORY.md](PROJECT_HISTORY.md) is append-only. Errors are corrected by appending a correction record, not by editing the past.
- EC-DOC-4: Every phase produces a completion report in `docs/PHASES/` using [the template](TEMPLATES/PHASE_COMPLETION_TEMPLATE.md).
- EC-DOC-5: Docs never contain secret values (only variable *names*).

## 11. Process

- EC-PRC-1: Work only within the approved phase scope. No silent start of another phase.
- EC-PRC-2: A phase is `DONE` only when its acceptance criteria are verified. Failures are reported honestly.
- EC-PRC-3: After a phase, stop and wait for human review.
