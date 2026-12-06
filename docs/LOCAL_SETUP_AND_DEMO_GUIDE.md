# PlaceME — Complete Local Setup, Demo Credentials & Running Guide

> **Verified against:** Branch `mehul` (`9ae59ba` — Phase 01 security foundation) on 2026-12-06.  
> **Scope:** Hardened authentication, multi-tenancy (college isolation + PostgreSQL RLS), role separation, and audit foundation. Role dashboards are placeholders; product modules (evidence, competency, skill-gap, assessments, drives, AI) are not implemented yet.

---

## 1. Prerequisites

- **Docker Desktop** (with Docker Compose v2; supports Apple Silicon `arm64` and `x86-64` natively).
- **Git**.
- **Python 3** (only for generating random local secrets in `.env` via `secrets`).
- **Node.js 22+ & npm** (optional; only if running frontend lint/tests on the host outside Docker).

Ensure Docker Desktop is running before proceeding:
```bash
docker info --format '{{.Architecture}} {{.ServerVersion}}'
# Expected: aarch64 <version> (Apple Silicon) or x86_64 <version>
```

---

## 2. First-Time Local Setup (Fresh Machine)

### Step 1: Clone and select branch
```bash
git clone https://github.com/apuuuurv/PlaceMe.git PlaceMe
cd PlaceMe
git checkout mehul
git log -n 1 --oneline
# Expected: 9ae59ba feat: complete PlaceME Phase 01 security foundation (or newer on mehul)
```

### Step 2: Configure `.env` (never commit `.env`)
```bash
cp .env.example .env && chmod 600 .env
```
Open `.env` and replace **every** `CHANGE_ME_*` value. The API, `provision_roles.sh`, and `seed_demo.py` all refuse `CHANGE_ME*` placeholders and known historical example values.

Generate high-entropy local values (run in your terminal, paste into `.env`):
```bash
# Run once per secret (POSTGRES_PASSWORD, POSTGRES_APP_PASSWORD, POSTGRES_MIGRATOR_PASSWORD, JWT_SECRET):
python3 -c "import secrets; print(secrets.token_hex(32))"

# For DEMO_SEED_PASSWORD (>= 12 chars, must contain uppercase, lowercase, and a digit):
python3 -c "import secrets; print(secrets.token_urlsafe(24))"
```
Ensure these match in `.env`:
- `DATABASE_URL=postgresql+asyncpg://placeme_app:<POSTGRES_APP_PASSWORD>@postgres:5432/placeme`
- `MIGRATION_DATABASE_URL=postgresql+asyncpg://placeme_migrator:<POSTGRES_MIGRATOR_PASSWORD>@postgres:5432/placeme`
- `POSTGRES_APP_PASSWORD` and `POSTGRES_MIGRATOR_PASSWORD` must be **different** and at least 32 characters.
- `COOKIE_SECURE=false` for local `http://localhost:5173` development.
- `ALLOW_PUBLIC_REGISTRATION=false` and `VITE_ENABLE_SELF_REGISTRATION=false` (default).

Validate Compose interpolation before starting:
```bash
docker compose config --quiet
# Expected: exits 0 with no output
```

### Step 3: Start PostgreSQL, Backend, and Frontend
```bash
docker compose up -d --build
docker compose ps
```
**Expected output:** `placeme-postgres`, `placeme-backend`, and `placeme-frontend` all show `Up (...) (healthy)` bound to `127.0.0.1` (`5432`, `8000`, `5173`).

### Step 4: Provision PostgreSQL Roles (once per database volume)
`postgres` creates only the superuser (`POSTGRES_USER`). PlaceME's API refuses to run as a superuser (`PrivilegedDatabaseRoleError`) and requires 3 restricted roles (`placeme_owner`, `placeme_migrator`, `placeme_app`):
```bash
./scripts/db/provision_roles.sh
```
**Expected output:** A table showing `placeme_app`, `placeme_migrator`, and `placeme_owner` all with `rolsuper = f`, `rolbypassrls = f`. Never prints passwords.

> **Important:** Changing `POSTGRES_PASSWORD` in `.env` does **not** update an existing PostgreSQL volume. Use `./scripts/db/provision_roles.sh` to update `placeme_app`/`placeme_migrator` passwords, or `ALTER ROLE` / `\password` in `psql` for the superuser.

### Step 5: Run Alembic Migrations (via one-shot `migrate` service)
The `backend` API container intentionally has no `MIGRATION_DATABASE_URL`. Always run migrations via the `tools` profile:
```bash
docker compose --profile tools run --rm migrate
docker compose --profile tools run --rm migrate alembic current
```
**Expected output:** `0005_default_acl_member_insert (head)`

### Step 6: Seed Demo Colleges and Accounts
```bash
docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo
```
**Expected output:** `Seeded 2 tenants and 8 demo role memberships (passwords reset: 0).`

### Step 7: Verify Health Endpoints
```bash
./scripts/smoke_check.sh
```
**Expected output:** All three endpoints (`/health/live`, `/health/ready`, and Vite proxy `http://localhost:5173/health/ready`) return HTTP 200 with `"status":"ready"` and `"database":"ok"`.

---

## 3. Day-to-Day & Existing Database Workflows

| Task | Exact Command | Notes |
|---|---|---|
| **Subsequent startup** | `docker compose up -d` | Reuses existing `postgres_data` volume; no re-provisioning needed. |
| **Safe stop** | `docker compose down` | Stops containers and **preserves** `postgres_data`. **Never** run `docker compose down -v` unless you want to destroy all database data. |
| **Apply new migrations** | `docker compose --profile tools run --rm migrate` | Safe to run on an existing DB; check `alembic current` afterwards. |
| **Back up existing DB** | `mkdir -p ~/placeme-backups && docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > ~/placeme-backups/placeme_$(date +%Y%m%d_%H%M%S).dump` | Run outside the repo before any schema or role change. |
| **Add missing demo accounts** | `docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo` | Idempotent: creates missing tenants/users/memberships without overwriting existing passwords. |
| **Reset demo passwords** | `docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo --reset-passwords` | Updates **only** the 7 demo accounts in `seed_demo.py` to your current `.env` `DEMO_SEED_PASSWORD`. |

---

## 4. Demo Login Credentials Reference

All demo accounts are created by `backend/app/scripts/seed_demo.py` (blocked when `APP_ENV=production`).  
**Password:** There is **no** hardcoded password in the application. Every demo account uses the value of `DEMO_SEED_PASSWORD` in your local `.env` at the time `seed_demo` was run (or after `--reset-passwords`).

| Role (`Role` enum) | Email | College (`tenant_slug`) | Password Source | Landing Route |
|---|---|---|---|---|
| `student` | `student@northbridge.demo` | `Northbridge Institute of Technology` (`northbridge-tech`) | `DEMO_SEED_PASSWORD` | `/student` |
| `tnp_admin` | `tnp@northbridge.demo` | `Northbridge Institute of Technology` (`northbridge-tech`) | `DEMO_SEED_PASSWORD` | `/tnp` |
| `recruiter` | `recruiter@northbridge.demo` | `Northbridge Institute of Technology` (`northbridge-tech`) | `DEMO_SEED_PASSWORD` | `/recruiter` |
| `assessor` | `assessor@northbridge.demo` | `Northbridge Institute of Technology` (`northbridge-tech`) | `DEMO_SEED_PASSWORD` | `/assessor` |
| `university_admin` | `admin@northbridge.demo` | `Northbridge Institute of Technology` (`northbridge-tech`) | `DEMO_SEED_PASSWORD` | `/university-admin` |
| `tnp_admin` + `assessor` (Multi-role) | `multirole@northbridge.demo` | `Northbridge Institute of Technology` (`northbridge-tech`) | `DEMO_SEED_PASSWORD` | `/select-role` → `/tnp` or `/assessor` |
| `student` (Second Tenant) | `student@southgate.demo` | `Southgate University` (`southgate-univ`) | `DEMO_SEED_PASSWORD` | `/student` |

---

## 5. Local URLs & Error Diagnosis

| Resource | URL | Notes |
|---|---|---|
| **Frontend SPA** | `http://localhost:5173` | Proxies `/api/*` and `/health/*` to `backend:8000` |
| **Backend Liveness** | `http://localhost:8000/health/live` | Returns `200 {"status":"ok"}` if FastAPI process is up |
| **Backend Readiness** | `http://localhost:8000/health/ready` | Executes `SELECT 1` as `placeme_app`; returns `503` if DB down or role privileged |
| **Swagger UI** | `http://localhost:8000/docs` | Interactive OpenAPI documentation |
| **OpenAPI JSON** | `http://localhost:8000/openapi.json` | Live API schema |

### Identifying Error Origins
- **Frontend error:** Vite dev console / browser console shows JS/TS error; `http://localhost:8000/health/ready` returns `200`, while `http://localhost:5173/health/ready` fails → check `VITE_PROXY_TARGET=http://backend:8000` in Compose.
- **Backend error:** `/health/live` fails or `docker compose logs backend` shows Python traceback (e.g., `JWT_SECRET` missing/placeholder, or `PrivilegedDatabaseRoleError`).
- **PostgreSQL error:** `placeme-postgres` unhealthy or `docker compose logs postgres` shows `password authentication failed` / missing role / missing relation.
- **Authentication error:** Backend returns `401` (`AUTH_INVALID_CREDENTIALS`, `AUTH_SESSION_EXPIRED`, `AUTH_UNAUTHENTICATED`), `403` (`AUTH_FORBIDDEN`, `AUTH_TENANT_FORBIDDEN`, `AUTH_CSRF_INVALID`), `409` (`AUTH_ROLE_SELECTION_REQUIRED`), or `429` (login rate limiter).
- **Environment error:** `docker compose config` fails on missing `${VAR:?}` or Pydantic `Settings` raises `ValidationError`.
- **Docker networking error:** `frontend` cannot reach `backend:8000`, or `backend` cannot resolve `postgres:5432` → verify all containers are on `placeme_net` (`docker compose ps`).

---

## 6. Manual Role Testing Checklist

> **Honest Scope:** Only authentication, session refresh/logout, tenant/role switching, student profile APIs (`/api/v1/students/*`), and audit logging are implemented on the backend. The role workspace pages (`/student`, `/tnp`, `/recruiter`, `/assessor`, `/university-admin`) are **UI placeholders** displaying session/tenant metadata.

| Role | Login & Expected Route | Implemented & Testable Operations | Placeholder / Not Yet Implemented |
|---|---|---|---|
| **Student** (`student@northbridge.demo`) | Logs in → `/student` ("Student Workspace") | `GET /api/v1/auth/me` (`200`), `GET /api/v1/students/me` (`200`), `GET /api/v1/students` (`403`), navigating to `/tnp` → `/unauthorized`, reload persists session, Sign out → `/login` | Evidence submission, GitHub connect, skill-gaps, assessments, drives |
| **T&P Admin** (`tnp@northbridge.demo`) | Logs in → `/tnp` ("T&P Officer Workspace") | `GET /api/v1/students` (`200`, Northbridge students only), `POST /api/v1/students` (`201`), `GET /api/v1/students/{southgate_id}` (`404`), `X-Tenant-ID` spoof → `403` | Placement drive management, eligibility rules, analytics |
| **Recruiter** (`recruiter@northbridge.demo`) | Logs in → `/recruiter` ("Recruiter Workspace") | `GET /api/v1/students` (`200`), `POST /api/v1/students` (`403 AUTH_FORBIDDEN`) | Consent-gated candidate search, shortlists |
| **Assessor** (`assessor@northbridge.demo`) | Logs in → `/assessor` ("Assessor Workspace") | `GET /api/v1/students` (`200`), `POST /api/v1/students` (`403 AUTH_FORBIDDEN`) | Evidence verification queue, assessment creation |
| **University Admin** (`admin@northbridge.demo`) | Logs in → `/university-admin` ("University Admin Workspace") | `GET /api/v1/students` (`200`), `POST /api/v1/students` (`201`) | Governance dashboards, fairness monitor, audit log UI |
| **Multi-Role** (`multirole@northbridge.demo`) | Logs in without role → `/select-role` | Choose `T&P Officer / Admin` → `/tnp` or `Assessor` → `/assessor`; sidebar role switcher changes active role cleanly | — |

---

## 7. Troubleshooting

### 1. PostgreSQL password authentication failures / `placeme_app` has no password
- **Diagnose:**
  ```bash
  docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT rolname, rolsuper, rolcanlogin, rolpassword IS NOT NULL AS has_password FROM pg_roles WHERE rolname IN ('\''placeme_app'\'', '\''placeme_migrator'\'', '\''placeme_owner'\'');"'
  ```
- **Fix (non-destructive):** Ensure `POSTGRES_APP_PASSWORD` and `POSTGRES_MIGRATOR_PASSWORD` in `.env` match `DATABASE_URL` and `MIGRATION_DATABASE_URL`, then run:
  ```bash
  ./scripts/db/provision_roles.sh
  docker compose up -d backend
  ```

### 2. Backend `/health/ready` returns `503`
- **Diagnose:** `docker compose ps` and `docker compose logs --tail=50 backend`
- **Fix:** If logs show `PrivilegedDatabaseRoleError`, `DATABASE_URL` points to the superuser instead of `placeme_app`. Update `DATABASE_URL` in `.env`, run `./scripts/db/provision_roles.sh`, and run `docker compose up -d backend`.

### 3. Login returns `401`
- **Diagnose:** Check backend logs (`docker compose logs --tail=30 backend`) and confirm users exist:
  ```bash
  docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT email, is_active FROM users;"'
  ```
- **Fix:** If demo accounts were seeded with an older password (e.g., before rotating `DEMO_SEED_PASSWORD`), run:
  ```bash
  docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo --reset-passwords
  ```

### 4. Login returns `429` (Too Many Requests)
- **Cause:** In-process rate limiter (10 failed attempts/email or 30/IP within 15 minutes; behind Vite proxy all browser clients share one peer IP).
- **Fix:** Wait `Retry-After` seconds or reset the in-process counter in dev: `docker compose restart backend`.

### 5. Invalid or expired refresh tokens
- **Diagnose:** Session rows in `refresh_sessions` may be expired or revoked (all sessions were revoked on 2026-12-06 during Phase 01 remediation).
- **Fix:** Sign in again at `http://localhost:5173/login`.

### 6. Missing demo accounts (e.g. `multirole@northbridge.demo`)
- **Diagnose:** Check `users` table (see #3).
- **Fix:** `docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo`

### 7. Migration failures or schema drift (e.g., `relation "audit_logs" does not exist`)
- **Diagnose:**
  ```bash
  docker compose --profile tools run --rm migrate alembic current
  docker compose --profile tools run --rm migrate alembic heads
  ```
- **Fix:** If `current` is behind `heads` (e.g. `0003_rls_app_role` instead of `0005_default_acl_member_insert`), back up first, then run:
  ```bash
  docker compose --profile tools run --rm migrate
  ```

### 8. Docker containers showing `unhealthy`
- **Diagnose:** `docker inspect --format='{{json .State.Health}}' placeme-backend` (or `placeme-postgres` / `placeme-frontend`) and `docker compose logs --tail=50 <service>`.

### 9. Port conflicts (`5432`, `8000`, `5173`)
- **Diagnose:** `lsof -iTCP:5432 -sTCP:LISTEN` (or `:8000`, `:5173`).
- **Fix:** Stop the conflicting local service (e.g. local Homebrew Postgres) or change `POSTGRES_PORT` in `.env`.

### 10. Frontend API connection failures
- **Diagnose:** `curl -i http://localhost:8000/health/ready` vs `curl -i http://localhost:5173/health/ready`.
- **Fix:** Ensure `VITE_PROXY_TARGET=http://backend:8000` in `.env` when running via Docker Compose, and restart `frontend` (`docker compose up -d frontend`).

---

## 8. Project Status Summary (Verified Against Source)

| Module / Capability | Status | Evidence |
|---|---|---|
| Docker Compose Dev Stack & Role Separation | **DONE** | `docker-compose.yml`, `scripts/db/provision_roles.sh` |
| Auth (Login, Refresh, Logout, `/me`, CSRF, Rate Limit) | **PARTIAL** | `backend/app/modules/identity/`, `core/rate_limit.py` (in-process limiter only; no password reset) |
| Multi-Tenancy, Multi-Role & PostgreSQL RLS | **DONE** (unscoped query protection) | `0004`/`0005` migrations, `dependencies.py` (KI-24/KI-32 tracked for prod hardening) |
| Student Profile API (`/students`, `/students/me`, `/students/{id}`) | **PARTIAL** | `backend/app/modules/students/` (no update/delete or UI) |
| Audit Logging (`audit_logs` + append-only triggers) | **PARTIAL** | `backend/app/modules/audit/` (writer only; no query API/UI) |
| Role Dashboards (`/student`, `/tnp`, `/recruiter`, `/assessor`, `/university-admin`) | **SCAFFOLDED (UI Placeholders)** | `frontend/src/pages/RoleDashboardPage.tsx` |
| Evidence, Competency, Skill-Gap, Learning, GitHub, Assessments, Drives, AI | **NOT IMPLEMENTED** | Planned Phases 02–08 (`docs/PHASE_PLAN.md`) |
