# PlaceME — Project Context (Developer & AI-Agent Handoff)

> **Read this first.** A developer who has never seen PlaceME should be able to understand the project from this file plus the links in §17.
> **Last verified:** 2026-12-06, **Phase 01 final corrections**, branch `mehul` (Phase 00 = commit `af04625`; Phase 01 + remediation = the single Phase 01 commit `feat: complete PlaceME Phase 01 security foundation` on `mehul` (parent `af04625`; a commit cannot record its own SHA — see `git log af04625..origin/mehul`); **remediation complete — hackathon demo candidate, not production-ready**) · **Update at the end of every phase.**
> Status labels (DONE / PARTIAL / SCAFFOLDED / MOCKED / PLANNED / NOT IMPLEMENTED / UNVERIFIED) are defined in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

---

## 1. Product overview

**PlaceME — Agentic Placement Intelligence Platform** is *intended* to be a multi-tenant (one tenant per college) modular monolith that:

1. turns student evidence into evidence-backed competency profiles,
2. identifies skill gaps against job requirements,
3. recommends practical proof-generating pathways, and
4. supports auditable campus-placement workflows.

**This is the intended product. Today the repository contains a hardened authentication, multi-tenancy and audit foundation only** (§2). Do not describe any capability beyond §2 as implemented.

## 2. Current implementation status (one screen)

| Present and working (verified) | Not implemented |
|---|---|
| Docker Compose dev stack (Postgres 16, FastAPI, Vite) on `127.0.0.1` ports; one-shot `migrate` tools service | Evidence management, competency states |
| Three DB roles: owner / migrator / **non-superuser runtime role** | Job-role/JD intelligence, skill-gap engine |
| **PostgreSQL RLS enforced on the real API connection** | Learning paths / proof recommendations |
| Login, refresh, logout, `/me`, tenant **and role** switching; multiple roles per college | GitHub integration |
| Argon2id, cookie JWT, rotating refresh sessions, CSRF double-submit | Assessments, placement drives, recruiter search |
| Self-registration **disabled by default**; demo accounts via seed | Invitation/onboarding flow |
| Minimal student-profile API with membership validation | Audit query API/UI, consent, analytics |
| `audit_logs` append-only against the runtime role, 7 event types | Any AI/ML/agent logic |
| Role-specific **placeholder** dashboards; role picker | Production deployment |
| 132 backend + 11 frontend tests; in-process login throttling | Distributed rate limiting, password reset |

## 3. Target users and roles

| Intended user | Role value in code (`Role` enum, `identity/models.py`) |
|---|---|
| Student | `student` |
| Training & Placement (T&P) administrator | `tnp_admin` |
| Recruiter | `recruiter` |
| Assessor | `assessor` |
| University administrator | `university_admin` |

A user may hold **several roles in the same college** (e.g. `tnp_admin` + `assessor`); one **active role** is selected per session (ADR-0012). Design-doc names `platform_admin`, `tenant_admin`, `verifier` **do not exist in code**.

## 4. Actual technology stack (verified from lockfiles / config)

| Layer | Verified |
|---|---|
| Frontend | React 18.3, TypeScript 5.7, Vite 5.4 (*transitive dependency*, KI-16), Tailwind CSS 3.4, shadcn/ui pattern (Button, Card, Badge), React Router 7, Vitest, ESLint, npm |
| Backend | Python 3.12, FastAPI 0.165, Pydantic 2.14 (+ pydantic-settings), SQLAlchemy 2.1 async + asyncpg, Alembic 1.20, PyJWT, pwdlib (Argon2), uvicorn, uv, Ruff, pytest (+ pytest-asyncio, httpx) |
| Database | PostgreSQL 16 (`postgres:16-alpine`) with runtime-enforced RLS |
| Infra | Docker, Docker Compose, GitHub Actions (2 workflows) |
| **Not present** | Redis, task queue, LLM/ML libraries, vector DB, GitHub client, email, mypy, Docker CI job |

## 5. Actual architecture

```
Browser ──► Vite dev :5173 ──proxy /api, /health──► FastAPI :8000 ──asyncpg as placeme_app──► PostgreSQL :5432
Alembic / seed (one-shot `migrate` service only) ──asyncpg as placeme_migrator ── SET ROLE placeme_owner ──► PostgreSQL
(host ports 5173 / 8000 / 5432 bound to 127.0.0.1; the API container holds only the runtime credential)
```

Modular monolith: `router → service → repository → models` + `core/` cross-cutting code. Implemented modules: `identity`, `students`, `audit`. Everything else in [ARCHITECTURE.md](ARCHITECTURE.md) is PLANNED.

**Request security flow** (`backend/app/modules/identity/dependencies.py`):

1. `get_current_auth`: read `placeme_access` cookie → CSRF check on mutating methods → verify JWT signature → bind `app.current_user_id` = `sub` for this transaction → load the refresh-session row by `sid` (RLS: own sessions only; must be unrevoked/unexpired and belong to `sub`) → load the user (RLS: self) and require `is_active`.
2. `get_tenant_context`: tenant = `X-Tenant-ID` header or the session's active tenant; requested role = `X-Active-Role` header or the session's active role. The user's **own memberships** in that tenant are read under the user context (no tenant context yet), the requested role is verified (403 if not held; 409 + `available_roles` if several roles and none chosen), and only then is `app.current_tenant_id` bound.
3. `require_roles(...)`: checks the verified active role.

Services own the unit of work (one `commit()` per request); audit rows are written before commit because RLS context is transaction-local.

## 6. Repository structure

```
PlaceMe/
├── CLAUDE.md                     Rules for AI coding agents (read first)
├── README.md                     Concise quickstart
├── docker-compose.yml            Dev stack (postgres, backend, frontend)
├── docker-compose.prod.yml       Prod override (untested)
├── .env.example                  Env template (placeholders only; real .env is untracked)
├── scripts/smoke_check.sh        curl health checks
├── scripts/db/provision_roles.sh|.sql   Idempotent DB role provisioning (run as DB admin)
├── .github/workflows/            ci-backend.yml, ci-frontend.yml
├── backend/
│   ├── app/main.py               create_app(); CORS, request-id middleware, routers
│   ├── app/core/                 config, database (engines, role guard), security, exceptions, logging
│   ├── app/api/health.py         /health/live, /health/ready
│   ├── app/modules/identity/     models, repository, service, router, schemas, dependencies
│   ├── app/modules/students/     models, repository, service, router, schemas
│   ├── app/modules/audit/        AuditLog model, record_event(), sanitize_metadata()
│   ├── app/shared/base_model.py  UUID PK, timestamp, tenant mixins
│   ├── app/scripts/seed_demo.py  Demo tenants + users (dev only; runs as migrator→owner)
│   ├── alembic/versions/         0001 … 0005
│   └── tests/                    conftest + 8 test modules
├── frontend/src/                 App.tsx routes, lib/api-client.ts, lib/config.ts, features/auth/, pages/ (incl. SelectRolePage), components/
└── docs/                         See §17
```

## 7. Entry points

| What | Where |
|---|---|
| Backend app | `backend/app/main.py` → `app = create_app()` |
| Migrations | `backend/alembic/env.py` (requires `MIGRATION_DATABASE_URL`; `SET ROLE` to `MIGRATION_DB_ROLE`), run via `docker compose --profile tools run --rm migrate` |
| Role provisioning | `scripts/db/provision_roles.sh` |
| Seed | `python -m app.scripts.seed_demo [--reset-passwords]` in the `migrate` service (requires `DEMO_SEED_PASSWORD`; refuses `APP_ENV=production`) |
| Frontend | `frontend/src/main.tsx` → `App.tsx` (`AppRoutes`) |

## 8. Database, roles and migrations

**Roles** (provisioned by `scripts/db/provision_roles.sh`, ADR-0006):

| Role | Login | Superuser | BYPASSRLS | Purpose |
|---|---|---|---|---|
| `POSTGRES_USER` (e.g. `placeme`) | yes | **yes** | yes | Administration and provisioning only — never used by the app |
| `placeme_owner` | no | no | no | Owns all tables/functions |
| `placeme_migrator` | yes | no | no | Alembic + seed (credential only in the `migrate` service); `SET ROLE placeme_owner` (no inheritance) |
| `placeme_app` | yes | no | no | **The only role the API uses**; owns nothing; minimal grants |

**Migrations:** `0001` baseline · `0002` identity tables + RLS on memberships/profiles · `0003` (historical) `placeme_app` role + blanket grants · **`0004`** least-privilege grants, split membership policies, RLS on `users` (self) and `refresh_sessions` (owner), `SECURITY DEFINER` pre-auth lookups, `refresh_sessions.active_role`, `audit_logs` (+ append-only triggers) · **`0005`** (remediation) global default function ACL for `placeme_owner` (the 0004 form was ineffective) and student-only runtime membership inserts.

Table classification and the exact grant matrix: [DATABASE_SCHEMA.md §0](DATABASE_SCHEMA.md) and ADR-0011.

## 9. Authentication and tenant model

- Users are global; **memberships** `(tenant_id, user_id, role, status)` grant roles in a college (unique per role).
- Cookies: `placeme_access` (JWT, 15 min), `placeme_refresh` (opaque, hashed in DB, 7 days, path `/api/v1/auth`), `placeme_csrf` (echoed as `X-CSRF-Token`).
- The session row stores the **requested** active tenant and role; every request re-verifies them against the DB. Login/`switch-tenant` accept an optional `role`. If several roles exist and none is chosen, tenant-scoped APIs return **409 `AUTH_ROLE_SELECTION_REQUIRED`**.
- Revoking a membership (status ≠ `active`) or deactivating a user takes effect on the next request.
- **Self-registration is disabled** (`ALLOW_PUBLIC_REGISTRATION=false`); accounts come from the seed script until an onboarding flow exists.

## 10. API overview

13 operations (health ×2, tenants ×1, auth ×6, students ×4). Tables with schemas and error codes: [API_CONTRACT.md §0](API_CONTRACT.md). Live truth: `http://localhost:8000/openapi.json`.

## 11. Local development

First-time setup or after pulling Phase 01 (the Postgres volume is **not** re-initialised; roles are provisioned explicitly):

```bash
cp .env.example .env && chmod 600 .env   # new clones only; replace every CHANGE_ME_* value (see §13)
docker compose up -d --build
./scripts/db/provision_roles.sh                                        # as DB admin; idempotent
docker compose --profile tools run --rm migrate                        # alembic upgrade head as placeme_migrator
docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo   # dev only
```

Existing `.env` from before Phase 01 must gain `POSTGRES_APP_PASSWORD`, `POSTGRES_MIGRATOR_PASSWORD`, `MIGRATION_DATABASE_URL`, and `DATABASE_URL` must point at `placeme_app` — full procedure in [DEVELOPMENT_GUIDE.md §0](DEVELOPMENT_GUIDE.md). Take a backup first (`pg_dump -Fc`, stored outside the repo).

URLs (this machine only): frontend `http://localhost:5173` · readiness `:8000/health/ready` · Swagger `:8000/docs`. Credential rotation procedure: [DEVELOPMENT_GUIDE.md §0.6](DEVELOPMENT_GUIDE.md). Safe stop: `docker compose down` (**never** `down -v` unless you intend to delete the database).

## 12. Testing

Full procedure: [TESTING_STRATEGY.md](TESTING_STRATEGY.md). Live-DB tests run only against a **disposable** database (provisioned + migrated) and use the real runtime credentials; `tests/conftest.py` aborts if a live run targets the protected database name `placeme`, and a live run with any skipped test fails.

## 13. Environment variables (names only — never commit or paste values)

`APP_NAME`, `APP_ENV`, `LOG_LEVEL`, `CORS_ORIGINS`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` (admin; provisioning only), `POSTGRES_APP_PASSWORD`, `POSTGRES_MIGRATOR_PASSWORD`, `DATABASE_URL` (runtime role), `MIGRATION_DATABASE_URL` (migrator), `MIGRATION_DB_ROLE`, `JWT_SECRET`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `COOKIE_SECURE`, `ALLOW_PUBLIC_REGISTRATION`, `DEMO_SEED_PASSWORD` (seed only; required), `VITE_API_BASE_URL`, `VITE_PROXY_TARGET`, `VITE_ENABLE_SELF_REGISTRATION`.
Per container: `backend` gets the app/auth variables + `DATABASE_URL` only; `migrate` gets `MIGRATION_DATABASE_URL`, `MIGRATION_DB_ROLE`, `DEMO_SEED_PASSWORD`, `APP_ENV`, `LOG_LEVEL`; `postgres` gets `POSTGRES_DB/USER/PASSWORD`.
Also read by code: `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_ECHO`, `DB_APPLICATION_NAME`, `DB_ENFORCE_UNPRIVILEGED_ROLE` (default true), `LOGIN_RATE_LIMIT_ENABLED`, `LOGIN_RATE_LIMIT_WINDOW_SECONDS`, `LOGIN_RATE_LIMIT_MAX_PER_IP`, `LOGIN_RATE_LIMIT_MAX_PER_EMAIL`, `LOGIN_RATE_LIMIT_MAX_TRACKED_KEYS`. Tests: `RUN_LIVE_DB_TESTS`, `TEST_ADMIN_DATABASE_URL`, `PLACEME_PROTECTED_DATABASES`. Provisioning: `PLACEME_APP_PASSWORD`, `PLACEME_MIGRATOR_PASSWORD`, `ADMIN_DATABASE_URL`, `PSQL_DOCKER_CONTAINER`.

## 14. Current known issues

Authoritative list: [IMPLEMENTATION_STATUS.md → Known issues register](IMPLEMENTATION_STATUS.md#known-issues-register). Phase 01 resolved KI-01…KI-06, KI-10, KI-11, KI-14, KI-19 (and KI-21 in the workflow, run unverified). The remediation (2026-12-06) resolved KI-23, KI-25 (registration), KI-26 and KI-29, and mitigated KI-13. Still open and relevant:

- **KI-24 / KI-28 / KI-32:** given arbitrary SQL as `placeme_app` or a compromised API process, forged RLS context allows refresh-session forgery → account takeover (incl. T&P Admin), cross-tenant user/student creation, and enumeration of all emails + password hashes. No SQL-injection surface was found; residual architectural limitation, not resolved; definer-only session creation tracked as KI-32.
- **KI-27:** audit log is append-only only against the runtime role (no WORM/anchoring).
- **KI-30 / KI-13:** login limiter is in-process only (not shared across workers/instances).
- **KI-22:** no in-product onboarding while registration is disabled.
- **KI-18:** no refresh-token reuse detection.
- **KI-15:** production hardening incomplete.
- **KI-07 / KI-08:** product features and workspaces not implemented.

## 15. Important engineering contracts

Binding text: [ENGINEERING_CONTRACTS.md](ENGINEERING_CONTRACTS.md). Highlights: runtime role must be non-superuser/non-BYPASSRLS; every table classified and granted explicitly; RLS context set only by auth dependencies/services (never implicitly in repositories) and verified before binding; audit append-only with sanitised metadata; evidence status ≠ competency state; tests that write to Postgres use a disposable DB.

## 16. Current phase and next work

- **Phase 00** — committed (`af04625`) and pushed to `origin/mehul`.
- **Phase 01 — Foundation hardening** — implemented on `mehul` ([PHASES/PHASE_01_FOUNDATION.md](PHASES/PHASE_01_FOUNDATION.md)); an independent adversarial review found security defects, fixed in the **Phase 01 security remediation** ([PHASES/PHASE_01_REMEDIATION.md](PHASES/PHASE_01_REMEDIATION.md)). A second independent review concluded *approvable with required fixes*; the three fixes (KI-24/KI-28 documentation, frontend typecheck, refresh-session revocation) are done. Status: **remediation complete**; committed on `mehul` and pushed to `origin/mehul` as a **controlled hackathon demo candidate** (deployment handoff: [DEPLOYMENT_HANDOFF_PHASE_01.md](DEPLOYMENT_HANDOFF_PHASE_01.md)). Not merged into `main`.
- **Next:** none approved. Phase 02 (student profile, competency & evidence) is PLANNED in [PHASE_PLAN.md](PHASE_PLAN.md).
- **Git workflow:** all phases on the single long-lived branch `mehul`; one commit per phase after review; never force-push; nothing merges into `main` without approval (see `CLAUDE.md`).

## 17. Documentation map

| Document | Purpose | Nature |
|---|---|---|
| [CLAUDE.md](../CLAUDE.md) | Rules for coding agents | Process |
| [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) | This handoff | Living status |
| [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) | Feature matrix + known issues | Living status |
| [PHASE_PLAN.md](PHASE_PLAN.md) | Working phase plan | Proposal |
| [DECISIONS.md](DECISIONS.md) / [decisions/](decisions/) | Decision index and ADRs | Decisions |
| [ENGINEERING_CONTRACTS.md](ENGINEERING_CONTRACTS.md) | Non-negotiable rules | Binding |
| [TESTING_STRATEGY.md](TESTING_STRATEGY.md) | How to test safely | Process |
| [PROJECT_HISTORY.md](PROJECT_HISTORY.md) | Append-only chronology | History |
| [PHASES/](PHASES/) · [TEMPLATES/](TEMPLATES/) | Phase reports · template | Process |
| [DEPLOYMENT_HANDOFF_PHASE_01.md](DEPLOYMENT_HANDOFF_PHASE_01.md) | How to deploy the Phase 01 demo candidate (variables, prod overlay, smoke tests, limitations) | Process |
| [ARCHITECTURE.md](ARCHITECTURE.md) · [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) · [API_CONTRACT.md](API_CONTRACT.md) · [DEVELOPMENT_GUIDE.md](DEVELOPMENT_GUIDE.md) | Actual (§0) + planned design | Mixed — see banners |

## 18. Recommended onboarding order

1. `README.md` → 2. this file → 3. `IMPLEMENTATION_STATUS.md` → 4. `ENGINEERING_CONTRACTS.md` → 5. `PHASE_PLAN.md` + latest `PHASES/` report → 6. `DECISIONS.md` (ADR-0006, 0011–0014 for the security model) → 7. `TESTING_STRATEGY.md` → 8. `DEVELOPMENT_GUIDE.md §0` (run the stack) → 9. `API_CONTRACT.md §0`, `DATABASE_SCHEMA.md §0`, `ARCHITECTURE.md §0` → 10. `PROJECT_HISTORY.md`.
