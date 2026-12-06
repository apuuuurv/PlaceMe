# PlaceME — Agentic Placement Intelligence Platform

PlaceME is **intended** to be a multi-tenant modular monolith that turns student evidence into evidence-backed competency profiles, identifies skill gaps against job requirements, recommends practical proof-generating pathways and supports auditable campus-placement workflows.

> **Current status (2026-12-06, Phase 01 + security remediation complete — hackathon demo candidate, not production-ready):** a hardened authentication, multi-tenancy and audit **foundation**. The API runs as a restricted database role with PostgreSQL Row-Level Security enforced and holds no migration or administrator credential; users can hold several roles per college; self-registration is disabled by default. Evidence, competency, skill-gap, learning, assessment, placement and AI features are **not implemented** — the role dashboards are placeholders. See [Implementation Status](docs/IMPLEMENTATION_STATUS.md).

## Technology (verified)

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui components, React Router (`npm`)
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic (`uv`)
- **Database:** PostgreSQL 16
- **Infrastructure:** Docker, Docker Compose, GitHub Actions

## Quick start (local development)

Prerequisite: Docker Desktop (Compose v2).

```bash
cp .env.example .env && chmod 600 .env   # replace EVERY CHANGE_ME_* value (admin/runtime/migrator passwords,
                                         # JWT_SECRET, DEMO_SEED_PASSWORD). The repo is public; never commit .env.
docker compose up -d --build                                    # ports bound to 127.0.0.1 only
./scripts/db/provision_roles.sh                                 # create DB roles (runs as the DB admin; idempotent)
docker compose --profile tools run --rm migrate                 # migrations (one-shot service, placeme_migrator)
docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo   # dev only; accounts in docs/DEVELOPMENT_GUIDE.md §8
```

The API container never receives the migrator credential, so migrations and seeding run only in the one-shot `migrate` service (Compose profile `tools`), which exits afterwards.

> **Upgrading an environment created before Phase 01?** Your existing database volume keeps its old roles. Back up first, then follow [docs/DEVELOPMENT_GUIDE.md §0.3](docs/DEVELOPMENT_GUIDE.md) (extend `.env`, provision roles, recreate the containers, migrate with the `migrate` service). The API refuses to run as a superuser. If your `.env` still has the formerly published example values, rotate them as described in §0.6.

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 (or http://127.0.0.1:5173) |
| Backend liveness / readiness | http://localhost:8000/health/live · http://localhost:8000/health/ready |
| API docs (Swagger) | http://localhost:8000/docs |

Stop safely with `docker compose down`. **`docker compose down -v` deletes the database volume.**

## Quality checks

```bash
docker compose exec -T backend ruff check .
docker compose exec -T backend ruff format --check .
npm --prefix frontend run lint && npm --prefix frontend run typecheck && npm --prefix frontend test && npm --prefix frontend run build
```

> ⚠ **Backend database tests (`RUN_LIVE_DB_TESTS=1`) must run against a disposable database** — see [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) §4. The test suite refuses to run against the dev database name `placeme`. (An earlier version of this README documented an unsafe command.)

## Documentation

Start with **[docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md)**.

| Document | Purpose |
|---|---|
| [CLAUDE.md](CLAUDE.md) | Rules for AI coding agents |
| [Project context](docs/PROJECT_CONTEXT.md) | Handoff: what exists, how it works, how to run it |
| [Implementation status](docs/IMPLEMENTATION_STATUS.md) | Feature matrix and known-issues register |
| [Phase plan](docs/PHASE_PLAN.md) | Working (unapproved) plan |
| [Engineering contracts](docs/ENGINEERING_CONTRACTS.md) | Non-negotiable rules |
| [Decisions](docs/DECISIONS.md) | Decision index and ADRs |
| [Testing strategy](docs/TESTING_STRATEGY.md) | What was actually run; safe test procedures |
| [Project history](docs/PROJECT_HISTORY.md) | Append-only chronology and corrections |
| [Architecture](docs/ARCHITECTURE.md) · [Database schema](docs/DATABASE_SCHEMA.md) · [API contract](docs/API_CONTRACT.md) · [Development guide](docs/DEVELOPMENT_GUIDE.md) | Actual (§0) and planned design |

## Troubleshooting

- **`/health/ready` returns 503:** check `docker compose ps`; `DATABASE_URL` must match `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`.
- **Frontend cannot reach `/api` or `/health`:** `VITE_PROXY_TARGET` must be `http://backend:8000` in Compose (or `http://localhost:8000` when running Vite on the host).
- **Port 5432, 8000 or 5173 in use:** stop the conflicting service or change `POSTGRES_PORT`.
- **Not reachable from another device:** by design — dev ports are bound to `127.0.0.1`.
- **`alembic` fails inside `backend` with "MIGRATION_DATABASE_URL must be configured":** expected; use `docker compose --profile tools run --rm migrate …`.
- **Login returns 429:** too many failed sign-ins for that email/address; wait for `Retry-After` seconds (or restart the backend in development).
