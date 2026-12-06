# PlaceME — Project History & Implementation Log

> **Purpose:** Living engineering log giving any new developer (or AI assistant) immediate context on what has been built, key architectural decisions, database migrations, API endpoints, and known conventions.  
> **Maintenance Rule:** Append a new section at the top of **Chronological Implementation Log** (newest first, or keep ordered by Phase/Milestone) whenever a feature, migration, or infrastructure change is merged.

> **Phase 00 note (2026-12-05) — read before relying on this file:** The text below is the teammate's original log and is **preserved unchanged**. Several of its claims were found to be over-stated (e.g. "Phase 2 Complete", RLS "enforcement"). They are **not edited**; see the appended **Phase 00 Governance Records and Correction Records** at the end of this file (C-01 …). From Phase 00 onward new entries are **appended at the end** (the "top / newest first" maintenance rule above is superseded for new entries). For the current, verified state use [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) and [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md).

---

## Current Project Snapshot

- **Current Stage:** Phase 2 Complete (Foundation + Authentication + Multi-Tenancy + PostgreSQL RLS).
- **Next Planned Milestone:** Student Profiles & Skill Taxonomy (`M2`) / Evidence Verification (`M3`).
- **Implemented Backend Modules:**
  - `app/core`: Pydantic `Settings`, async SQLAlchemy 2.x engine/session, RFC 7807 `AppError` handlers, structured JSON logging with `X-Request-ID`, Argon2id hashing + PyJWT + password policy (`security.py`).
  - `app/api/health.py`: `GET /health/live`, `GET /health/ready` (live PostgreSQL `SELECT 1` check).
  - `app/modules/identity`: `Tenant`, `User`, `TenantMembership`, `RefreshSession`, HttpOnly cookie auth + double-submit CSRF, RBAC (`student`, `tnp_admin`, `recruiter`, `assessor`, `university_admin`), tenant switching, and PostgreSQL RLS context setters.
  - `app/modules/students`: Minimal tenant-scoped `StudentProfile` CRUD/read endpoints enforcing RBAC and cross-tenant isolation.
  - `app/scripts/seed_demo.py`: Repeatable local seed script for demo colleges and all 5 roles.
- **Database Migrations Applied (`backend/alembic/versions/`):**
  - `0001_initial_baseline` — Empty baseline initializing `alembic_version`.
  - `0002_identity_and_tenant_rls` — Creates `tenants`, `users`, `tenant_memberships`, `refresh_sessions`, `student_profiles`, and enables `FORCE ROW LEVEL SECURITY` policies on `tenant_memberships` and `student_profiles`.
  - `0003_rls_app_role` — Creates non-superuser `placeme_app` role with table privileges for RLS verification/enforcement.
- **Implemented Frontend Routes (`frontend/src/`):**
  - `/login`, `/register`, `/unauthorized`, `/status`
  - Role-protected workspace shells: `/student`, `/tnp`, `/recruiter`, `/assessor`, `/university-admin`
  - Reusable `api-client.ts` (HttpOnly cookies + `X-CSRF-Token` header, zero `localStorage` tokens), `AuthContext.tsx`, `ProtectedRoute.tsx`, `BackendStatusBadge.tsx`, `AppShell.tsx`.

---

## Chronological Implementation Log

### 2026-12-05 — CI & Git Tracking Fixes
- **Issue 1 (Backend CI):** Added `JWT_SECRET` to `env:` in [.github/workflows/ci-backend.yml](file:///Users/apurvmadaye/Documents/PlaceMe/.github/workflows/ci-backend.yml) so `alembic upgrade head` can initialize `Settings`.
- **Issue 2 (Frontend CI):** Anchored `/lib/` and `/lib64/` in [.gitignore](file:///Users/apurvmadaye/Documents/PlaceMe/.gitignore) so `frontend/src/lib/api-client.ts` and `frontend/src/lib/utils.ts` are tracked by Git instead of being ignored by the Python `lib/` rule.

### 2026-12-05 — Phase 2: Authentication & Multi-Tenancy
- **Backend Auth & Sessions:**
  - Added `pwdlib[argon2]`, `pyjwt`, and `email-validator` to [backend/pyproject.toml](file:///Users/apurvmadaye/Documents/PlaceMe/backend/pyproject.toml) and updated `backend/uv.lock`.
  - Implemented Argon2id password hashing, password strength validation (`>= 8` chars, upper, lower, digit), short-lived JWT access cookies (`placeme_access`), rotating opaque refresh sessions (`placeme_refresh` backed by `refresh_sessions`), and double-submit CSRF (`placeme_csrf` + `X-CSRF-Token`) in [security.py](file:///Users/apurvmadaye/Documents/PlaceMe/backend/app/core/security.py) and [dependencies.py](file:///Users/apurvmadaye/Documents/PlaceMe/backend/app/modules/identity/dependencies.py).
  - Implemented endpoints in [identity/router.py](file:///Users/apurvmadaye/Documents/PlaceMe/backend/app/modules/identity/router.py): `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/refresh`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`, `POST /api/v1/auth/switch-tenant`, and `GET /api/v1/tenants`.
- **RBAC & Multi-Tenancy:**
  - Supported 5 roles: `student`, `tnp_admin`, `recruiter`, `assessor`, `university_admin`.
  - Added `get_tenant_context` and `require_roles(...)` dependencies, binding `app.current_user_id` and `app.current_tenant_id` per transaction.
  - Added `0002_identity_and_tenant_rls.py` and `0003_rls_app_role.py` migrations enabling `FORCE ROW LEVEL SECURITY` on `tenant_memberships` and `student_profiles`.
  - Added minimal tenant-scoped `students` endpoints (`GET /api/v1/students/me`, `GET /api/v1/students`, `POST /api/v1/students`, `GET /api/v1/students/{student_id}`) in [students/router.py](file:///Users/apurvmadaye/Documents/PlaceMe/backend/app/modules/students/router.py).
  - Created repeatable demo seed script [seed_demo.py](file:///Users/apurvmadaye/Documents/PlaceMe/backend/app/scripts/seed_demo.py) (documented in [DEVELOPMENT_GUIDE.md](file:///Users/apurvmadaye/Documents/PlaceMe/docs/DEVELOPMENT_GUIDE.md)).
- **Frontend Auth & Routing:**
  - Implemented `AuthProvider`, `ProtectedRoute`, `LoginPage`, `RegisterPage`, `RoleDashboardPage`, `UnauthorizedPage`, and logout/tenant-switcher controls in `AppShell`.
- **Verification:**
  - Backend: `ruff check`, `ruff format --check`, and `pytest` (15/15 passed against live PostgreSQL 16 + RLS).
  - Frontend: `eslint`, `tsc --noEmit`, `vitest` (4/4 passed), and `vite build` passed.

### 2026-12-05 — Phase 1: Foundation & Runnable Scaffold
- **Infrastructure & Tooling:**
  - Created [docker-compose.yml](file:///Users/apurvmadaye/Documents/PlaceMe/docker-compose.yml) (`postgres:16-alpine` with `postgres_data` volume, `backend`, `frontend`), [docker-compose.prod.yml](file:///Users/apurvmadaye/Documents/PlaceMe/docker-compose.prod.yml) (hides DB/backend ports behind Nginx), [.env.example](file:///Users/apurvmadaye/Documents/PlaceMe/.env.example), [.dockerignore](file:///Users/apurvmadaye/Documents/PlaceMe/.dockerignore), [smoke_check.sh](file:///Users/apurvmadaye/Documents/PlaceMe/scripts/smoke_check.sh), and GitHub Actions workflows ([ci-backend.yml](file:///Users/apurvmadaye/Documents/PlaceMe/.github/workflows/ci-backend.yml), [ci-frontend.yml](file:///Users/apurvmadaye/Documents/PlaceMe/.github/workflows/ci-frontend.yml)).
  - Locked dependencies via `backend/uv.lock` (Python 3.12) and `frontend/package-lock.json` (Node 22).
- **Backend Core:**
  - Built FastAPI app factory, Pydantic `Settings`, async SQLAlchemy 2.x + Alembic setup (`0001_initial_baseline`), structured JSON logging, RFC 7807 error handlers, CORS, and `/health/live` + `/health/ready`.
- **Frontend Core:**
  - Configured React 18, TypeScript, Vite (with `/api` and `/health` proxy), Tailwind CSS, `shadcn/ui` (`Button`, `Card`, `Badge`), React Router, `api-client.ts`, `AppShell`, `BackendStatusBadge`, and `SystemStatusPage`.

### 2026-12-05 — Phase 0: Architecture & Design Blueprint
- Created foundational architecture documentation:
  - [ARCHITECTURE.md](file:///Users/apurvmadaye/Documents/PlaceMe/docs/ARCHITECTURE.md)
  - [DATABASE_SCHEMA.md](file:///Users/apurvmadaye/Documents/PlaceMe/docs/DATABASE_SCHEMA.md)
  - [API_CONTRACT.md](file:///Users/apurvmadaye/Documents/PlaceMe/docs/API_CONTRACT.md)
  - [DEVELOPMENT_GUIDE.md](file:///Users/apurvmadaye/Documents/PlaceMe/docs/DEVELOPMENT_GUIDE.md)

---

## Template for Future Updates

Copy and prepend this block when completing a new feature or milestone:

```markdown
### YYYY-MM-DD — <Phase / Milestone / Feature Name>
- **Summary:** <1-2 sentences describing what was added or changed>
- **Backend Changes:** <Modules, endpoints, migrations (`000X_...`), services>
- **Frontend Changes:** <Pages, routes, components, API client updates>
- **Verification:** <Tests/linters/builds run and results>
```

---

# Phase 00 Governance Records and Correction Records
> **Appended 2026-12-05 (Phase 00).** Everything above this line is the teammate's original, unedited log (apart from the single labelled note near the top). Entries below are **append-only**; add new ones at the end.

## History conventions (effective Phase 00)

- Records are appended chronologically at the **end** of this file. The older instruction to prepend/"newest first" and the "Template for Future Updates" block above are **superseded** for new entries by [TEMPLATES/PHASE_COMPLETION_TEMPLATE.md](TEMPLATES/PHASE_COMPLETION_TEMPLATE.md) and the fields listed under each phase entry below. The old text is kept for history.
- Corrections are made by appending a **Correction Record** (what was stated · what the code showed · why corrected · which phase addressed/will address it). Earlier text is never silently edited.
- Three phase-labelling schemes exist: legacy `Phase 0/1/2` (above), legacy `M0–M8` (`ARCHITECTURE.md §10`) and the plan of record `Phase 00–08` ([PHASE_PLAN.md](PHASE_PLAN.md)). Mapping is in `PHASE_PLAN.md`.

## Verified project chronology (reconstructed in Phase 00)

All times are the `git log` author dates (+05:30). Sources: `git log`, file inspection, and the project owner's account where marked.

| When | Event | Evidence |
|---|---|---|
| 2026-12-05 (before 18:37) | The teammate developed the project locally. Granular pre-push history is **not recoverable** from Git (squashed/never committed); the teammate's log links point to their local checkout path. | `PROJECT_HISTORY.md` links; `git log` has only 4 commits |
| 2026-12-05 18:37 | `2bf9897` **Initial commit** — repository created on GitHub (`origin` = GitHub repo of the teammate's account; author handle `apuuuurv`). | `git log` |
| 2026-12-05 19:24 | `1440aaa` **Initial deployment** — the **entire** implementation lands in one commit: Docker/Compose (dev + prod override), `.env.example`, CI workflows, FastAPI backend (core, health, `identity`, `students`, seed script, 3 Alembic migrations, tests), `README.md`. | `git show --stat 1440aaa` |
| 2026-12-05 19:34 | `478ea00` **Clean push** — adds `frontend/src/lib/api-client.ts` and `utils.ts` (previously excluded by a `.gitignore` `lib/` rule), anchors `/lib/` in `.gitignore`, adds `JWT_SECRET` to backend CI env. | `git show --stat 478ea00`; teammate's log entry "CI & Git Tracking Fixes" |
| 2026-12-05 19:40 | `f001d06` **project implementation history** — adds `docs/PROJECT_HISTORY.md` and a README link. | `git show --stat f001d06` |
| 2026-12-05 (after `f001d06`) | **Project owner cloned the repository** and continued from the teammate's stopping point (owner's account). | owner statement; clone files date 19:42–19:44 |
| same session | Owner created a **local `.env`** from the template (untracked, gitignored — values not recorded anywhere in docs). | `git check-ignore .env`; `git status` clean |
| same session | Owner ran **`docker compose up --build`**: Postgres, backend and frontend images built; all three services healthy. Compose config validated. | owner statement; `docker compose ps` (healthy) |
| same session | Owner ran **`alembic upgrade head`** (head `0003_rls_app_role`) and **`seed_demo`**. These changed the local database only; **nothing was committed**. | live DB: 5 app tables, 2 tenants, 6 users, 6 memberships, 2 student profiles |
| 2026-12-05 | **Comprehensive codebase audit** (read-only) — see below. | audit report in the project conversation; evidence cited per finding |
| 2026-12-05 | **Phase 00** executed (this record). | `docs/PHASES/PHASE_00_BASELINE.md` |

## Audit record — 2026-12-05 (baseline commit `f001d06`, clean working tree)

**Method:** repository and Git inspection; line-level source review of backend, frontend, migrations, tests, Docker and CI; read-only queries against the running dev database; read-only HTTP probes; execution of lint/type/test/build — backend DB tests against a **throwaway** Postgres 16 container (removed afterwards), never against the dev database.

**Executed results:** ruff check pass; ruff format 36 files OK; pytest **15 passed** (`RUN_LIVE_DB_TESTS=1`, throwaway DB); ESLint 0 errors / 4 warnings; `tsc --noEmit` clean; vitest **4 passed**; `vite build` success. GitHub Actions run history was **not** inspected (UNVERIFIED).

**Principal findings** (full register: [IMPLEMENTATION_STATUS.md → Known issues](IMPLEMENTATION_STATUS.md#known-issues-register)):

| # | Finding | Verification in Phase 00 |
|---|---|---|
| 1 | Runtime DB connection uses a superuser with `BYPASSRLS` → RLS not enforced at runtime (KI-01) | **Verified live** (`pg_roles`; app DB user = `POSTGRES_USER`) — re-checked in Phase 00 |
| 2 | `placeme_app` is `NOLOGIN` and unused (KI-02) | **Verified live** |
| 3 | Open student self-registration into any tenant by slug; `/tenants` public (KI-03, KI-12) | Verified by code + live route list |
| 4 | Multi-role-per-tenant membership lookup would raise `MultipleResultsFound` (KI-04) | Code inspection; failure **not reproduced** |
| 5 | Student-profile creation lacks existence/ownership/duplicate handling (KI-05) | Code inspection; failure **not reproduced** |
| 6 | No audit-log system (KI-06) | Verified (no table, no code) |
| 7 | Role workspaces are placeholders (KI-07) | Verified (`RoleDashboardPage`) |
| 8 | No evidence/competency/JD/gap/learning/assessment/placement/AI implementation (KI-08) | Verified by repo-wide search |
| 9 | Docs describe a far larger system than the code (KI-09) | Verified — addressed by Phase 00 annotations |
| 10 | Small test suite focused on auth/tenancy (KI-10) | Verified: **15 backend + 4 frontend** (counts re-confirmed in Phase 00 by collection / `it(` count) |
| + | README test command writes to the dev DB (KI-11); no rate limiting / security headers (KI-13); frontend lacks 401-refresh retry and mis-navigates on tenant switch (KI-14); build contexts lack `.dockerignore`, prod compose incomplete (KI-15); `vite` not a direct dependency (KI-16); CI uses a superuser DB role (KI-21) | Verified / code inspection as stated in the register |

**Audit conclusion:** the repository is a working, reasonably clean **authentication + multi-tenancy foundation**; it is **not** an evidence/competency/gap/placement product yet.

## Decisions recorded in Phase 00

See [DECISIONS.md](DECISIONS.md) and [decisions/](decisions/). Retrospective records (ADR-0001…0005) document verifiable existing choices **without claiming earlier formal approval**. ADR-0006, 0007, 0010 are approved by the project owner's Phase 00 instruction; ADR-0008, 0009 are **Proposed**.

## Pivot / scope change record — 2026-12-05

- **Before:** the teammate proposed five feature groups: student profile & evidence; secure GitHub integration; skill-gap & learning intelligence; mock-drive & assessment engine; admin & recruiter intelligence.
- **Revised working direction (proposal, not approved):** harden the security foundation first, then build a focused **Demo Zero** vertical (*Student Profile → Evidence → Target Job Role → Deterministic Skill Matching → Explainable Gaps → Practical Proof Recommendations*); defer GitHub, ML, RAG, agents and full placement workflows.
- **Why:** audit findings KI-01…KI-06 and the absence of any product feature. Recorded in [ADR-0009](decisions/ADR-0009-demo-zero-and-deferred-integrations.md); plan in [PHASE_PLAN.md](PHASE_PLAN.md).

## Phase 00 — Project governance, documentation system and developer handoff baseline

- **Date:** 2026-12-05
- **Phase identifier:** Phase 00
- **Objective:** make the repository independently understandable, historically traceable and safe for structured multi-agent development.
- **Scope:** documentation and instruction files only. No application code, Docker configuration, migrations, database data/roles, dependencies or Git operations were changed.
- **Major changes:** created `PROJECT_CONTEXT.md`, `IMPLEMENTATION_STATUS.md`, `PHASE_PLAN.md`, `DECISIONS.md`, `decisions/ADR-0001…0010`, `ENGINEERING_CONTRACTS.md`, `TESTING_STRATEGY.md`, `PHASES/PHASE_00_BASELINE.md`, `TEMPLATES/PHASE_COMPLETION_TEMPLATE.md`, root `CLAUDE.md`; rewrote `README.md` concisely; annotated `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `API_CONTRACT.md`, `DEVELOPMENT_GUIDE.md` with status banners, an "actual" §0 and per-section PLANNED markers (original design content retained); appended this record.
- **Decisions:** see above (ADR-0001…0010).
- **Files/modules affected:** documentation, `README.md`, `CLAUDE.md` only.
- **Database and API contract changes:** **none** (documentation now matches the live schema and `/openapi.json`).
- **Tests and results:** **no application tests were run in Phase 00** (documentation-only). Documentation validation results are recorded in [PHASES/PHASE_00_BASELINE.md](PHASES/PHASE_00_BASELINE.md). Test results quoted in the docs are from the pre-Phase-00 audit run and are labelled as such.
- **Known limitations:** legacy docs remain mixed (implemented + planned) by design; GitHub Actions status and restart persistence UNVERIFIED; KI-01…KI-21 remain open.
- **Deferred work:** everything in Phase 01 onward ([PHASE_PLAN.md](PHASE_PLAN.md)); no later phase is approved.
- **Git commit:** baseline `f001d06`; Phase 00 changes are **uncommitted** in the working tree (no commit was requested).

## Correction records

**C-01 — "Phase 2 Complete" status (Current Project Snapshot, above)**
- *Stated:* "Current Stage: Phase 2 Complete (Foundation + Authentication + Multi-Tenancy + PostgreSQL RLS)."
- *Actual:* authentication and tenant membership are implemented and tested, but PostgreSQL RLS is **not enforced at runtime** (superuser `BYPASSRLS` connection), `audit_logs` (an M1 deliverable) does not exist, and registration is open to any tenant.
- *Why corrected:* the label implied the foundation was security-complete. *Addressed by:* Phase 01 (planned).

**C-02 — RLS role and verification claims (teammate's Phase 2 entry)**
- *Stated:* migration `0003` "Creates non-superuser `placeme_app` role … for RLS verification/enforcement"; verification "15/15 passed against live PostgreSQL 16 + RLS".
- *Actual:* `placeme_app` is `NOLOGIN` and never used by the app; the only RLS check uses `SET LOCAL ROLE placeme_app` from a superuser connection, which validates the policy, not the runtime path. The test counts (15 backend, 4 frontend) were **re-confirmed** and the tests pass.
- *Why corrected:* "enforcement" was not true. *Addressed by:* Phase 01; [ADR-0006](decisions/ADR-0006-separate-runtime-and-migration-db-roles.md).

**C-03 — Student endpoints described as enforcing isolation**
- *Stated:* "Minimal tenant-scoped `StudentProfile` CRUD/read endpoints enforcing RBAC and cross-tenant isolation."
- *Actual:* create/list/get/me exist (no update/delete). Isolation is by application `WHERE tenant_id` filters (and untested-at-runtime RLS); create lacks ownership/validation (KI-05).
- *Addressed by:* Phase 01.

**C-04 — README claims and test command**
- *Stated:* the platform "computes deterministic skill-gap analyses … and powers auditable placement workflows"; test section instructed `RUN_LIVE_DB_TESTS=1 … pytest` against the compose database.
- *Actual:* no skill-gap or placement code exists; the test writes un-cleaned rows into the dev database (KI-11).
- *Corrected in Phase 00* by rewriting the README (README is a living document, not history).

**C-05 — Architecture / API / schema documents presented as current**
- *Stated:* `ARCHITECTURE.md`, `API_CONTRACT.md`, `DATABASE_SCHEMA.md` describe 12 modules, ~57 endpoints and ~31 tables, with roles `platform_admin`/`tenant_admin`/`verifier`, `is_platform_admin`, `organization_id`, CGPA/backlog fields, composite FKs, `TenantScopedRepository`, adapters.
- *Actual:* 2 modules, 13 operations, 5 tables, roles `student`/`tnp_admin`/`recruiter`/`assessor`/`university_admin`; none of the other items exist.
- *Corrected in Phase 00* by banners, §0 "actual" sections and PLANNED markers; original design content retained.

**C-06 — Development guide statements**
- *Stated:* `ci-docker.yml`, `alembic check` and type checking in CI, `mypy`, `tests/unit` + `tests/integration`, `TOKEN_ENCRYPTION_KEY`/`GITHUB_*` in `.env.example`, automatic migrations, 3-person protected-branch workflow.
- *Actual:* none of these exist/are verifiable (see `DEVELOPMENT_GUIDE.md §0`). *Corrected in Phase 00* by annotation.

**C-07 — Non-portable links in this file**
- *Stated:* links of the form `file:///Users/<teammate>/Documents/PlaceMe/...`.
- *Actual:* they point to the teammate's machine and are dead elsewhere (KI-17). *Left unchanged* because history is append-only; use relative links in all new entries.

**C-08 — Phase numbering**
- *Stated:* legacy "Phase 0/1/2" and "M0–M8".
- *Actual:* three schemes in use. *Resolved in Phase 00:* `PHASE_PLAN.md` defines Phase 00–08 as the plan of record and maps the legacy labels.

## Planned future phases

See [PHASE_PLAN.md](PHASE_PLAN.md). It is a **working plan, not approved and not implemented**. Phase 01 (foundation & security hardening) is the proposed next phase; **no phase beyond 00 has been approved.**

---

## Git record — Phase 00 committed (2026-12-05)

- Verified state before branching: `main...origin/main`, HEAD `f001d06`, only the 25 Phase 00 documentation files changed, `git diff --check` clean, no local or remote `mehul`.
- Created the permanent development branch **`mehul`** (`git switch -c mehul`, changes carried over — nothing stashed, reset or discarded).
- Staged the 25 Phase 00 files explicitly and committed **`af04625` — "docs: establish PlaceME project governance baseline"**.
- Pushed with `git push -u origin mehul` → new remote branch; `origin/mehul` = `af04625`. Teammate commits untouched; nothing merged into `main`.
- Branch policy adopted (owner instruction): `main` = stable; `mehul` = single long-lived development branch; one commit per reviewed phase; no per-phase branches; no force-push.

## Phase 01 — Foundation hardening, database security and tenant integrity

- **Date:** 2026-12-05
- **Phase identifier:** Phase 01
- **Objective:** establish a genuinely secure, tenant-isolated and auditable foundation (runtime RLS, role separation, multi-role membership, controlled registration, profile integrity, audit log).
- **Scope:** work packages A–G; tests; migration `0004`; Compose/CI/env-template changes; documentation. Product features excluded.
- **Major changes:**
  - Database roles `placeme_owner` / `placeme_migrator` / `placeme_app` provisioned by the new idempotent `scripts/db/provision_roles.sh`; the API now connects as `placeme_app` (no superuser, no BYPASSRLS) and refuses privileged logins; Alembic and the seed run as `placeme_migrator` → `SET ROLE placeme_owner`.
  - Migration `0004_role_separation_rls_audit`: least-privilege grant matrix, split membership policies, RLS on `users` and `refresh_sessions`, SECURITY DEFINER pre-auth lookups, `refresh_sessions.active_role`, append-only `audit_logs`.
  - Multiple roles per tenant with an explicit, DB-verified active role (409 selection, immediate revocation); frontend role picker and corrected tenant switching; 401 refresh-and-retry.
  - Self-registration disabled by default; public tenant list without UUIDs.
  - Student-profile creation validated against membership; integrity errors mapped to 4xx; single unit of work per request.
  - Backend/frontend containers no longer receive the whole `.env`.
- **Decisions:** ADR-0011 (table classification), ADR-0012 (multi-role), ADR-0013 (registration), ADR-0014 (audit); ADR-0006 implemented; ADR-0003/0004/0005 updated.
- **Files and modules affected:** see [PHASES/PHASE_01_FOUNDATION.md §7](PHASES/PHASE_01_FOUNDATION.md) (20 added, 44 modified, 0 deleted).
- **Database and API contract changes:** migration `0004`; new roles; API changes in [API_CONTRACT.md §0](API_CONTRACT.md) (breaking: `/tenants` drops `id`; behavioural: register 403 by default, 409 role selection).
- **Operational steps performed on the local dev environment:** backup (`~/placeme-backups/placeme_pre_phase01_20261205T153219Z.dump`, roles dump, `.env` copy); `.env` extended in place (new role passwords and URLs; existing entries preserved; values never printed); roles provisioned; backend/frontend recreated with `--no-deps` (Postgres untouched); `alembic upgrade head` → `0004`; seed re-run (added `multirole@northbridge.demo`). Original demo data preserved.
- **Tests and actual results:** backend **75 passed** on a disposable PostgreSQL 16 with the real runtime credentials; 15 passed / 60 skipped without DB; ruff clean; migration round trip and `alembic check` clean; frontend ESLint 0 errors, tsc clean, **11 passed**, build OK; live SQL and HTTP evidence recorded in the phase report.
- **Known limitations:** no rate limiting, security headers, refresh-reuse detection, password reset, email verification or onboarding flow; migrator credential present in the backend container; CI workflow change not yet executed on GitHub.
- **Deferred work:** see [PHASES/PHASE_01_FOUNDATION.md §15](PHASES/PHASE_01_FOUNDATION.md).
- **Git commit:** none yet — Phase 01 is uncommitted on `mehul` awaiting human review (base `af04625`).

## Correction records (Phase 01)

**C-09 — Phase 00 status statements superseded by Phase 01**
- *Stated (Phase 00 docs and records above):* RLS "not enforced at runtime", KI-01/KI-02 open, runtime role is a superuser, `placeme_app` NOLOGIN, "no audit log", "registration open to any tenant", membership lookup can 500.
- *Actual after Phase 01:* all of these were fixed and verified on 2026-12-05 (see Phase 01 entry). The Phase 00 records remain correct **as of their date** and are not edited; living documents (`IMPLEMENTATION_STATUS.md`, `PROJECT_CONTEXT.md`, §0 sections) now describe the Phase 01 state.

**C-10 — "users / tenants / refresh_sessions are global and have no RLS by design" (ADR-0005, Phase 00)**
- *Stated:* these three tables intentionally had no RLS.
- *Actual after Phase 01:* `users` (self-only) and `refresh_sessions` (owner-only) now have RLS; only `tenants` and `alembic_version` remain without it. Reason: protect identities and session records from query bugs once the runtime role stopped bypassing RLS (ADR-0011).

**C-11 — Integration test's RLS step (Phase 00 audit record)**
- *Stated (Phase 00 audit record):* the DB-level RLS check "uses `SET LOCAL ROLE placeme_app`".
- *Actual after Phase 01:* that step was rewritten to use the real runtime connection; the test suite grew from 15 to 75 backend tests and from 4 to 11 frontend tests.

## Phase 01 security remediation — independent review findings (2026-12-06)

- **Phase:** Phase 01 (same phase; remediation of findings from an independent adversarial review). Phase 02 not started.
- **Branch / base:** `mehul`, base `af04625`; Phase 01 and remediation changes uncommitted.
- **Objective:** fix every confirmed review finding, prove each fix with a test or configuration check, and correct overstated security claims.
- **Major changes:**
  - Environment: PostgreSQL administrator password changed **in the database** (SCRAM verifier, plaintext never sent) and `JWT_SECRET` regenerated — both had equalled the values published in `.env.example`; all dev ports bound to `127.0.0.1`; `postgres` no longer uses `env_file`; `.env.example` holds only invalid `CHANGE_ME_*` placeholders, which the API, seed and provisioning script refuse; the seed's hardcoded demo password removed (`DEMO_SEED_PASSWORD` required; `--reset-passwords`).
  - Credential separation: the API container no longer receives `MIGRATION_DATABASE_URL`; new one-shot `migrate` Compose service (profile `tools`) runs Alembic and the seed; prod overlay preserves this.
  - Migration `0005_default_acl_member_insert`: global default function ACL for `placeme_owner` (the 0004 schema-scoped revoke had no effect); runtime membership inserts restricted to students for the context user; owner-only provisioning policy.
  - `core/database.py`: pool check-in resets RLS context (discarding the connection on failure); owner engine commits `SET ROLE`; engines hide bound parameters.
  - Rejected registrations logged (`auth.registration.rejected`) instead of audited; `X-Request-ID` validated; in-process per-IP/per-email login limiter (429).
  - Tests: exact SQLSTATE assertions; live runs fail on any skip; 57 new tests.
- **Decisions:** ADR-0015 (interim login throttling; anonymous rejections logged); updates appended to ADR-0005, 0006, 0011, 0013, 0014.
- **Operational steps on the dev environment:** verified backups `~/placeme-backups/placeme-phase01-remediation-20261205-234705.dump` (+ roles dump) and `…-pre0005-20261206-000026.dump`; administrator password rotated; `.env` updated in place (mode 600; values never printed); containers recreated with `docker compose up -d` (volume preserved); `migrate` service applied `0004 → 0005`; demo account passwords reset to the local `DEMO_SEED_PASSWORD`. Row counts identical before and after the migration.
- **Tests and actual results:** backend **132 passed, 0 skipped** on a disposable PostgreSQL 16; 45 passed / 87 skipped without DB; ruff clean; fresh 0001→0005, round trip and `alembic check` clean; frontend 11 passed, tsc clean, ESLint 0 errors, build OK. GitHub CI not run.
- **Known limitations:** RLS cannot stop arbitrary SQL as `placeme_app` (KI-24); the credential lookup still yields the hash of a known email to that role (KI-28); the audit log is append-only only against the runtime role (KI-27); the limiter is per process (KI-30).
- **Status:** remediation implemented — **pending independent re-review and approval**. Not committed or pushed.
- **Report:** [PHASES/PHASE_01_REMEDIATION.md](PHASES/PHASE_01_REMEDIATION.md).

## Correction records (Phase 01 remediation)

**C-12 — "Default privileges revoke EXECUTE on future `placeme_owner` functions from PUBLIC" (Phase 01 entry, DATABASE_SCHEMA §0, KI-02)**
- *Stated:* migration 0004 made future owner functions non-executable by PUBLIC.
- *Actual:* the `IN SCHEMA public` form recorded nothing (`pg_default_acl` was empty on the dev DB); new functions stayed executable by PUBLIC until `0005` (2026-12-06).

**C-13 — "Audit log is immutable / triggers also stop superusers" (ADR-0014, DATABASE_SCHEMA, ARCHITECTURE, Phase 01 report)**
- *Stated:* `audit_logs` was described as immutable, with triggers that "also stop superusers".
- *Actual:* records are append-only against the runtime role only; `placeme_owner` can disable triggers/RLS or drop the table and a superuser can bypass the triggers. Corrected 2026-12-06.

**C-14 — "Pooled connections cannot leak context" (EC-TEN-6, Phase 01 report)**
- *Stated:* per-transaction `set_config(..., true)` made leakage impossible.
- *Actual:* a session-level value (`set_config(..., false)`) survived into the next checkout of the same pooled connection. Fixed by the pool check-in reset (2026-12-06). The earlier test covered only transaction-local values.

**C-15 — "Rejected registrations are audited" (ADR-0013, Phase 01 report)**
- *Actual since 2026-12-06:* they are application-log events; the one `auth.registration.rejected` row already in the dev database stays (append-only).

**C-16 — KI-26 "not rotated because the owner asked to preserve existing secrets" (Phase 01 report)**
- *Actual:* the remediation instruction explicitly required rotation; it was performed on 2026-12-06.

## Phase 01 final corrections, demo readiness and commit (2026-12-06)

- **Phase:** Phase 01 (final required fixes from the **second independent review**, verdict *approvable with required fixes*). Phase 02 not started.
- **Branch / base:** `mehul`, base `af04625`. Before the work: HEAD = `origin/mehul` = `af04625`; 48 tracked modified + 26 untracked files (as reported by the review); `git diff --check` clean.
- **KI-28 documentation corrected:** the credential function is restricted to its intended callers and hashes are not exposed by normal API/frontend responses, **but** arbitrary SQL as `placeme_app` (or a compromised API process) can forge context and enumerate every user's email and Argon2id hash without knowing any email (the reviewer retrieved all 1,067 hashes in a disposable DB). No SQL-injection surface was found. Architectural limitation, not resolved; severity P3 → P2 (conditional).
- **KI-24 documentation corrected:** under the same precondition, forged context lets SQL insert a refresh session for another user and redeem it via `/auth/refresh` (account takeover, potentially a T&P Admin) and create users/student enrolments in other tenants. Residual limitation / production hardening, severity P2 → P1 (conditional). New tracked item **KI-32** (SECURITY DEFINER session creation/rotation; revoke direct runtime `INSERT` on `refresh_sessions`) — not implemented. Updated: IMPLEMENTATION_STATUS, ADR-0005, ADR-0011, EC-TEN-9, DATABASE_SCHEMA, DECISIONS, PROJECT_CONTEXT, remediation report §20.
- **Frontend typecheck corrected:** `typecheck` script `tsc --noEmit` → `tsc -b`. The old command checked **0 files** (root `tsconfig.json` has `"files": []`); `tsc -b` checks 23 `src` files + 2 config files, passes, and fails (exit 2) on an error injected into a scratch copy that `tsc --noEmit` missed (exit 0). CI already called `npm run typecheck`.
- **Dev DB:** verified backup `~/placeme-backups/placeme-phase01-final-prerevoke-20261206-131806.dump` (33,624 B, mode 600, `pg_restore --list` OK, 7 `TABLE DATA`); then, in one transaction as the PostgreSQL administrator, all outstanding refresh sessions revoked (`revoked_at = now()`): **3 → 0 active**. Tenants/users/memberships/profiles/audit unchanged (2/7/8/2/9, audit content checksum identical); still at `0005`; fresh login/`/me`/logout verified. **Demo users must sign in again.**
- **Final verification:** backend **132 passed, 0 failed, 0 skipped** on a disposable PostgreSQL 16 (fresh 0001→0005, `alembic check` clean); ruff clean, 50 files formatted; frontend typecheck clean, ESLint 0 errors (5 pre-existing warnings), Vitest **11 passed**, build OK; Compose dev/tools/prod configs valid; dev ports loopback-only; backend holds no migrator URL or `.env`; `.env` ignored, mode 600. GitHub CI **UNVERIFIED** (not run).
- **Deployment handoff:** [DEPLOYMENT_HANDOFF_PHASE_01.md](DEPLOYMENT_HANDOFF_PHASE_01.md) (variables, prod-overlay steps, what the host must supply for HTTPS, smoke tests, limitations). No deployment performed; no public URL exists yet.
- **Status:** Phase 01 remediation **complete**; committed once on `mehul` as `feat: complete PlaceME Phase 01 security foundation` (parent `af04625`) and pushed to `origin/mehul` — a **controlled hackathon demo candidate, not production-ready**. Not merged into `main`.

## Correction records (Phase 01 final corrections)

**C-17 — "Arbitrary SQL can fetch the hash of a *known* email (not enumerate accounts)" (KI-28, DATABASE_SCHEMA, ADR-0011, remediation report, entry above of 2026-12-06)**
- *Actual:* all emails and hashes can be enumerated through ordinary `SELECT` under forged context; corrected 2026-12-06.

**C-18 — "Forged context can choose any tenant" as the full KI-24 impact (ADR-0005 update, KI-24)**
- *Actual:* it also allows refresh-session forgery for any user and thus account takeover via `/auth/refresh`; corrected 2026-12-06.

**C-19 — "`tsc --noEmit` clean" (Phase 00 audit record, Phase 01 report, remediation report, TESTING_STRATEGY, entries above)**
- *Actual:* that command checked 0 files; the frontend had not been type-checked by it. Replaced by `npm run typecheck` = `tsc -b` (clean, 2026-12-06).
