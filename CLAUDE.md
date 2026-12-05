# CLAUDE.md — Instructions for coding agents working on PlaceME

PlaceME is a multi-tenant (one tenant per college) modular monolith: FastAPI + SQLAlchemy async + Alembic + PostgreSQL 16 (RLS) backend, React + TypeScript + Vite frontend, Docker Compose, GitHub Actions. **Today it is an auth + multi-tenancy foundation only** — most product features in the docs are PLANNED, not implemented.

## Before you do anything

1. `git branch --show-current` and `git status` — know the state; never discard others' changes.
2. Read, in order: `docs/PROJECT_CONTEXT.md` → `docs/IMPLEMENTATION_STATUS.md` → `docs/PHASE_PLAN.md` (and the latest file in `docs/PHASES/`) → `docs/ENGINEERING_CONTRACTS.md`.
3. Confirm which phase is **approved**. Only work inside it. **Never silently begin another phase.** If nothing is approved, ask.
4. Inspect the relevant source and tests before designing. Source code and migrations outrank documentation (see contracts §1).

## Rules

- **Scope:** do the approved phase only; no unrelated refactors; preserve existing APIs unless a documented change is required; reuse the existing `router → service → repository → models` layering.
- **Tenant isolation:** tenant-owned tables get `tenant_id` + RLS; RLS must be exercised by a **non-superuser runtime role**; missing context must fail closed. Auth tenant/role comes from DB membership, never from JWT claims. (Today KI-01 means the runtime role bypasses RLS — do not claim isolation is DB-enforced until Phase 01 fixes it.)
- **Evidence ≠ competency:** keep evidence review status and competency state separate; nothing becomes *Verified* from a technology name alone.
- **Database:** schema changes only via new Alembic migrations (never edit merged ones); migrations run as the owner role; document rollback.
- **Secrets:** never print, commit or paste `.env` values; refer to variable *names* only.
- **Dangerous operations:** do not run `docker compose down -v`, drop/truncate/reset databases, or `alembic downgrade` on the dev DB. **Never run `RUN_LIVE_DB_TESTS=1` tests against the dev database** — use an isolated throwaway DB (`docs/TESTING_STRATEGY.md §4`).
- **Git:** do not commit, push, rebase, reset or switch branches unless the user explicitly asks.
- **Honesty:** use the status labels (DONE / PARTIAL / SCAFFOLDED / MOCKED / PLANNED / NOT IMPLEMENTED / UNVERIFIED). Report test results only if you ran them, with exact commands and counts. Report failures plainly.

## Workflow for every phase

**Before:** branch/status check → read context & previous phase notes → inspect source/tests → write acceptance criteria → identify dependencies and migration risks.
**During:** stay in scope → write tests alongside code → update contracts/docs when behaviour changes → record decisions as ADRs (`docs/decisions/`).
**After:** run backend ruff + pytest (isolated DB) and frontend lint/typecheck/test/build; test migrations on a fresh DB; security/isolation checks; inspect `git diff`; then update **every** affected doc:
- append a record to `docs/PROJECT_HISTORY.md` (append-only; corrections are new records),
- update `docs/IMPLEMENTATION_STATUS.md` and `docs/PROJECT_CONTEXT.md`,
- update `API_CONTRACT.md §0` / `DATABASE_SCHEMA.md §0` / `ARCHITECTURE.md §0` / `DECISIONS.md` as needed,
- write the phase report in `docs/PHASES/` from `docs/TEMPLATES/PHASE_COMPLETION_TEMPLATE.md`.
A phase is **DONE** only when its acceptance criteria are verified. Then **stop and wait for human review.**

## Handy facts (verify before relying on them)

- Stack run: `docker compose up -d --build`; migrate: `docker compose exec -T backend uv run alembic upgrade head`; seed (dev only): `… uv run python -m app.scripts.seed_demo`. Migrations/seed are manual.
- Backend code: `backend/app/` (`core/`, `modules/identity`, `modules/students`); tests `backend/tests/`. Frontend: `frontend/src/`.
- Roles in code: `student`, `tnp_admin`, `recruiter`, `assessor`, `university_admin` (design docs' `tenant_admin`/`verifier`/`platform_admin` do not exist).
- Live API truth: `http://localhost:8000/openapi.json`. Docs marked PLANNED are not implemented.
- Lint/test commands and their last recorded results: `docs/TESTING_STRATEGY.md`.
