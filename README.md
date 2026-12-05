# PlaceME — Agentic Placement Intelligence Platform

PlaceME is **intended** to be a multi-tenant modular monolith that turns student evidence into evidence-backed competency profiles, identifies skill gaps against job requirements, recommends practical proof-generating pathways and supports auditable campus-placement workflows.

> **Current status (2026-12-05):** an authentication and multi-tenancy **foundation**. Evidence, competency, skill-gap, learning, assessment, placement and AI features are **not implemented** — the five role dashboards are placeholders. PostgreSQL RLS policies exist but are **not yet enforced at runtime** (known critical issue KI-01, scheduled for Phase 01). See [Implementation Status](docs/IMPLEMENTATION_STATUS.md).

## Technology (verified)

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui components, React Router (`npm`)
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic (`uv`)
- **Database:** PostgreSQL 16
- **Infrastructure:** Docker, Docker Compose, GitHub Actions

## Quick start (local development)

Prerequisite: Docker Desktop (Compose v2).

```bash
cp .env.example .env        # set a strong POSTGRES_PASSWORD and a random JWT_SECRET (>= 32 chars). Never commit .env.
docker compose up -d --build
docker compose exec -T backend uv run alembic upgrade head                # manual step
docker compose exec -T backend uv run python -m app.scripts.seed_demo     # manual, dev only; accounts in docs/DEVELOPMENT_GUIDE.md
```

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Backend liveness / readiness | http://localhost:8000/health/live · http://localhost:8000/health/ready |
| API docs (Swagger) | http://localhost:8000/docs |

Stop safely with `docker compose down`. **`docker compose down -v` deletes the database volume.**

## Quality checks

```bash
docker compose exec -T backend ruff check .
docker compose exec -T backend ruff format --check .
npm --prefix frontend run lint && npm --prefix frontend run typecheck && npm --prefix frontend test && npm --prefix frontend run build
```

> ⚠ **Do not run the backend live-database tests (`RUN_LIVE_DB_TESTS=1 … pytest`) against your dev database.** The integration test writes tenants and users and does not clean up. Use the isolated throwaway-database procedure in [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) §4. (An earlier version of this README documented the unsafe command.)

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
