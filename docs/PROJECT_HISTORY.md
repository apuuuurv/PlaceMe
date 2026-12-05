# PlaceME — Project History & Implementation Log

> **Purpose:** Living engineering log giving any new developer (or AI assistant) immediate context on what has been built, key architectural decisions, database migrations, API endpoints, and known conventions.  
> **Maintenance Rule:** Append a new section at the top of **Chronological Implementation Log** (newest first, or keep ordered by Phase/Milestone) whenever a feature, migration, or infrastructure change is merged.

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
