# Phase 01 — Foundation Hardening, Database Security and Tenant Integrity — Completion Report

> Template: [TEMPLATES/PHASE_COMPLETION_TEMPLATE.md](../TEMPLATES/PHASE_COMPLETION_TEMPLATE.md) · History: [PROJECT_HISTORY.md](../PROJECT_HISTORY.md) ("Phase 01") · **Stopped for human review. Phase 01 is uncommitted on `mehul`. Phase 02 has not been started.**

> **Correction notice (2026-12-06).** An independent adversarial review found defects in this phase. They were fixed in the **Phase 01 security remediation** — see [PHASE_01_REMEDIATION.md](PHASE_01_REMEDIATION.md). Statements below that the review disproved are marked *[corrected]*; the rest of this report is kept as the record of 2026-12-05. The phase status is now **"remediation implemented — pending independent re-review and approval"**, not DONE.

## 1. Phase ID and title
Phase 01 — Foundation hardening, database security and tenant integrity.

## 2. Objective
Make the existing foundation genuinely secure, tenant-isolated and auditable: a non-superuser runtime role with PostgreSQL RLS actually enforced, safe multi-role membership, controlled registration, student-profile integrity and an append-only audit foundation.

## 3. Baseline Git commit
- Start: branch `main` at `f001d06` with uncommitted Phase 00 docs (verified with `git status --short --branch`, `git branch --list`, `git branch -r`, `git log -1`). No local or remote `mehul` existed.
- Created the permanent branch: `git switch -c mehul` (Phase 00 changes carried over, nothing stashed or reset).
- Phase 00 committed as **`af04625`** ("docs: establish PlaceME project governance baseline", 25 files, staged explicitly) and pushed: `git push -u origin mehul` → `* [new branch] mehul -> mehul`; `origin/mehul` = `af04625`.
- Phase 01 developed on `mehul` on top of `af04625`; **not committed, not pushed**.

## 4. Scope
- **In:** work packages A–G of the Phase 01 instruction, tests, migrations, Compose/CI/env template changes, documentation.
- **Out (not done):** evidence, competency, GitHub, JD, gap, learning, AI/ML, assessments, drives, T&P/recruiter portals, Kubernetes, invitation portal, rate limiting, password reset, email verification, refresh-reuse detection, production security headers, dependency changes.

## 5. Acceptance criteria (Part 17)

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | App no longer uses a superuser account | **PASS** | `pg_stat_activity`: API = `placeme_app` / `placeme-api`; backend container has no admin password |
| 2 | Runtime role NOSUPERUSER, NOBYPASSRLS | **PASS** | `pg_roles` on dev DB: `placeme_app` super=f, bypassrls=f, login=t, inherit=f; `test_role_attributes` |
| 3 | Runtime role owns no RLS-protected tables | **PASS** | all tables owned by `placeme_owner`; `test_runtime_role_memberships_and_ownership` |
| 4 | RLS restricts tenant records on real application connections | **PASS** | §12 SQL evidence (password login as `placeme_app`); `test_rls_runtime.py` |
| 5 | Cross-tenant access tests pass | **PASS** | 12 runtime RLS tests + API cross-tenant tests |
| 6 | No ambiguous multi-role query failures | **PASS** | `test_multi_role.py` (10) |
| 7 | Active role selection DB-verified | **PASS** | revocation/invalid-role/header tests; `/me` from DB |
| 8 | Public registration disabled by default | **PASS** | `test_registration.py`; live `POST /register` → 403 |
| 9 | Student-profile ownership/validation corrected | **PASS** | `test_student_integrity.py` (8) |
| 10 | Audit foundation with append-only app permissions | **PASS** | `test_audit.py` (8); runtime grant INSERT only |
| 11 | Existing authentication keeps working | **PASS** | regression scenario + live demo logins |
| 12 | Demonstration data preserved | **PASS** | before: 2 tenants / 6 users / 6 memberships / 2 profiles → after: same + 1 multi-role user (2 memberships); backup taken |
| 13 | All relevant automated tests pass | **PASS** | backend 75/75 (disposable DB), frontend 11/11 |
| 14 | Lint, format, typecheck, build pass | **PASS** | ruff, ESLint (0 errors), tsc, vite build *[corrected 2026-12-06: the `tsc --noEmit` used here checked 0 files; the real check is `npm run typecheck` = `tsc -b`, first run clean in the Phase 01 final corrections]* |
| 15 | Documentation updated and consistent | **PASS** | §19; link/path validation |
| 16 | Diff contains only intended changes, no secrets | **PASS** | §19 secret scan; `.env` untracked |
| 17 | All work on `mehul` | **PASS** | `git branch --show-current` = `mehul` |

## 6. Implementation summary
- **A. Roles:** idempotent `scripts/db/provision_roles.sql` + `.sh` (run as the admin) create `placeme_owner` / `placeme_migrator` / `placeme_app`, set passwords from env without echoing, transfer object ownership, and assert attributes on every run. `alembic/env.py` requires `MIGRATION_DATABASE_URL` and `SET ROLE placeme_owner`. `core/database.py` adds a connection guard that refuses any login role that is or can become a superuser/BYPASSRLS role, plus `application_name`. The backend and frontend containers no longer use `env_file`. (ADR-0006)
- **B. RLS:** migration `0004` replaces blanket grants with a least-privilege matrix, splits membership policies (writes require tenant context), adds self-only RLS to `users`, owner-only RLS to `refresh_sessions`, two narrow `SECURITY DEFINER` pre-auth lookups, and default privileges. Repositories no longer set RLS context implicitly. (ADR-0011)
- **C. Multi-role:** collection lookups; `refresh_sessions.active_role`; per-request DB verification; 409 role selection; login/switch accept `role`; `X-Active-Role` selector; frontend `/select-role`, college + role switchers that navigate correctly and show errors; 401 refresh-and-retry. (ADR-0012)
- **D. Registration:** `ALLOW_PUBLIC_REGISTRATION=false` default → 403 + audit *[corrected: since the remediation the rejection is logged, not audited — anonymous requests could grow `audit_logs` at will]*; `/tenants` returns slug + name only; frontend hides sign-up (`VITE_ENABLE_SELF_REGISTRATION`). (ADR-0013)
- **E. Students:** create validates the target's active student membership in the verified tenant (404 conceals other tenants), 400 for missing student role, 409 for duplicate profile/roll, IntegrityError mapped after rollback; repository no longer commits.
- **F. Audit:** `audit_logs` + `modules/audit` (writer + sanitiser), 8 event types, INSERT-only runtime grant, FORCE RLS scope/actor policy, append-only triggers *[corrected: "immutability" overstated — append-only against the runtime role only; owner/superuser can bypass]*. (ADR-0014)
- **G. Auth corrections:** `/me` uses DB `is_active` and DB-verified role; unknown-email timing equalised; failed logins audited; seed runs as migrator→owner and adds a multi-role demo account.

## 7. Files added, modified or deleted

**Added (20):** `backend/alembic/versions/0004_role_separation_rls_audit.py`, `backend/app/modules/audit/{__init__,models,service}.py`, `backend/tests/{test_audit,test_db_roles,test_multi_role,test_registration,test_rls_runtime,test_student_integrity}.py`, `scripts/db/provision_roles.{sh,sql}`, `frontend/src/lib/{config.ts,api-client.test.ts}`, `frontend/src/pages/SelectRolePage.tsx`, `docs/decisions/ADR-0011…0014`, this report.

**Modified (backend 15):** `alembic/env.py`, `app/core/{config,database,exceptions}.py`, `app/modules/identity/{dependencies,models,repository,router,schemas,service}.py`, `app/modules/students/{repository,service}.py`, `app/scripts/seed_demo.py`, `tests/{conftest,test_auth_tenancy}.py`.
**Modified (frontend 9):** `App.tsx`, `App.test.tsx`, `components/layout/AppShell.tsx`, `features/auth/{AuthContext,ProtectedRoute}.tsx`, `lib/api-client.ts`, `pages/{Login,Register,Unauthorized}Page.tsx`.
**Modified (infra 3):** `docker-compose.yml`, `.env.example`, `.github/workflows/ci-backend.yml`.
**Modified (docs 17):** `README.md`, `CLAUDE.md`, `docs/{PROJECT_CONTEXT,PROJECT_HISTORY,IMPLEMENTATION_STATUS,PHASE_PLAN,DECISIONS,ENGINEERING_CONTRACTS,ARCHITECTURE,DATABASE_SCHEMA,API_CONTRACT,DEVELOPMENT_GUIDE,TESTING_STRATEGY}.md`, `docs/decisions/ADR-0003…0006`.
**Deleted:** none. **Not in Git (local only):** `.env` (extended in place; backup taken), backups under `~/placeme-backups/`.

## 8. Database changes and migration IDs
- **`0004_role_separation_rls_audit`** (down: `0003_rls_app_role`): `refresh_sessions.active_role` + CHECK; `audit_logs` table, 3 indexes, trigger function + 2 triggers, FORCE RLS + 2 policies; membership policy split (3 policies); RLS + 3 policies on `users`; RLS + 1 policy on `refresh_sessions`; 2 SECURITY DEFINER functions; runtime grant matrix; default privileges *[corrected: the schema-scoped function default-privilege revoke had no effect; fixed by `0005`]*. Preconditions enforced in SQL (roles exist, runs as `placeme_owner`, all tables owned by `placeme_owner`).
- **Roles** (outside Alembic, via provisioning): `placeme_owner`, `placeme_migrator`, `placeme_app` (LOGIN).
- **Dev database:** provisioned, migrated `0003 → 0004`, seeded (1 user + 2 memberships added).

## 9. API contract changes
See [API_CONTRACT.md §0](../API_CONTRACT.md). Added `role` to login/switch requests; `available_roles` + `role_selection_required` in `AuthSessionOut`; `X-Active-Role` selector; new error codes (`AUTH_REGISTRATION_DISABLED`, `AUTH_ROLE_FORBIDDEN`, `AUTH_ROLE_SELECTION_REQUIRED`, `INVALID_ROLE_HEADER`, `AUTH_REGISTRATION_CONFLICT`, `STUDENT_USER_NOT_FOUND`, `STUDENT_MEMBERSHIP_REQUIRED`, `STUDENT_ROLL_NUMBER_EXISTS`, `STUDENT_PROFILE_CONFLICT`); problem responses may carry extension members. **Breaking:** `GET /tenants` drops `id`. **Behavioural:** register → 403 by default; multi-role users → 409 until a role is chosen. Live OpenAPI still lists 13 operations.

## 10. Architecture decisions and pivots
ADR-0011 (table classification, pre-auth definer functions), ADR-0012 (multi-role active role), ADR-0013 (registration disabled), ADR-0014 (audit log); ADR-0006 implemented; ADR-0003/0004/0005 updated. Process decision: single long-lived branch `mehul`, one commit per phase. **Pivot inside the phase:** `users` and `refresh_sessions` received RLS (beyond the minimum), which required SECURITY DEFINER lookups for login/refresh. `DELETE`/`UPDATE` grants not needed today were withheld (they will be granted by the phase that needs them).

## 11. Automated tests and exact results (2026-12-05, branch `mehul`, uncommitted Phase 01)

| Command | Result |
|---|---|
| `ruff check --no-cache .` / `ruff format --no-cache --check .` (backend container) | All checks passed / 46 files already formatted |
| Disposable DB: `provision_roles.sh` → `alembic upgrade head` (as `placeme_migrator`) | 0001→0004 applied; tables owned by `placeme_owner` |
| `alembic downgrade 0003_rls_app_role` → `alembic upgrade head`; `alembic heads`; `alembic check` | clean round trip; single head; "No new upgrade operations detected" |
| `provision_roles.sh` re-run (idempotency) | success, attributes unchanged |
| `pytest -v -p no:cacheprovider` with runtime + migrator + admin URLs, `RUN_LIVE_DB_TESTS=1` | **75 passed**, 0 failed, 0 skipped (4.3 s) |
| `pytest` without live DB | 15 passed, 60 skipped |
| Protected-DB guard: live run with `…/placeme` URL (unreachable host) | session aborted: "Refusing to run live-DB tests: DATABASE_URL targets protected database 'placeme'" |
| `npx eslint . --no-cache` | 0 errors, 5 warnings (`react-refresh/only-export-components`) |
| `npx tsc --noEmit` | clean *[corrected: checked 0 files — not a meaningful check; see PHASE_01_REMEDIATION §11]* |
| `npx vitest run` | **11 passed** (2 files) |
| `npx vite build --outDir /tmp/p01-dist --emptyOutDir` | built (234.85 kB JS) |
| `docker compose config -q`; dev+prod `config -q` | valid |

During development two test-design errors were found and fixed (an owner UPDATE expectation that ignored the SELECT-only RLS policy; a `Row.t` attribute clash). One run was refused by the session's safety classifier (a live test pointed at the dev DB); it was replaced by the unreachable-host guard check above.

## 12. Manual verification (live dev stack)

- **Backup:** `~/placeme-backups/placeme_pre_phase01_20261205T153219Z.dump` (19,216 bytes, `pg_restore --list` shows data for all 6 tables), `placeme_roles_pre_phase01_20261205T153219Z.sql`, `env_pre_phase01_20261205T155226Z` — directory mode 700, files mode 600.
- **Roles (dev DB, after provisioning):** `placeme_app` login=t super=f bypassrls=f inherit=f; `placeme_migrator` login=t super=f bypassrls=f inherit=f; `placeme_owner` login=f super=f bypassrls=f.
- **Runtime identity:** `pg_stat_activity` → `placeme_app | placeme-api | 172.19.0.3` (the backend container); no `placeme` (admin) connections from the API.
- **RLS on the dev DB, password login as `placeme_app` (no SET ROLE):** connected as `placeme_app` (super=f, bypassrls=f); no context → profiles 0, memberships 0, users 0; context = `northbridge-tech` → 1 Northbridge profile visible, **0 Southgate rows**; inserting a Southgate profile under Northbridge context → `ERROR: new row violates row-level security policy for table "student_profiles"`; `SELECT FROM audit_logs` → `permission denied`; `UPDATE student_profiles` → `permission denied`.
- **HTTP (demo accounts):** `/health/ready` 200 ready; `GET /tenants` keys `[name, slug]`; `POST /register` 403 `AUTH_REGISTRATION_DISABLED`; student login → role student, `/students/me` 200, `/students` 403; T&P login → list contains only Northbridge; multi-role login → `active_role null`, `role_selection_required true`, `/students` 409 with `available_roles [assessor, tnp_admin]`; select assessor → POST `/students` 403; select tnp_admin → unknown user 404 `STUDENT_USER_NOT_FOUND`; select student → 403 `AUTH_ROLE_FORBIDDEN`; logout 204; OpenAPI 13 operations; `/docs` 200; frontend proxy 200.
- **Audit rows from that run:** `auth.context.switched` 2, `auth.login.succeeded` 3, `auth.logout` 1, `auth.registration.rejected` 1; none contain password/token keys.
- **Containers:** backend/frontend recreated with `--no-deps`; Postgres container never restarted; volume `placeme_postgres_data` intact.

## 13. Security review
- RLS is now a real boundary; a privileged `DATABASE_URL` is refused at connect time (fail closed).
- Admin password removed from the API and frontend containers. The backend container still holds the **migrator** credential so `docker compose exec backend alembic …` works (KI-23; production should use a separate migration job). *[corrected: resolved in the remediation — only the one-shot `migrate` service has it.]*
- Pre-auth definer functions are minimal, `search_path`-pinned and EXECUTE-restricted; they still return a password hash for a known email (needed for verification).
- GUC-based RLS context can be forged by SQL injection running as `placeme_app` (KI-24); all queries are parameterised.
- No rate limiting: failed logins/rejected registrations write audit rows without bound (KI-13/KI-25). *[remediation: registrations logged instead; in-process login limiter added.]*
- *[added by the remediation]* Pooled connections could carry a **session-level** RLS value into the next request (the context tests covered only transaction-local values); the owner engine lost `SET ROLE` after a rollback; caller-supplied `X-Request-ID` values were stored unvalidated; runtime inserts could create privileged memberships under a forged context. All fixed with regression tests.
- No secrets in Git: `.env` untracked; `.env.example` and docs contain placeholders only; CI contains CI-only throwaway values (as before).
- **Finding (KI-26, P1, pre-existing):** the final secret scan showed the local `.env` still uses the *published* `.env.example` placeholder values for the PostgreSQL administrator password and `JWT_SECRET` (they match removed/context lines of `.env.example` in the diff — nothing new was leaked). The administrator is a superuser reachable on host port 5432. Not rotated in Phase 01 because the owner instructed that existing secrets be preserved; rotation is recommended before any shared-network use. *[corrected: rotated on 2026-12-06 in the remediation, and ports bound to loopback.]*

## 14. Known issues
New: **KI-26 (P1, owner action: rotate placeholder admin password and `JWT_SECRET`)**, KI-22 (no onboarding path while registration is off), KI-23 (migrator credential in backend container), KI-24 (GUC forgery under SQL injection), KI-25 (unbounded unauthenticated audit writes). Still open: KI-07, KI-08, KI-13, KI-15, KI-16, KI-17, KI-18, KI-20. CI run of the new workflow: UNVERIFIED. Full register: [IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md#known-issues-register).

## 15. Deferred work
Rate limiting/lockout, security headers, refresh-reuse detection, password reset, email verification, invitation/onboarding flow, audit query API/UI, tenant-scoped member directory, build-context `.dockerignore`, `vite` direct dependency, production migration job and secret management, Docker CI job. Product features remain in Phases 02–08.

## 16. Rollback and migration notes
Procedure: [DEVELOPMENT_GUIDE.md §0.3–0.4](../DEVELOPMENT_GUIDE.md). Summary: restore the pre-Phase-01 `.env` from the backup and revert the code; `alembic downgrade 0003_rls_app_role` (as migrator) restores the old grants/policies but **drops `audit_logs` with its records**; full restore with `pg_restore --clean --if-exists` from the dump. Other developers' existing environments must run the §0.3 upgrade (their volumes keep the old superuser-only setup until provisioned).

## 17. Updated implementation status
KI-01, 02, 03, 04, 05, 06, 10, 11, 14, 19 → resolved; KI-12 mitigated; KI-21 resolved in workflow (unverified). Matrix rows changed: Database roles → DONE, Multi-tenancy & RLS → DONE, Multiple roles → DONE, Audit → PARTIAL (foundation), Auth UI → DONE, Testing → PARTIAL (75 + 11). See [IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md).

## 18. Next-phase dependencies
Before Phase 02: human review and commit/push of Phase 01; ADR for competency state transitions; decision on a tenant-scoped member directory; decision on design-role name mapping; plan for onboarding real students (KI-22). Verify the updated CI workflow on GitHub when a PR to `main` is eventually opened.

## 19. Completion status and verification date
**Status: DONE** — all 17 Part-17 criteria verified on 2026-12-05 (see §5). *[corrected: superseded by the independent review — status is now "remediation implemented — pending independent re-review and approval"; see [PHASE_01_REMEDIATION.md](PHASE_01_REMEDIATION.md).]* Documentation validated (links, paths, Markdown, secret scan, `git diff --check`) — results recorded in the chat completion report. **Stopped for human review; not committed or pushed; Phase 02 not started.**
