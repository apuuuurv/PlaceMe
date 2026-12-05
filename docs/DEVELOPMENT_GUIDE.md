# PlaceME — Development Guide, Docker Architecture & Team Workflow

> **Team Size:** 3 Developers  
> **Container Stack:** Docker + Docker Compose  
> **Package Managers:** `uv` (`uv.lock`) for Python 3.12 | `npm` (`package-lock.json`) for React/TypeScript  
> **CI/CD:** GitHub Actions

---

## 1. Docker Compose Architecture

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
| `postgres` | `postgres:16-alpine` | `5432` | `5432` | Persistent volume `postgres_data`; healthcheck (`pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}`). |
| `backend` | `./backend/Dockerfile` (`python:3.12-slim` + `uv`) | `8000` | `8000` | Depends on `postgres` (`condition: service_healthy`). Runs `uv run alembic upgrade head` (via controlled entrypoint or explicit make/compose command) and `uvicorn app.main:app --reload`. Mounts `./backend:/app` and preserves `/app/.venv` in an anonymous/named volume so host OS binaries never collide with container Linux wheels. |
| `frontend` | `./frontend/Dockerfile` (`node:22-alpine`) | `5173` | `5173` | Depends on `backend`. Runs Vite dev server (`npm run dev -- --host 0.0.0.0`) with proxy `/api` -> `http://backend:8000`. Mounts `./frontend:/app` and isolates `/app/node_modules` in a dedicated volume. |

### Why Volume Isolation Matters on macOS + Linux Teams
- Mounting `./backend:/app` and `./frontend:/app` directly would overwrite Linux-compiled `.venv` or `node_modules` with macOS/Windows host artifacts (or blank directories).
- Using separate container volumes (`/app/.venv`, `/app/node_modules`) ensures all 3 developers experience identical container builds regardless of host OS.
- Production `Dockerfile` targets use **multi-stage builds**: backend strips dev dependencies (`uv sync --frozen --no-dev`), and frontend builds static assets (`npm ci && npm run build`) served behind Nginx/reverse proxy.

---

## 2. Environment Configuration (`.env.example` Specification)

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
- **Static Checks:** `npm run lint`, `npx tsc --noEmit`, `npm run build`.

---

## 6. GitHub Actions CI/CD Workflows

Three lean workflows in `.github/workflows/`:

1. **`ci-backend.yml`** (triggers on PRs & pushes affecting `backend/**` or `.github/workflows/ci-backend.yml`):
   - Spins up `postgres:16` service container.
   - Installs `uv`, runs `uv sync --frozen`.
   - Runs `ruff check`, `ruff format --check`, type checking.
   - Runs `alembic upgrade head` + `alembic check` (detects unmigrated model drift).
   - Runs `pytest`.
2. **`ci-frontend.yml`** (triggers on PRs & pushes affecting `frontend/**` or `.github/workflows/ci-frontend.yml`):
   - Uses `actions/setup-node` with `npm` cache.
   - Runs `npm ci`, `npm run lint`, `npx tsc --noEmit`, `npm test`, `npm run build`.
3. **`ci-docker.yml`** (triggers on PRs to `main` touching Dockerfiles or `docker-compose.yml`):
   - Validates `docker compose config` and verifies container images build cleanly.

---

## 7. Quickstart Setup (Target Developer Experience Once M0 Is Implemented)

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

For local testing after running Alembic migrations, seed the demonstration colleges (`northbridge-tech`, `southgate-univ`) and synthetic role accounts:

```bash
docker compose exec backend uv run python -m app.scripts.seed_demo
```

By default, the local seed script assigns `PlaceMeDemo!2026` (overridable via `DEMO_SEED_PASSWORD`, and blocked when `APP_ENV=production`):

| Role | Email | College Slug |
|---|---|---|
| Student | `student@northbridge.demo` | `northbridge-tech` |
| T&P Officer / Admin | `tnp@northbridge.demo` | `northbridge-tech` |
| Recruiter | `recruiter@northbridge.demo` | `northbridge-tech` |
| Assessor | `assessor@northbridge.demo` | `northbridge-tech` |
| University Admin | `admin@northbridge.demo` | `northbridge-tech` |
| Student (Second Tenant) | `student@southgate.demo` | `southgate-univ` |

