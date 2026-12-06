# CLAUDE.md — Instructions for coding agents working on PlaceME

PlaceME is a multi-tenant (one tenant per college) modular monolith: FastAPI + SQLAlchemy async + Alembic + PostgreSQL 16 (RLS) backend, React + TypeScript + Vite frontend, Docker Compose, GitHub Actions. **Today it is a hardened auth, multi-tenancy and audit foundation only** — most product features in the docs are PLANNED, not implemented.

## Before you do anything

1. `git status --short --branch` — you should be on **`mehul`** (the single long-lived development branch). Know the state; never discard others' changes.
2. Read, in order: `docs/PROJECT_CONTEXT.md` → `docs/IMPLEMENTATION_STATUS.md` → `docs/PHASE_PLAN.md` (and the latest file in `docs/PHASES/`) → `docs/ENGINEERING_CONTRACTS.md`.
3. Confirm which phase is **approved**. Only work inside it. **Never silently begin another phase.** If nothing is approved, ask.
4. Inspect the relevant source and tests before designing. Source code and migrations outrank documentation (see contracts §1).

## Rules

- **Scope:** do the approved phase only; no unrelated refactors; preserve existing APIs unless a documented change is required; reuse the existing `router → service → repository → models` layering.
- **Tenant isolation:** the API connects only as `placeme_app` (no superuser, no BYPASSRLS — a connection guard enforces this; never disable it). Every new table must be classified (ADR-0011), get RLS where it holds tenant/user data, and receive **explicit** grants in its migration (update `EXPECTED_APP_PRIVILEGES` in `tests/test_db_roles.py`). Set RLS context only in auth dependencies/services, never inside repository functions; verify tenant/role against `tenant_memberships` before binding context. Tenant/role come from DB membership, never from JWT claims.
- **Multiple roles:** a user may hold several roles per college; always resolve and check the **active role** (`TenantContext.role`), never "any role the user has".
- **Audit:** record security/decision events with `record_event()` inside the same transaction, before commit; never put secrets or request bodies in metadata; `audit_logs` is append-only. Anonymous, state-free rejections (e.g. disabled registration, throttled login) go to the structured application log, not `audit_logs` (ADR-0015).
- **Evidence ≠ competency:** keep evidence review status and competency state separate; nothing becomes *Verified* from a technology name alone.
- **Database:** schema changes only via new Alembic migrations (never edit merged ones); migrations run as `placeme_migrator` → `SET ROLE placeme_owner` (`MIGRATION_DATABASE_URL`) **only in the one-shot `migrate` Compose service** — never give the migrator credential to the API container; revision IDs must fit `alembic_version.version_num` (≤ 32 chars); functions created by `placeme_owner` are not executable by PUBLIC, so grant `EXECUTE` explicitly; roles are created only by `scripts/db/provision_roles.sh`; take a `pg_dump -Fc` backup (outside the repo) before role/privilege/policy changes; document rollback.
- **Secrets:** never print, commit or paste `.env` values; refer to variable *names* only. `.env.example` holds only invalid `CHANGE_ME_*` placeholders (the repository is public); no code may fall back to a hardcoded credential. Give each container only the variables it needs (no `env_file`); keep dev ports bound to `127.0.0.1`.
- **Security claims:** RLS protects against unscoped queries, not arbitrary SQL as `placeme_app`; audit logs are append-only against the runtime role, not immutable. Do not overstate either.
- **Dangerous operations:** do not run `docker compose down -v`, drop/truncate/reset databases, or `alembic downgrade` on the dev DB. **Never run `RUN_LIVE_DB_TESTS=1` tests against the dev database** — use an isolated throwaway DB (`docs/TESTING_STRATEGY.md §4`).
- **Git (permanent rules):** `main` is stable; **all phases happen on `mehul`** — never create per-phase branches; each completed phase gets its own commit, made and pushed to `origin/mehul` **only after human review/approval**; stage files explicitly (never `git add .`); never force-push, rebase/amend teammate history, or merge into `main` without explicit approval; never commit `.env`, backups, credentials or caches. Do not switch branches unless asked.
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

- Stack run: `docker compose up -d --build`; provision roles: `./scripts/db/provision_roles.sh`; migrate: `docker compose --profile tools run --rm migrate`; seed (dev only, needs `DEMO_SEED_PASSWORD`): `docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo`. All manual. Live-DB tests: `docs/TESTING_STRATEGY.md §4` (disposable DB; `TEST_ADMIN_DATABASE_URL` required — skips fail the run).
- Backend code: `backend/app/` (`core/`, `modules/identity`, `modules/students`); tests `backend/tests/`. Frontend: `frontend/src/`.
- Roles in code: `student`, `tnp_admin`, `recruiter`, `assessor`, `university_admin` (design docs' `tenant_admin`/`verifier`/`platform_admin` do not exist). Self-registration is disabled (`ALLOW_PUBLIC_REGISTRATION=false`).
- Live API truth: `http://localhost:8000/openapi.json`. Docs marked PLANNED are not implemented.
- Lint/test commands and their last recorded results: `docs/TESTING_STRATEGY.md`.
