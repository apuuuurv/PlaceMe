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
