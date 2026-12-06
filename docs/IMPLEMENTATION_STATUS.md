# PlaceME — Implementation Status

> **Last verified:** 2026-12-06, **Phase 01 final corrections** · **Branch:** `mehul` · **Base commit:** `af04625` (Phase 00); Phase 01 + remediation committed as the single Phase 01 commit `feat: complete PlaceME Phase 01 security foundation` on `mehul` (parent `af04625`; a commit cannot record its own SHA — see `git log af04625..origin/mehul`) · **Phase 01 status: remediation complete** — second independent review: *approvable with required fixes*; the three required fixes are done (KI-24/KI-28 documentation, frontend typecheck, refresh-session revocation). **Hackathon demo candidate, not production-ready.**
> **Maintenance rule:** Update this file at the end of **every** phase. Status reflects *verified source code and tests*, not documentation or roadmap. The Phase 00 snapshot of this file is preserved in commit `af04625`.

## Status labels

| Label | Meaning |
|---|---|
| DONE | Implemented **and** verified (tests or direct inspection) |
| PARTIAL | Implemented but with incomplete behaviour or known gaps |
| SCAFFOLDED | Structure exists; functionality is missing |
| MOCKED | Synthetic, hardcoded or demonstration data |
| PLANNED | Approved or proposed future work (see [PHASE_PLAN.md](PHASE_PLAN.md)) |
| NOT IMPLEMENTED | No meaningful implementation exists |
| UNVERIFIED | Cannot currently be confirmed |

## Verification record for this snapshot (Phase 01 remediation 2026-12-06, final re-run after the second review's required fixes)

| Check | How verified | Result |
|---|---|---|
| Backend tests | `pytest -p no:cacheprovider -q` in the backend container against a **disposable** PostgreSQL 16 (`RUN_LIVE_DB_TESTS=1`, runtime + migrator + disposable-superuser URLs; re-run after the final corrections) | **132 passed**, 0 failed, 0 skipped |
| Backend tests without DB | `pytest` without `RUN_LIVE_DB_TESTS` | 45 passed, 87 skipped |
| Skip enforcement | live run without `TEST_ADMIN_DATABASE_URL` | 21 passed, 2 skipped → **exit 1** (as designed) |
| Regression strength | new tests run against deliberately broken code copies and a DB at `0004` | all mutations detected (remediation report §11) |
| Ruff | `ruff check --no-cache .` / `ruff format --check --no-cache .` | All checks passed / 50 files already formatted |
| Migrations | fresh disposable DB: provision → `upgrade head` (0001→0005); `downgrade 0004` → `upgrade head`; `alembic heads`; `alembic check` | succeeded; single head `0005_default_acl_member_insert`; no drift |
| Dev database | verified backups → `docker compose --profile tools run --rm migrate` | `0004 → 0005`; tenants 2, users 7, memberships 8, profiles 2, refresh sessions 5, audit rows 7 — unchanged by the migration |
| Refresh-session revocation | verified `pg_dump -Fc` backup (`pg_restore --list` OK) → one transaction as the PostgreSQL administrator: `UPDATE refresh_sessions SET revoked_at = now() WHERE revoked_at IS NULL` | **3 → 0** active sessions; tenants/users/memberships/profiles/audit unchanged (2/7/8/2/9; audit content checksum identical); still at `0005`; fresh login → 200, logout → 204. **Demo users must sign in again** |
| Credentials | administrator password changed in PostgreSQL; `JWT_SECRET` regenerated | new admin credential authenticates, published one rejected; tokens verify with the new secret, a token forged with the published secret → 401 |
| Container environment | env **names** inspected in each running container | `postgres`: DB vars only; `backend`: no `MIGRATION_DATABASE_URL`, no admin password; `migrate`: migrator URL, no JWT/runtime URL |
| Ports | `docker compose ps`, `lsof`, `nc` to LAN IP and `::1` | 5432/8000/5173 bound to `127.0.0.1` only; closed on LAN and IPv6 |
| Frontend | ESLint / `npm run typecheck` (**`tsc -b`**) / Vitest / `vite build` | 0 errors (5 warnings) / clean — builds `tsconfig.app.json` (23 `src` files) and `tsconfig.node.json` (2 config files) / **11 passed** / success. *Correction:* the earlier `tsc --noEmit` checked **0 files** (root `tsconfig.json` has `"files": []`); an injected type error is caught by `tsc -b` (exit 2) and was missed by `tsc --noEmit` (exit 0) |
| Secret scan | every `.env` secret value searched in `git diff` and all tracked + untracked files | 0 occurrences; `.env` untracked, mode 600 |
| Compose | `docker compose config -q` (dev and dev+prod, `tools` profile) | valid |
| GitHub Actions | workflow not run (CI triggers only on pushes/PRs to `main`; the Phase 01 push goes to `mehul`) | **UNVERIFIED** |

---

## Status matrix

| Area | Status | What is actually present | Source / test references | Remaining work |
|---|---|---|---|---|
| **Infrastructure (local dev)** | DONE | Compose stack; **no service uses `env_file`**; ports bound to `127.0.0.1`; one-shot `migrate` service (profile `tools`) is the only holder of the migrator credential; role provisioning script | `docker-compose.yml`, `docker-compose.prod.yml`, `scripts/db/provision_roles.sh` | Container restart persistence verified (stack recreated, volume preserved); prod overlay not run end to end (UNVERIFIED) |
| **Database roles** | DONE | `placeme_owner` (owns schema), `placeme_migrator` (Alembic, SET ROLE owner — now committed so it survives rollbacks), `placeme_app` (runtime, no superuser/BYPASSRLS); connection guard refuses privileged logins; global default function ACL (`0005`) | `scripts/db/provision_roles.sql`, `core/database.py`, `alembic/env.py`, migration `0005`; `tests/test_db_roles.py` | Prod secret management |
| **Authentication** | PARTIAL | Login (optional role), refresh (rotating), logout, `/me` (DB-verified), switch tenant/role; Argon2id; cookie JWT; CSRF; unknown-email timing equalised; registration disabled by default; **in-process per-IP/per-email login throttling (429)** | `identity/service.py`, `identity/router.py`, `core/rate_limit.py`; `tests/test_auth_tenancy.py`, `tests/test_multi_role.py`, `tests/test_phase01_remediation.py` | Distributed rate limiting, security headers, password reset, email verification, refresh-reuse detection |
| **Multi-tenancy & RLS** | DONE (scope: unscoped queries / missing filters; **not** a boundary against arbitrary SQL as `placeme_app` — KI-24, KI-28) | Runtime-enforced RLS on memberships, profiles, audit (FORCE) and users/sessions (self/owner); membership verified before tenant context; per-transaction context; **pool check-in `RESET` of context (fail-closed)**; runtime membership inserts limited to students | migrations `0004`, `0005`; `core/database.py`; `tests/test_rls_runtime.py` | Not a defence against arbitrary SQL as `placeme_app` (KI-24: session forgery / account takeover; KI-28: email + hash enumeration); definer-based session creation (KI-32); apply the pattern to every new table |
| **Multiple roles per tenant** | DONE | Collection lookup; explicit active role on session; 409 role selection; immediate revocation; frontend role picker/switcher | ADR-0012; `tests/test_multi_role.py`, `frontend/src/App.test.tsx` | — |
| **Registration / onboarding** | PARTIAL | Public self-registration disabled by default (flag; rejections logged, not audited); seed creates demo accounts with a required `DEMO_SEED_PASSWORD` (`--reset-passwords` available) | ADR-0013, ADR-0015; `tests/test_registration.py`, `tests/test_seed_config.py` | No invitation / enrolment / admin-created account flow |
| **Student management** | PARTIAL | `GET/POST /students`, `GET /students/me`, `GET /students/{id}`; create validates membership; 4xx for conflicts | `students/service.py`; `tests/test_student_integrity.py` | Update/delete; UI |
| **Student profiles** | PARTIAL | `roll_number`, `department`, `graduation_year` | `students/models.py` | Richer profile (Phase 02) |
| **Audit and governance** | PARTIAL | `audit_logs` append-only **against the runtime role** (not immutable against owner/superuser), writer + sanitiser, 7 event types, validated request IDs | ADR-0014; `modules/audit/`; `tests/test_audit.py`, `tests/test_phase01_remediation.py` | Query API/UI, retention, WORM/anchoring (KI-27), consent (later) |
| **Evidence management** | NOT IMPLEMENTED | — | — | Phase 02 |
| **Competency system** | NOT IMPLEMENTED | — | — | Phase 02 |
| **Role intelligence (JDs)** | NOT IMPLEMENTED | — | — | Phase 03 |
| **Skill-gap engine** | NOT IMPLEMENTED | — | — | Phase 03 |
| **Learning-path recommendations** | NOT IMPLEMENTED | — | — | Phase 03 |
| **GitHub integration** | NOT IMPLEMENTED | — | — | Phase 05 |
| **Assessments** | NOT IMPLEMENTED | — | — | Phase 06 |
| **Placement orchestration** | NOT IMPLEMENTED | — | — | Phase 06–07 |
| **Student workspace (UI)** | SCAFFOLDED | `/student` session/tenant card | `pages/RoleDashboardPage.tsx` | Phase 02+ |
| **T&P dashboard (UI)** | SCAFFOLDED | `/tnp` placeholder | same | Phase 07 |
| **Recruiter portal (UI)** | SCAFFOLDED | `/recruiter` placeholder | same | Phase 07 |
| **Assessor workspace (UI)** | SCAFFOLDED | `/assessor` placeholder | same | Phase 02+ |
| **University-admin workspace (UI)** | SCAFFOLDED | `/university-admin` placeholder | same | later |
| **Auth UI** | DONE | Login, role picker (`/select-role`), college + role switchers with navigation and error display, 401 refresh-and-retry, registration hidden by default | `frontend/src/` | — |
| **Agentic / AI / ML** | NOT IMPLEMENTED | — | — | Phase 08 |
| **Testing** | PARTIAL | 132 backend (DB-role, runtime RLS, pool reset, owner engine, default ACL, multi-role, registration, throttling, request IDs, integrity, audit, regression) + 11 frontend; protected-DB guard; live runs fail on any skip | `backend/tests/`, `frontend/src/**/*.test.ts*` | E2E/browser tests; CI run unverified |
| **CI/CD** | PARTIAL | Backend CI provisions roles, migrates as migrator, `alembic check`, runs tests as runtime role; frontend CI | `.github/workflows/` | Not yet executed on GitHub; no Docker build/scan; no deploy |
| **Production readiness** | SCAFFOLDED | `docker-compose.prod.yml` (incl. the `migrate` job with migrator credential isolation) | — | TLS, secure cookies, security headers, distributed rate limiting, secret management, backups, tamper-evident audit storage |
| **Documentation** | DONE (for Phase 01 + remediation) | Governance docs updated; overstated RLS/audit claims corrected | `docs/` | Keep in sync |

---

## Known issues register

Severity: **P0** critical · **P1** high · **P2** medium · **P3** low. Resolved items stay listed for traceability.

| ID | Sev | Issue | Status (Phase 01) | Evidence / notes |
|---|---|---|---|---|
| KI-01 | P0 | Runtime DB role was a superuser with `BYPASSRLS`; RLS not enforced | **RESOLVED** | API connects as `placeme_app` (super=f, bypassrls=f); `test_db_roles.py`, `test_rls_runtime.py`, live `pg_stat_activity` |
| KI-02 | P0 | `placeme_app` NOLOGIN/unused; blanket grants; no default privileges | **RESOLVED** (corrected 2026-12-06) | Provisioning script + migration 0004; `test_runtime_privilege_matrix`. *Correction:* the 0004 function default-privilege revoke was ineffective (schema-scoped); fixed by the global form in `0005` (`test_new_owner_function_is_not_executable_by_runtime_role`) |
| KI-03 | P1 | Open self-registration into any college | **RESOLVED (disabled by default)** | ADR-0013; `test_registration.py`. Onboarding flow still missing |
| KI-04 | P1 | Multi-role membership lookup → 500 | **RESOLVED** | ADR-0012; `test_multi_role.py` |
| KI-05 | P1 | `POST /students` unvalidated; integrity errors → 500; commit in repository | **RESOLVED** | `test_student_integrity.py` (incl. forced-race rollback test) |
| KI-06 | P1 | No audit log | **RESOLVED (foundation)** | ADR-0014; `test_audit.py`. No query API/UI yet |
| KI-07 | P1 | Role workspaces are placeholders | OPEN | Phases 02–07 |
| KI-08 | P1 | No evidence/competency/JD/gap/learning/assessment/placement/AI implementation | OPEN | Phases 02–08 |
| KI-09 | P2 | Docs described a far larger system than the code | RESOLVED (Phase 00) | — |
| KI-10 | P2 | Small test surface; tests did not run as runtime role | **RESOLVED** | 75 backend tests run with runtime credentials |
| KI-11 | P2 | Documented test command polluted the dev DB | **RESOLVED** | `conftest.py` refuses live runs against protected DB names (verified) |
| KI-12 | P2 | `GET /tenants` public with UUIDs | **MITIGATED** | Returns slug + name only; list itself remains public for the sign-in form |
| KI-13 | P2 | No login rate limiting/lockout; no security headers | **PARTIAL (mitigated 2026-12-06)** | In-process per-IP/per-email failed-login limiter (ADR-0015, tests in `test_phase01_remediation.py`); limits in KI-30; security headers still missing |
| KI-14 | P2 | Frontend: no 401 retry; tenant switch mis-navigated; errors unhandled | **RESOLVED** | `api-client.test.ts`, `App.test.tsx` |
| KI-15 | P2 | Build contexts lack `.dockerignore`; prod compose incomplete | OPEN (partly mitigated) | No container receives the whole `.env` (Postgres too, since the remediation); prod overlay keeps migrator isolation and publishes only port 80; `.dockerignore`/TLS/secret management deferred |
| KI-16 | P3 | `vite` not a direct devDependency | OPEN | Deferred: dependency changes were out of scope |
| KI-17 | P3 | `PROJECT_HISTORY.md` has non-portable teammate links | OPEN (by design) | Append-only history |
| KI-18 | P2 | No refresh-token reuse detection | OPEN (deferred) | ADR-0003 update |
| KI-19 | P3 | `/auth/me` hardcoded `is_active` and echoed JWT role; commits inside repositories | **RESOLVED** | `get_session_state`; repositories no longer commit |
| KI-20 | P3 | Unused `DashboardPage.tsx` | OPEN | Out of scope |
| KI-21 | P2 | CI connected as superuser | **RESOLVED in workflow (UNVERIFIED run)** | `ci-backend.yml` provisions roles; not executed yet |
| KI-22 | P2 | *New:* no in-product account onboarding while registration is disabled | OPEN | Dev seed is the only account source; needed before real users |
| KI-23 | P2 | the backend container held the migrator credential (for `docker compose exec backend alembic …`) | **RESOLVED 2026-12-06** | One-shot `migrate` service (profile `tools`) is the only holder; verified by inspecting env names in the running containers; prod overlay preserves it |
| KI-24 | **P1** (conditional) | runtime role can set its own RLS GUCs. **Precondition:** arbitrary SQL execution as the shared runtime role `placeme_app`, or compromise of the API process. *Corrected 2026-12-06 after the second independent review:* with a forged `app.current_user_id`/`app.current_tenant_id` such SQL can (a) insert a `refresh_sessions` row for **another user** with a token it chose, then call `POST /api/v1/auth/refresh` with that token and obtain an authenticated session **as that user — including a T&P Admin (account takeover)**; (b) create users, student memberships and student profiles **in other tenants**. The review reproduced this on a disposable database | OPEN — **residual security limitation; production hardening (KI-32)**. Not harmless, not resolved | RLS defends against unscoped queries, not arbitrary SQL (ADR-0005 update, EC-TEN-9). The independent reviewer found **no SQL-injection surface** in the inspected code (all SQL parameterised/ORM). Mitigations: parameterised SQL only; pool reset prevents *residual* context leaking between requests; runtime membership inserts student-only (`0005`, so a *new* privileged membership cannot be created — but an *existing* privileged account can be taken over via (a)); no migrator/admin credential in the API. Fix tracked as KI-32 |
| KI-25 | P2 | unauthenticated audit events (failed login, rejected registration) were unbounded | **RESOLVED for registration; MITIGATED for login** (2026-12-06) | Rejected registrations → application log only (40 requests → 0 rows, tested; 25 live probes → 0 rows); failed-login rows bounded by the in-process limiter (KI-30) |
| KI-26 | **P1** | local `.env` used the **published** `.env.example` values for the PostgreSQL superuser password and `JWT_SECRET`; port 5432 published on all interfaces (review confirmed superuser login with the published password) | **RESOLVED 2026-12-06** | Admin password changed in PostgreSQL (SCRAM verifier, plaintext never sent), new `JWT_SECRET`, all dev ports on `127.0.0.1`, `.env.example` placeholders now invalid and refused by code. New credential works, old rejected; forged-token check → 401. Runtime/migrator passwords were unique, never in Git, and not rotated (data is synthetic; see remediation report §4) |
| KI-27 | P3 | *New (review):* `audit_logs` is append-only only against the runtime role; `placeme_owner` can disable triggers/RLS or drop the table, a superuser bypasses everything | OPEN (deferred) | Claims corrected (ADR-0014 update, EC-AUD-2). Remedy: WORM sink or hash-chain with external anchoring |
| KI-28 | **P2** (conditional) | *Review T9, corrected 2026-12-06 after the second independent review:* arbitrary SQL as `placeme_app` can **enumerate every user's email address and Argon2id password hash** without knowing any email: it forges tenant/user context and uses the runtime role's ordinary `SELECT` grants under RLS (`tenants` → `tenant_memberships` → `users`), not the credential function. The reviewer retrieved **all 1,067 user hashes** in the disposable test database. **Precondition:** arbitrary SQL as the shared runtime role or compromise of the API process | OPEN — **residual security limitation (architectural)**; not resolved | What *is* true: `auth_lookup_user_credentials` is restricted to its intended callers (EXECUTE only `placeme_owner` + `placeme_app`, exact match, `search_path` pinned; tests); the API and frontend never return password hashes in normal responses, and hashes did not appear in logs on tested paths (`hide_parameters=True`; PostgreSQL's own error text can still quote an offending value). The reviewer found no SQL-injection surface in the inspected code. Closing it needs a credential-verification path the runtime role cannot reach (separate role/service) — deferred, not attempted in Phase 01 (Argon2id offline cracking cost is the remaining protection) |
| KI-29 | P2 | *New (review):* seed script fell back to the published password `PlaceMeDemo!2026` | **RESOLVED 2026-12-06** | `DEMO_SEED_PASSWORD` required and validated; dev demo accounts reset to a local value (`--reset-passwords`); published password rejected live |
| KI-30 | P3 | *New:* login limiter is in-process: not shared across workers/instances, reset on restart, keyed on the direct peer address (shared behind proxies), per-email lockout can be abused for short denial of service | OPEN (accepted interim, ADR-0015) | Production needs a shared store or proxy-level limiting and trusted forwarded headers |
| KI-31 | P3 | *New:* before the remediation a malformed or oversized `X-Request-ID` was echoed and stored; pooled connections could carry a session-level RLS context; owner-engine connections lost `SET ROLE` after a rollback | **RESOLVED 2026-12-06** | Request-ID validation; pool check-in reset; committed `SET ROLE` — each with regression tests |
| KI-32 | P1 (before production) | *New (second review, production hardening for KI-24):* `placeme_app` holds direct `INSERT`/`UPDATE` on `refresh_sessions` (and `INSERT` on `users`), so forged-context SQL can mint sessions for any user | OPEN — **tracked production-hardening item; not implemented in Phase 01** | Planned remedy: create/rotate/revoke refresh sessions only through narrow `SECURITY DEFINER` functions owned by `placeme_owner` (which verify the caller's credential/current session before issuing), then revoke the runtime role's direct `INSERT` (and broad `UPDATE`) on `refresh_sessions`; review direct `INSERT` on `users`/`student_profiles` the same way. Needs an ADR + migration + tests |
