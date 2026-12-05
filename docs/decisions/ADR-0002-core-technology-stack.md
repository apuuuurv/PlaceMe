# ADR-0002 — Core technology stack

- **Status:** Accepted
- **Provenance:** Retrospective (verified present in `pyproject.toml`, `package.json`, lockfiles, compose and workflows)
- **Date:** 2026-12-05
- **Related phases:** all

## Context
The project README and blueprint declare a "fixed stack". Phase 00 verified each item against the repository.

## Decision
| Choice | Verified in |
|---|---|
| PostgreSQL 16 (`postgres:16-alpine`) as the primary database | `docker-compose.yml`, CI service container |
| FastAPI, Pydantic v2, SQLAlchemy 2 async (asyncpg), Alembic, uv (Python 3.12) | `backend/pyproject.toml`, `uv.lock` |
| React 18 + TypeScript + Vite + Tailwind + shadcn/ui pattern + React Router, npm | `frontend/package.json`, lockfile |
| Docker Compose for local development | `docker-compose.yml` |
| GitHub Actions for CI | `.github/workflows/ci-backend.yml`, `ci-frontend.yml` |

## Alternatives considered
Not recorded historically.

## Reasons
Not recorded historically; the blueprint cites PostgreSQL features (RLS, JSONB, UUID) as the reason for rejecting SQLite in tests (`DEVELOPMENT_GUIDE.md §5`).

## Consequences and trade-offs
- `vite` is only a transitive dependency (KI-16).
- Only 3 shadcn components exist; the "shadcn/ui" claim is accurate only as a pattern.
- Compose is local-development oriented; the production override is untested (KI-15).
- No Redis/queue/ML libraries in the stack (consistent with deferred phases).
