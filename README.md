# PlaceME — Agentic Placement Intelligence Platform

PlaceME is a multi-tenant modular monolith that converts student evidence into verified competency profiles, computes deterministic skill-gap analyses, guides personalized learning paths, and powers auditable campus placement workflows.

## Technology Stack

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui, React Router (`npm` + `package-lock.json`)
- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x (async), Alembic (`uv` + `uv.lock`)
- **Database:** PostgreSQL 16 (with Row-Level Security policies)
- **Infrastructure:** Docker, Docker Compose, GitHub Actions

## Prerequisites

- Docker Desktop (or Docker Engine + Docker Compose v2)
- Node.js 22+ and npm (optional if running frontend tools outside Docker)

## Environment Setup

1. Clone the repository and copy the environment template:

   ```bash
   cp .env.example .env
   ```

2. Update `.env` with strong local values for `POSTGRES_PASSWORD` and `JWT_SECRET` (minimum 32 characters). Never commit `.env`.

## Starting the Application

Build and start PostgreSQL, the FastAPI backend, and the React Vite frontend with hot reload:

```bash
docker compose up -d --build
```

Apply database migrations and optionally seed local demonstration colleges and role accounts:

```bash
docker compose exec -T backend uv run alembic upgrade head
docker compose exec -T backend uv run python -m app.scripts.seed_demo
```

*(See [DEVELOPMENT_GUIDE.md](docs/DEVELOPMENT_GUIDE.md) for local demo account emails and passwords.)*

## Local URLs

- **Frontend App:** `http://localhost:5173`
- **Backend Liveness:** `http://localhost:8000/health/live`
- **Backend Readiness (DB check):** `http://localhost:8000/health/ready`
- **FastAPI Swagger UI:** `http://localhost:8000/docs`
- **OpenAPI Schema:** `http://localhost:8000/openapi.json`

## Running Tests & Quality Checks

### Backend (inside Docker against PostgreSQL 16)

```bash
docker compose exec -T backend uv run ruff check .
docker compose exec -T backend uv run ruff format --check .
docker compose exec -T -e RUN_LIVE_DB_TESTS=1 backend uv run pytest -v
```

### Frontend

```bash
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
```

### Smoke Check

```bash
./scripts/smoke_check.sh
```

## Stopping Containers Safely

Stop containers while preserving the PostgreSQL named volume (`postgres_data`):

```bash
docker compose down
```

To also remove database volumes (destructive):

```bash
docker compose down -v
```

## Troubleshooting

- **Backend `/health/ready` returns `503`:** Ensure `postgres` is healthy (`docker compose ps`) and `DATABASE_URL` in `.env` matches `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB`.
- **Frontend cannot reach `/health/ready` or `/api/v1/*`:** Verify `VITE_PROXY_TARGET=http://backend:8000` is set in Docker Compose (or `http://localhost:8000` when running `npm run dev` on the host).
- **Port `5432`, `8000`, or `5173` already in use:** Stop conflicting local services or override `POSTGRES_PORT` in `.env`.

## Documentation

- [Project History & Implementation Log](docs/PROJECT_HISTORY.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [Database Schema & ER Plan](docs/DATABASE_SCHEMA.md)
- [API Contract](docs/API_CONTRACT.md)
- [Development Guide & Demo Accounts](docs/DEVELOPMENT_GUIDE.md)
