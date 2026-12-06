# PlaceME — Development Guide, Docker Architecture & Team Workflow

> ## ⚠ STATUS (reconciled in Phase 00, 2026-12-05)
> Sections 1–8 are the teammate's original guide, preserved. Several statements describe **intended** practice or files that **do not exist**; they are annotated inline with *Phase 00 note*. **§0 below is the verified, actual workflow.**

## 0. Actual local workflow (verified, Phase 01 + remediation 2026-12-06)

### 0.1 Database roles in one paragraph
The Postgres image creates one **administrator** superuser (`POSTGRES_USER`). Since Phase 01 the application never uses it. `scripts/db/provision_roles.sh` (run as that administrator) creates `placeme_owner` (owns the schema, cannot log in), `placeme_migrator` (Alembic/seed; may `SET ROLE placeme_owner`) and `placeme_app` (the only role FastAPI uses; no superuser, no BYPASSRLS). **Credential placement:** the `backend` (API) container receives only the runtime `DATABASE_URL`; the one-shot **`migrate`** service (Compose profile `tools`) is the only service that receives `MIGRATION_DATABASE_URL`; `postgres` receives only `POSTGRES_DB/USER/PASSWORD`. See [ADR-0006](decisions/ADR-0006-separate-runtime-and-migration-db-roles.md). **Changing `POSTGRES_USER`/`POSTGRES_PASSWORD` in `.env` does not change roles in an existing volume** — the image's init scripts only run on an empty data directory; provisioning is always explicit.

### 0.2 Fresh clone (empty database volume)

```bash
cp .env.example .env && chmod 600 .env
# Replace EVERY CHANGE_ME_* value (the repository is public; the API, seed and provisioning
# script refuse the placeholders). App and migrator passwords must differ (>= 32 chars):
#   python3 -c "import secrets; print(secrets.token_hex(32))"
# DEMO_SEED_PASSWORD: >= 12 chars with upper, lower and digit, e.g.
#   python3 -c "import secrets; print(secrets.token_urlsafe(24))"   (retry until it has a digit)
docker compose up -d --build                                    # postgres, backend, frontend (127.0.0.1 only)
./scripts/db/provision_roles.sh                                 # as the DB administrator
docker compose --profile tools run --rm migrate                 # alembic upgrade head as placeme_migrator → placeme_owner
docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo   # dev only
docker compose ps                                               # all healthy
```

Other one-shot tool commands (the container exits and is removed afterwards):

```bash
docker compose --profile tools run --rm migrate alembic current
docker compose --profile tools run --rm migrate alembic heads
docker compose --profile tools run --rm migrate alembic check
docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo --reset-passwords   # demo accounts → current DEMO_SEED_PASSWORD
```

`docker compose exec backend alembic …` **no longer works by design**: the API container has no migrator credential (ADR-0006 update).

### 0.3 Upgrading an existing pre-Phase-01 environment (what was done on 2026-12-05)

> *Historical record.* Steps 6–7 used `docker compose exec -T backend …`, which stopped working in the remediation; today use `docker compose --profile tools run --rm migrate` and `… migrate python -m app.scripts.seed_demo`. Environments upgraded this way must also follow §0.6.

1. **Back up** (outside the repo): `docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > ~/placeme-backups/placeme_<ts>.dump` and `pg_dumpall --roles-only` likewise; `chmod 600`; check the dump with `pg_restore --list`. Copy `.env` to the backup folder too.
2. **Extend `.env` in place** (keep every existing entry): add `POSTGRES_APP_PASSWORD`, `POSTGRES_MIGRATOR_PASSWORD` (distinct, high-entropy), set `DATABASE_URL=postgresql+asyncpg://placeme_app:<app pw>@postgres:5432/<db>`, add `MIGRATION_DATABASE_URL=postgresql+asyncpg://placeme_migrator:<migrator pw>@postgres:5432/<db>`, `MIGRATION_DB_ROLE=placeme_owner`, `ALLOW_PUBLIC_REGISTRATION=false`, `VITE_ENABLE_SELF_REGISTRATION=false`. URL-encode passwords if they contain special characters (hex passwords need no encoding).
3. `docker compose config -q` (validates the required variables).
4. `./scripts/db/provision_roles.sh` — creates the roles, sets their passwords, and transfers ownership of the existing tables to `placeme_owner`.
5. `docker compose up -d --no-deps backend frontend` — recreates only the app containers with the new environment (the Postgres container and volume are untouched).
6. `docker compose exec -T backend uv run alembic upgrade head` — applies `0004` as the migrator.
7. `docker compose exec -T backend uv run python -m app.scripts.seed_demo` — idempotent; adds the multi-role demo account.
8. Verify: `curl -s localhost:8000/health/ready` → `ready`; as the administrator, `SELECT usename, application_name FROM pg_stat_activity WHERE datname = current_database();` shows the API as `placeme_app` / `placeme-api`.

### 0.4 Rollback
- Code: revert the Phase 01 commit (or discard the uncommitted changes) and restore the old `.env` from the backup.
- Schema: `docker compose exec -T backend uv run alembic downgrade 0003_rls_app_role` (as the migrator) restores the 0003 grants and policies but **drops `audit_logs` and its records** and the `active_role` column. Roles created by provisioning remain (harmless). With an old `.env` the app reconnects as the superuser (the pre-Phase-01 insecure state).
- Full restore: `pg_restore --clean --if-exists` from the dump into the database (destructive; administrator only).
- **Remediation (0005):** `docker compose --profile tools run --rm migrate alembic downgrade 0004_role_separation_rls_audit` restores the 0004 membership INSERT policy and the built-in function default (no data loss) — **take a backup first and do not do this casually on the dev DB**. Compose/settings changes are reverted with the code. A rotated administrator password cannot be "un-rotated" from Git (the old one is public); restore from `~/placeme-backups/*.roles.sql` only if you must.

### 0.5 Day-to-day
- Frontend `http://localhost:5173`, backend `http://localhost:8000` (`/docs`, `/health/ready`). Since the remediation all three host ports (5432, 8000, 5173) are bound to **`127.0.0.1` only** — other machines on the network cannot reach them (IPv4 loopback only; `::1` is not bound). To expose a port deliberately, change the binding in a local override file, never in the shared `docker-compose.yml`. `docker compose down` is safe; **`docker compose down -v` deletes the database volume**.
- Source is bind-mounted (hot reload); `.venv`/`node_modules` live in named volumes. **No service uses `env_file`**: each receives only the variables listed in `docker-compose.yml`, so neither the administrator password nor the migrator credential enters the API container, and PostgreSQL never sees `JWT_SECRET` or the URLs.
- If the backend refuses to start serving data with `PrivilegedDatabaseRoleError` / `/health/ready` = 503, `DATABASE_URL` points at a superuser or BYPASSRLS role — fix the URL, never disable the guard.
- Demo accounts: §8 (plus `multirole@northbridge.demo`, roles `tnp_admin` + `assessor`); password = your local `DEMO_SEED_PASSWORD`. Self-registration is disabled by default.
- **Login throttling:** after 10 failed sign-ins for one email or 30 from one client address within 15 minutes, `/auth/login` answers `429` until the window ends. Behind the Vite proxy every browser shares the proxy's address. Restarting the backend clears the counters (in-process limiter, ADR-0015).

### 0.6 Credential rotation (performed 2026-12-06; repeat if a secret leaks)

Never put a secret on a command line, in shell history or in logs.

- **`JWT_SECRET`:** generate `secrets.token_hex(32)`, write it into `.env` with an editor or a script that writes the file directly (keep mode 600), then `docker compose up -d backend`. All access tokens signed with the old value stop verifying immediately; refresh cookies are opaque database sessions (SHA-256 of a random token, not signed with `JWT_SECRET`), so a still-valid refresh session can obtain a new access token. Revoke sessions in the database if the old secret was abused.
- **PostgreSQL administrator (`POSTGRES_USER`):** editing `POSTGRES_PASSWORD` in `.env` alone does **nothing** for an existing volume. Change the role password in the database, then update `.env` to match. Prefer sending a SCRAM-SHA-256 verifier so the plaintext never reaches the server: compute it locally (PBKDF2-SHA256, 4096 iterations, per RFC 7677) and pipe `ALTER ROLE "<admin>" PASSWORD 'SCRAM-SHA-256$4096:…';` into `docker exec -i placeme-postgres psql -U "<admin>" -d "<db>" -f -` (stdin, not argv). Interactive alternative: `docker exec -it placeme-postgres psql -U <admin> -d <db>` then `\password <admin>` (psql hashes client-side). Verify the new password works and the old one fails over TCP (`host … scram-sha-256` rule; connections to `127.0.0.1` *inside* the container are `trust`).
- **Runtime / migrator passwords:** set new values for `POSTGRES_APP_PASSWORD` / `POSTGRES_MIGRATOR_PASSWORD` and the matching URLs in `.env`, rerun `./scripts/db/provision_roles.sh` (it sets both role passwords from `.env`), then `docker compose up -d backend`.
- **Demo accounts:** set a new `DEMO_SEED_PASSWORD`, then `docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo --reset-passwords`.
- Take and verify a `pg_dump -Fc` backup before any role change (§0.3 step 1).
- **Testing:** follow [TESTING_STRATEGY.md](TESTING_STRATEGY.md); live-DB tests run only against a disposable database.
- Full orientation: [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md). Agent rules: [`../CLAUDE.md`](../CLAUDE.md).

**Discrepancies between the original guide below and the repository**

| Original statement | Reality |
|---|---|
| `.env.example` includes `TOKEN_ENCRYPTION_KEY`, `GITHUB_*`, `JWT_SECRET=replace_with_…` | Actual `.env.example` has **no** encryption-key or GitHub variables (PLANNED, Phase 05); it adds `APP_NAME`, `VITE_PROXY_TARGET` and, since Phase 01, the role passwords, `MIGRATION_DATABASE_URL`, `MIGRATION_DB_ROLE`, registration flags and (remediation) `DEMO_SEED_PASSWORD`; every secret is an invalid `CHANGE_ME_*` placeholder |
| Backend runs `alembic upgrade head` via entrypoint | Migrations are a manual step in the one-shot `migrate` tools service, run as `placeme_migrator` after role provisioning |
| `backend/tests/unit/` and `backend/tests/integration/` | Tests are flat in `backend/tests/` |
| `uv run mypy app` | mypy is not configured |
| `ci-docker.yml`; CI runs `alembic check` and type checks | `ci-docker.yml` and type checks **do not exist**; `alembic check` was added to `ci-backend.yml` in Phase 01 |
| 3-person team, protected `main`, 1 required review, Conventional Commits, branch naming | **UNVERIFIED** — GitHub settings are not inspectable from the repo; all commits so far are by one author account and the history was squashed before push |
| Workstream ownership (Engineers A/B/C) | Historical team proposal; not enforced by the repo |

---

> **Team Size:** 3 Developers  
> **Container Stack:** Docker + Docker Compose  
> **Package Managers:** `uv` (`uv.lock`) for Python 3.12 | `npm` (`package-lock.json`) for React/TypeScript  
> **CI/CD:** GitHub Actions

---

## 1. Docker Compose Architecture

> *Phase 00 note:* implemented as described (compose services `postgres`, `backend`, `frontend`; prod override and multi-stage targets exist but are **untested**). Migrations are not automatic.


The local development stack mirrors production boundaries with three core services on an isolated bridge network (`placeme_net`):

```mermaid
flowchart LR
    Dev["Developer Browser (localhost:5173)"] --> Frontend["frontend (Node 22 + Vite)"]
    Frontend -->|"Proxy /api/* & /health/*"| Backend["backend (Python 3.12 + uv + FastAPI)"]
    Backend -->|"SQLAlchemy Async + Alembic"| DB[("postgres (PostgreSQL 16)")]
```

### Service Definitions (`docker-compose.yml` Blueprint)

| Service | Image / Build | Internal Port | Host Port | Responsibilities & Volumes |
|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` | `5432` | `5432` | Persistent volume `postgres_data`; healthcheck (`pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}`). *(Actual since the remediation: host binding `127.0.0.1:5432`; receives only `POSTGRES_DB/USER/PASSWORD`.)* |
| `backend` | `./backend/Dockerfile` (`python:3.12-slim` + `uv`) | `8000` | `8000` | Depends on `postgres` (`condition: service_healthy`). Runs `uv run alembic upgrade head` (via controlled entrypoint or explicit make/compose command) and `uvicorn app.main:app --reload`. *(Actual: migrations do **not** run here — they run in the separate `migrate` tools service; host binding `127.0.0.1:8000`.)* Mounts `./backend:/app` and preserves `/app/.venv` in an anonymous/named volume so host OS binaries never collide with container Linux wheels. |
| `frontend` | `./frontend/Dockerfile` (`node:22-alpine`) | `5173` | `5173` | Depends on `backend`. Runs Vite dev server (`npm run dev -- --host 0.0.0.0` inside the container) with proxy `/api` -> `http://backend:8000`. *(Actual host binding: `127.0.0.1:5173`.)* Mounts `./frontend:/app` and isolates `/app/node_modules` in a dedicated volume. |

### Why Volume Isolation Matters on macOS + Linux Teams
- Mounting `./backend:/app` and `./frontend:/app` directly would overwrite Linux-compiled `.venv` or `node_modules` with macOS/Windows host artifacts (or blank directories).
- Using separate container volumes (`/app/.venv`, `/app/node_modules`) ensures all 3 developers experience identical container builds regardless of host OS.
- Production `Dockerfile` targets use **multi-stage builds**: backend strips dev dependencies (`uv sync --frozen --no-dev`), and frontend builds static assets (`npm ci && npm run build`) served behind Nginx/reverse proxy.

---

## 2. Environment Configuration (`.env.example` Specification)

> *Phase 00 note:* the block below is the *original specification*; the real `.env.example` differs (see §0). Variable **names** actually used are listed in [PROJECT_CONTEXT.md §13](PROJECT_CONTEXT.md).


Never commit `.env` or real secrets. A root `.env.example` template will document all required keys with safe local placeholders:

```dotenv
# Application
APP_ENV=development
LOG_LEVEL=INFO
CORS_ORIGINS=http://localhost:5173

# PostgreSQL 16
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
POSTGRES_DB=placeme
POSTGRES_USER=placeme
POSTGRES_PASSWORD=placeme_dev_password_change_me
DATABASE_URL=postgresql+asyncpg://placeme:placeme_dev_password_change_me@postgres:5432/placeme

# Auth & Encryption (generate unique random values locally)
JWT_SECRET=replace_with_64_char_random_hex
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
COOKIE_SECURE=false
TOKEN_ENCRYPTION_KEY=replace_with_32_byte_url_safe_base64_fernet_key

# GitHub Integration (Server-side only; optional until M4)
GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
GITHUB_APP_ID=
GITHUB_WEBHOOK_SECRET=
GITHUB_REDIRECT_URI=http://localhost:8000/api/v1/integrations/github/callback

# Frontend (Vite public vars only — NEVER place secrets here)
VITE_API_BASE_URL=/api/v1
```

> **Rule:** `VITE_*` variables are embedded in client JavaScript bundles. Only non-sensitive config may ever carry the `VITE_` prefix.

---

## 3. Dependency Management Rules

### Backend (`uv` + `uv.lock`)
- Initialize and manage dependencies exclusively with `uv`:
  - Add runtime dependency: `cd backend && uv add <package>`
  - Add dev dependency: `cd backend && uv add --dev <package>`
  - Sync from lockfile: `cd backend && uv sync --frozen`
- **Commit both `backend/pyproject.toml` and `backend/uv.lock`.** Docker and CI always run with `--frozen` so builds are deterministic.

### Frontend (`npm` + `package-lock.json`)
- Manage packages exclusively with `npm`:
  - Add dependency: `cd frontend && npm install <package>`
  - CI & Docker clean install: `cd frontend && npm ci`
- **Commit both `frontend/package.json` and `frontend/package-lock.json`.**

---

## 4. GitHub Collaboration Workflow (3-Member Team)

> *Phase 00 note:* process proposal — **UNVERIFIED** (see §0). Additionally, the repo now requires the phase workflow in [`../CLAUDE.md`](../CLAUDE.md) and [TEMPLATES/PHASE_COMPLETION_TEMPLATE.md](TEMPLATES/PHASE_COMPLETION_TEMPLATE.md). The PR checklist item "Tenant isolation (`tenant_id` + RLS test) verified" must be satisfied **as the runtime role** (EC-TST-2).


### Workstream Ownership (Modular Monolith Friendly)
Splitting by **vertical domain slices** minimizes merge conflicts while keeping everyone full-stack or specialized:
- **Engineer A (Platform, Trust & Hiring Core):** `identity`, `tenants`, `governance` (consents/audit), `drives`, `eligibility_rule_versions`, `recruiter`.
- **Engineer B (Competency, GitHub & Intelligence):** `students`, `github_integration`, `taxonomy`, `evidence`, `job_roles`, `skill_gap`, `assessments`, `analytics`.
- **Engineer C (Frontend Architecture & UX Flows):** React Router shell, `shadcn/ui` component system, Auth/Tenant context, Student/Verifier/Recruiter/Admin portals, API client & Vitest suite.

*(Workstreams can rotate per milestone; each backend PR owns its Alembic migration sequence cleanly.)*

### Branching & Pull Request Protocol (GitHub Flow)
1. **`main` is protected:** No direct pushes to `main`. Require passing CI checks and at least **1 peer review approval**.
2. **Branch naming:** `<type>/<milestone>-<short-slug>` (e.g., `feat/m1-identity-rls`, `fix/m3-evidence-state-check`, `docs/update-api-contract`).
3. **Commit hygiene:** Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`, `refactor:`).
4. **Migration Conflict Prevention:**
   - Never modify an already-merged Alembic migration file.
   - If two PRs introduce migrations concurrently, the second PR rebases on `main` and runs `alembic merge` or updates `down_revision` before merging so `alembic heads` always has a single head.
5. **PR Checklist:**
   - [ ] Scope matches one milestone/module slice.
   - [ ] Tenant isolation (`tenant_id` + RLS test) verified for new endpoints/tables.
   - [ ] No secrets, tokens, or `localStorage` auth storage introduced.
   - [ ] Lockfiles (`uv.lock` / `package-lock.json`) updated if dependencies changed.
   - [ ] Automated tests added and passing locally.

---

## 5. Testing & Quality Assurance Strategy

> *Phase 00 note:* superseded by [TESTING_STRATEGY.md](TESTING_STRATEGY.md), which separates commands actually run from recommendations. The unit/integration directory split and mypy are **not implemented**.


### Backend Testing (`pytest` + `httpx.AsyncClient` + PostgreSQL 16)
- **Unit Tests (`backend/tests/unit/`):**
  - Pure deterministic tests with zero DB/network dependencies: eligibility rule AST evaluator, skill-gap math, assessment scorer, evidence finite-state transitions, Fernet encryption/decryption roundtrip.
- **Integration Tests (`backend/tests/integration/`):**
  - Run against a real PostgreSQL 16 instance (not SQLite, because SQLite lacks PostgreSQL RLS, `UUID`, `JSONB`, and `ARRAY` parity).
  - Verify Alembic `upgrade head` and `downgrade` cleanly on a fresh database.
  - Verify **cross-tenant isolation** (requests authenticated as Tenant A cannot read/write Tenant B records even when guessing valid UUIDs).
  - Verify **GitHub integration** with mocked `GitHubProvider` HTTP transport (no live GitHub network calls in CI; verify tokens are never returned and repository code is never executed).
- **Static Checks:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy app` (or pyright/ruff strict rules).

### Frontend Testing (`Vitest` + React Testing Library)
- Component & flow tests for protected routes, role-based navigation guards, form validation, and RFC 7807 error banner rendering.
- **Static Checks:** `npm run lint`, `npm run typecheck` (= `tsc -b`; builds the referenced `tsconfig.app.json` + `tsconfig.node.json`. *Do not use `tsc --noEmit`: the root `tsconfig.json` has `"files": []`, so it checks nothing*), `npm run build`.

---

## 6. GitHub Actions CI/CD Workflows

> *Phase 00 note:* only workflows 1 and 2 exist; `ci-docker.yml` is **NOT IMPLEMENTED**; type checking is not run in CI. *Phase 01:* `ci-backend.yml` now provisions roles, migrates as `placeme_migrator`, runs `alembic check`, and tests with the runtime role (run not yet verified on GitHub).


Three lean workflows in `.github/workflows/`:

1. **`ci-backend.yml`** (triggers on PRs & pushes affecting `backend/**` or `.github/workflows/ci-backend.yml`):
   - Spins up `postgres:16` service container.
   - Installs `uv`, runs `uv sync --frozen`.
   - Runs `ruff check`, `ruff format --check`, type checking.
   - Runs `alembic upgrade head` + `alembic check` (detects unmigrated model drift).
   - Runs `pytest`.
2. **`ci-frontend.yml`** (triggers on PRs & pushes affecting `frontend/**` or `.github/workflows/ci-frontend.yml`):
   - Uses `actions/setup-node` with `npm` cache.
   - Runs `npm ci`, `npm run lint`, `npm run typecheck` (`tsc -b`), `npm test`, `npm run build`.
3. **`ci-docker.yml`** (triggers on PRs to `main` touching Dockerfiles or `docker-compose.yml`):
   - Validates `docker compose config` and verifies container images build cleanly.

---

## 7. Quickstart Setup (Target Developer Experience Once M0 Is Implemented)

> *Phase 00 note:* M0 is now implemented; use the verified workflow in §0 (the block below is the original target). `TOKEN_ENCRYPTION_KEY` does not exist. *Remediation note:* step 4 must be `docker compose --profile tools run --rm migrate`; the backend container cannot run migrations.


```bash
# 1. Clone repository
git clone <repo-url> PlaceMe && cd PlaceMe

# 2. Configure local environment
cp .env.example .env
# (Update JWT_SECRET and TOKEN_ENCRYPTION_KEY in .env)

# 3. Start PostgreSQL, Backend API, and Frontend SPA
docker compose up --build

# 4. Run database migrations (in a new terminal, if not auto-run by entrypoint)
docker compose exec backend uv run alembic upgrade head

# 5. Verify services
# Frontend SPA:   http://localhost:5173
# Backend Health: http://localhost:8000/health/ready
# OpenAPI Docs:   http://localhost:8000/docs

# 6. Run test suites
docker compose exec backend uv run pytest
docker compose exec frontend npm test
```

---

## 8. Local Demo Accounts (Development Only)

> *Phase 00 note:* accurate for `seed_demo.py` (verified). These are local-only credentials. *Phase 01:* the seed now runs as `placeme_migrator` → `placeme_owner` (not the superuser) and adds `multirole@northbridge.demo` (`tnp_admin` + `assessor`). *Remediation (2026-12-06):* the built-in default password was removed (it was published in this public repository); `DEMO_SEED_PASSWORD` is now required.


For local testing after running Alembic migrations, seed the demonstration colleges (`northbridge-tech`, `southgate-univ`) and synthetic role accounts:

```bash
docker compose --profile tools run --rm migrate python -m app.scripts.seed_demo
```

The seed assigns the password in your local `.env` **`DEMO_SEED_PASSWORD`** (required: no default; ≥ 12 characters with upper case, lower case and a digit; `CHANGE_ME*` and previously published values are refused; blocked when `APP_ENV=production`). Existing accounts keep their password unless you pass `--reset-passwords`:

| Role | Email | College Slug |
|---|---|---|
| Student | `student@northbridge.demo` | `northbridge-tech` |
| T&P Officer / Admin | `tnp@northbridge.demo` | `northbridge-tech` |
| Recruiter | `recruiter@northbridge.demo` | `northbridge-tech` |
| Assessor | `assessor@northbridge.demo` | `northbridge-tech` |
| University Admin | `admin@northbridge.demo` | `northbridge-tech` |
| Student (Second Tenant) | `student@southgate.demo` | `southgate-univ` |

