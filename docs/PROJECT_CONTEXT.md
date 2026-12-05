# PlaceME — Project Context (Developer & AI-Agent Handoff)

> **Read this first.** A developer who has never seen PlaceME should be able to understand the project from this file plus the links in §16.
> **Last verified:** 2026-12-05 against commit `f001d06` · **Update at the end of every phase** (see [ENGINEERING_CONTRACTS.md §10](ENGINEERING_CONTRACTS.md)).
> Status labels (DONE / PARTIAL / SCAFFOLDED / MOCKED / PLANNED / NOT IMPLEMENTED / UNVERIFIED) are defined in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

---

## 1. Product overview

**PlaceME — Agentic Placement Intelligence Platform** is *intended* to be a multi-tenant (one tenant per college) modular monolith that:

1. turns student evidence into evidence-backed competency profiles,
2. identifies skill gaps against job requirements,
3. recommends practical proof-generating pathways, and
4. supports auditable campus-placement workflows.

**This is the intended product. Today the repository contains an authentication + multi-tenancy foundation only** (§2). Do not describe any capability beyond §2 as implemented.

## 2. Current implementation status (one screen)

| Present and working (verified) | Not implemented |
|---|---|
| Docker Compose dev stack (Postgres 16, FastAPI, Vite) | Evidence management, competency states |
| Register (student), login, refresh, logout, `/me`, switch-tenant | Job-role/JD intelligence, skill-gap engine |
| Argon2id passwords, JWT access cookie, rotating opaque refresh sessions, CSRF double-submit | Learning paths / proof recommendations |
| Tenant membership validation, `X-Tenant-ID` override gated by membership | GitHub integration |
| Minimal student-profile API (list/get/create/me) | Assessments, placement drives, recruiter search |
| 3 Alembic migrations, 5 application tables, RLS policies on 2 tables | Audit log, consent, analytics |
| Role-specific **placeholder** dashboards (5 roles) | Any AI/ML/agent logic |
| 15 backend + 4 frontend tests, ruff/ESLint/tsc/Vite build | Production deployment |

**Unresolved critical finding (KI-01/KI-02):** PostgreSQL RLS policies exist but are **not enforced at runtime** because the application connects as a superuser with `BYPASSRLS`. See [IMPLEMENTATION_STATUS.md → Known issues](IMPLEMENTATION_STATUS.md#known-issues-register). Fix scheduled for Phase 01.

## 3. Target users and roles

| Intended user | Actual role value in code (`Role` enum, `identity/models.py:29`) |
|---|---|
| Student | `student` |
| Training & Placement (T&P) administrator | `tnp_admin` |
| Recruiter | `recruiter` |
| Assessor | `assessor` |
| University administrator | `university_admin` |

Earlier design docs used `platform_admin`, `tenant_admin`, `verifier`. **Those names do not exist in code.** Mapping (design → code) is *proposed, not decided*: `tenant_admin`≈`tnp_admin`/`university_admin`, `verifier`≈`assessor`; there is no `platform_admin`.

## 4. Actual technology stack (verified from lockfiles / config)

| Layer | Verified |
|---|---|
| Frontend | React 18.3, TypeScript 5.7, Vite 5.4 (*transitive dependency*, KI-16), Tailwind CSS 3.4, shadcn/ui pattern (3 components: Button, Card, Badge), React Router 7, Vitest, ESLint, npm |
| Backend | Python 3.12, FastAPI 0.165, Pydantic 2.14 (+ pydantic-settings), SQLAlchemy 2.1 async + asyncpg, Alembic 1.20, PyJWT, pwdlib (Argon2), uvicorn, uv, Ruff, pytest (+ pytest-asyncio, httpx) |
| Database | PostgreSQL 16 (`postgres:16-alpine`), RLS policies (not runtime-enforced, KI-01) |
| Infra | Docker, Docker Compose, GitHub Actions (2 workflows) |
| **Not present** | Redis, task queue, LLM/ML libraries, vector DB, GitHub client, email, mypy, Docker CI job |

## 5. Actual architecture

```
Browser ──► Vite dev server :5173 ──proxy /api, /health──► FastAPI :8000 ──asyncpg──► PostgreSQL :5432
(prod target: nginx :80 serving the build and proxying /api, /health — untested)
```

Backend is a **modular monolith**: `router → service → repository → models`, with `core/` for cross-cutting concerns. Implemented modules: `identity`, `students`. All other modules in [ARCHITECTURE.md](ARCHITECTURE.md) are PLANNED.

**Request security flow** (`backend/app/modules/identity/dependencies.py`):

1. `get_current_auth` (`:108`): read `placeme_access` cookie → verify CSRF header on mutating methods → decode JWT → load refresh session by `sid` (must be unrevoked/unexpired) → load active user → bind `app.current_user_id` for the transaction.
2. `get_tenant_context` (`:196`): tenant = `X-Tenant-ID` header or JWT `tid`; **membership is re-read from the DB**; bind `app.current_tenant_id` for the transaction.
3. `require_roles(...)` (`:244`): compare the DB-derived role to the allowed set.

## 6. Repository structure

```
PlaceMe/
├── CLAUDE.md                     Instructions for AI coding agents (read first)
├── README.md                     Concise quickstart → points here
├── docker-compose.yml            Dev stack (postgres, backend, frontend)
├── docker-compose.prod.yml       Prod override (untested)
├── .env.example                  Env template (names only; real .env is untracked)
├── scripts/smoke_check.sh        curl health checks against running stack
├── .github/workflows/            ci-backend.yml, ci-frontend.yml
├── backend/
│   ├── app/
│   │   ├── main.py               App factory `create_app()`; CORS, request-id middleware, routers
│   │   ├── core/                 config, database, security, exceptions (RFC 7807), logging
│   │   ├── api/health.py         /health/live, /health/ready
│   │   ├── modules/identity/     models, repository, service, router, schemas, dependencies
│   │   ├── modules/students/     models, repository, service, router, schemas
│   │   ├── shared/base_model.py  UUID PK, timestamp, tenant mixins
│   │   └── scripts/seed_demo.py  Demo tenants + users (dev only)
│   ├── alembic/versions/         0001, 0002, 0003
│   ├── tests/                    test_auth_tenancy.py, test_health.py, conftest.py
│   ├── pyproject.toml, uv.lock
│   └── Dockerfile                targets: dev, prod
├── frontend/
│   ├── src/main.tsx, App.tsx     Entry + routes
│   ├── src/lib/api-client.ts     fetch wrapper (cookies + CSRF), typed auth calls
│   ├── src/features/auth/        AuthContext, ProtectedRoute
│   ├── src/pages/                Login, Register, RoleDashboard, SystemStatus, Unauthorized (DashboardPage unused)
│   ├── src/components/           layout/AppShell, BackendStatusBadge, ui/ (button, card, badge)
│   ├── src/App.test.tsx          4 tests
│   └── Dockerfile, nginx.conf    targets: dev, prod
└── docs/                         See §16
```

## 7. Entry points

| What | Where |
|---|---|
| Backend app | `backend/app/main.py` → `app = create_app()`; served by `uvicorn app.main:app` |
| Migrations | `backend/alembic/env.py` (async; URL from `Settings`) |
| Seed | `python -m app.scripts.seed_demo` (refuses `APP_ENV=production`) |
| Frontend | `frontend/src/main.tsx` → `App.tsx` (`AppRoutes`) |
| API client | `frontend/src/lib/api-client.ts` |

## 8. Database and migrations

| Migration | Effect |
|---|---|
| `0001_initial_baseline` | Empty baseline |
| `0002_identity_and_tenant_rls` | Creates `tenants`, `users`, `tenant_memberships`, `refresh_sessions`, `student_profiles`; enables **and forces** RLS with one policy each on `tenant_memberships` and `student_profiles` |
| `0003_rls_app_role` | Creates `placeme_app` (**NOLOGIN**, non-superuser) and grants CRUD on existing tables |

- `tenants`, `users`, `refresh_sessions` have **no** RLS (global by design).
- Policies compare `tenant_id` to `current_setting('app.current_tenant_id', true)`; `tenant_memberships` also allows rows where `user_id = app.current_user_id`.
- Context is set with `set_config(..., true)` (transaction-local) — safe for pooled connections.
- The real table list, columns and constraints are in [DATABASE_SCHEMA.md §0](DATABASE_SCHEMA.md).

## 9. Authentication and tenant model

- Users are **global**; a **membership** (`tenant_id`, `user_id`, `role`, `status`) links a user to a college with a role. Unique on `(tenant_id, user_id, role)`.
- Cookies: `placeme_access` (JWT, 15 min default), `placeme_refresh` (opaque, hashed in DB, 7 days, path `/api/v1/auth`), `placeme_csrf` (readable; echoed as `X-CSRF-Token`).
- Login picks the first membership unless `tenant_slug` is supplied; `switch-tenant` revokes the old session and issues a new one.
- Self-registration creates a **student** membership + profile in any active tenant by slug (**KI-03**).

## 10. API overview

13 implemented operations (health ×2, tenants ×1, auth ×6, students ×4). Full tables: [API_CONTRACT.md §0](API_CONTRACT.md). Live source of truth: `http://localhost:8000/openapi.json`. Everything else in that document is PLANNED.

## 11. Local development

```bash
cp .env.example .env            # then set strong POSTGRES_PASSWORD and a random JWT_SECRET (>= 32 chars)
docker compose up -d --build
docker compose exec -T backend uv run alembic upgrade head
docker compose exec -T backend uv run python -m app.scripts.seed_demo   # dev only; accounts in DEVELOPMENT_GUIDE.md
docker compose ps
```

URLs: frontend `http://localhost:5173` · liveness `:8000/health/live` · readiness `:8000/health/ready` · Swagger `:8000/docs`.

Safe stop: `docker compose down`. **Never** `docker compose down -v` unless you intend to destroy the database volume (`placeme_postgres_data`).

Migrations and seeding are **manual** steps; they are not run by container start-up.

## 12. Testing commands

Full procedure and safety rules: [TESTING_STRATEGY.md](TESTING_STRATEGY.md).

```bash
docker compose exec -T backend ruff check .
docker compose exec -T backend ruff format --check .
npm --prefix frontend run lint && npm --prefix frontend run typecheck && npm --prefix frontend test && npm --prefix frontend run build
```

> ⚠ **Do not run the live-DB backend tests (`RUN_LIVE_DB_TESTS=1`) against your dev database** — the integration test inserts tenants/users and does not clean up (KI-11). Use the throwaway-database procedure in the testing strategy.

## 13. Environment variables (names only — never commit or paste values)

`APP_NAME`, `APP_ENV`, `LOG_LEVEL`, `CORS_ORIGINS`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DATABASE_URL`, `JWT_SECRET`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `COOKIE_SECURE`, `VITE_API_BASE_URL`, `VITE_PROXY_TARGET`.
Also read by code but not in `.env.example`: `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_ECHO` (`core/config.py`), `DEMO_SEED_PASSWORD` (seed script), `RUN_LIVE_DB_TESTS` (tests).
Planned-only (not present): `TOKEN_ENCRYPTION_KEY`, `GITHUB_*`.

## 14. Current known issues

Authoritative list: [IMPLEMENTATION_STATUS.md → Known issues register](IMPLEMENTATION_STATUS.md#known-issues-register) (KI-01 … KI-21). The ones that gate further development:

- **KI-01 / KI-02 (P0):** RLS not enforced at runtime; runtime role is a superuser.
- **KI-03 (P1):** open self-registration into any college.
- **KI-04 (P1):** multi-role-per-tenant membership lookup can fail with a 500.
- **KI-05 (P1):** student-profile creation lacks ownership/validation checks.
- **KI-06 (P1):** no audit log.
- **KI-11 (P2):** documented test command pollutes the dev DB.

## 15. Important engineering contracts

Summarised; binding text in [ENGINEERING_CONTRACTS.md](ENGINEERING_CONTRACTS.md):

- Tenant-owned rows carry `tenant_id`; RLS must be exercised by a **non-superuser runtime role**; missing tenant context fails safe.
- JWT claims never replace DB-backed membership checks. No tokens in browser storage.
- Evidence **review status** ≠ competency **state** (Claimed → Observed → Evidence-linked → Verified → Expired). Nothing is `Verified` because a technology name appears in a repo.
- Schema changes only via Alembic; tenant-sensitive features need isolation tests run as the runtime role.
- Docs updated in the same phase; history is append-only.

## 16. Current phase and next approved work

- **Current phase:** **Phase 00 — Project governance & documentation** (this documentation system). Complete pending human review; see [PHASES/PHASE_00_BASELINE.md](PHASES/PHASE_00_BASELINE.md).
- **Next approved work:** **None.** [Phase 01 — Foundation & security hardening](PHASE_PLAN.md) is a *working proposal*, **not approved and not started**. Wait for explicit approval.
- Working direction (proposal): harden security → build **Demo Zero** (Student Profile → Evidence → Target Role → Deterministic Skill Matching → Explainable Gaps → Practical Proof Recommendations). GitHub integration, ML, RAG and agents are later, unapproved work.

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
| [ARCHITECTURE.md](ARCHITECTURE.md) | Actual (§0) + planned architecture | Mixed — see banner |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | Actual (§0) + planned schema | Mixed — see banner |
| [API_CONTRACT.md](API_CONTRACT.md) | Actual (§0) + planned API | Mixed — see banner |
| [DEVELOPMENT_GUIDE.md](DEVELOPMENT_GUIDE.md) | Docker, workflow, demo accounts | Mixed — see banner |

## 18. Recommended onboarding order

1. `README.md` → 2. this file → 3. `IMPLEMENTATION_STATUS.md` → 4. `ENGINEERING_CONTRACTS.md` → 5. `PHASE_PLAN.md` + latest `PHASES/` report → 6. `DECISIONS.md` → 7. `TESTING_STRATEGY.md` → 8. `DEVELOPMENT_GUIDE.md` (run the stack) → 9. `API_CONTRACT.md §0`, `DATABASE_SCHEMA.md §0`, `ARCHITECTURE.md §0` → 10. `PROJECT_HISTORY.md` (context, not instructions).
