# PlaceME — Testing Strategy

> **Last verified:** 2026-12-05 (commit `f001d06`).
> Every command below is tagged **RUN** (executed and result recorded, with date) or **RECOMMENDED** (not yet run / not yet automated). Do not upgrade a tag without running the command and recording the result.
> Governing rules: [ENGINEERING_CONTRACTS.md §9](ENGINEERING_CONTRACTS.md).

## 1. Safety rules (read before running anything)

1. **Never run database-writing tests against your local dev/demo database.** The integration test `test_full_auth_rbac_and_cross_tenant_rls_isolation` (enabled by `RUN_LIVE_DB_TESTS=1`) creates tenants, users, memberships and profiles and **does not delete them** (KI-11). `README.md`'s historical test command pointed it at the compose database; use the throwaway-DB procedure in §4.
2. Never run `docker compose down -v`, `DROP DATABASE`, `TRUNCATE`, or Alembic `downgrade` against the dev database without an explicit decision and a backup.
3. Read-only inspection of the dev DB (`SELECT`, `\d`, `pg_roles`) is fine.
4. Never print `.env` values or put secrets in test files; use throwaway generated passwords.
5. Tests that claim tenant isolation must run **as the runtime role** (EC-TST-2) — **not yet possible** until Phase 01 (KI-01); today's DB-level isolation test uses `SET LOCAL ROLE placeme_app` from a superuser connection, which validates the policy only.

## 2. Test inventory (2026-12-05)

| Suite | Location | Count | Notes |
|---|---|---|---|
| Backend unit | `backend/tests/test_auth_tenancy.py` | 7 (hashing, 4 password-policy cases, token round trip, unauthenticated 401) | No DB needed (settings require env vars; `conftest.py` sets defaults) |
| Backend DB integration | same file | 1 long scenario | Registration, login, RBAC, cross-tenant 404/403, CSRF, logout/replay, expiry, `SET LOCAL ROLE placeme_app` RLS check. Requires `RUN_LIVE_DB_TESTS=1` + migrated DB |
| Backend health/config | `backend/tests/test_health.py` | 7 | Liveness, readiness 200/503, RFC 7807 404, settings assembly/validation, and a live-PostgreSQL readiness check |
| Frontend | `frontend/src/App.test.tsx` | 4 | Route guards, login error, role blocking, session + logout (fetch mocked) |

Total: **15 backend** (collected 15 in Phase 00) and **4 frontend**.

**Not covered today:** refresh rotation, tenant switching, multi-role membership, student-create error paths, rate limiting, migrations up/down, runtime-role isolation, E2E, browser tests.

## 3. Standard commands

All backend commands run inside the compose backend container (binaries are on `PATH` in the image; `uv run <cmd>` also works as documented in the README).

| Check | Command | Status |
|---|---|---|
| Backend lint | `docker compose exec -T backend ruff check --no-cache .` | **RUN** 2026-12-05 — all checks passed |
| Backend format | `docker compose exec -T backend ruff format --no-cache --check .` | **RUN** 2026-12-05 — 36 files formatted |
| Backend tests (DB-free subset) | `docker compose exec -T backend pytest -p no:cacheprovider` | RECOMMENDED — the DB integration test is skipped without `RUN_LIVE_DB_TESTS=1`; health live-DB test needs reachable DB |
| Backend tests (full) | see §4 | **RUN** 2026-12-05 on throwaway DB — **15 passed** |
| Backend type check | *(none configured — `mypy` is mentioned in `DEVELOPMENT_GUIDE.md` but not in `pyproject.toml`)* | NOT CONFIGURED |
| Frontend lint | `docker compose exec -T frontend npx eslint . --no-cache` (or `npm --prefix frontend run lint`) | **RUN** 2026-12-05 — 0 errors, 4 `react-refresh/only-export-components` warnings |
| Frontend types | `docker compose exec -T frontend npx tsc --noEmit` | **RUN** 2026-12-05 — clean |
| Frontend tests | `docker compose exec -T frontend npx vitest run` | **RUN** 2026-12-05 — 4 passed |
| Frontend build | `docker compose exec -T frontend npx vite build --outDir /tmp/audit-dist --emptyOutDir` | **RUN** 2026-12-05 — success (236 kB JS). Note: `npm run build` runs `tsc -b` and writes `frontend/dist` (gitignored) |
| Smoke check | `./scripts/smoke_check.sh` (needs `curl`) | RECOMMENDED — equivalent probes were run by Python on 2026-12-05 (all expected status codes) |
| Compose validity | `docker compose config -q` | **RUN** by the project owner prior to Phase 00 (reported) — not re-run in the audit |

## 4. Procedure: full backend test run against an isolated throwaway database

**RUN** on 2026-12-05 (15 passed). This leaves the dev database untouched.

```bash
# 1. Start a disposable PostgreSQL 16 on the compose network (no volume; removed on stop)
PW=$(python3 -c "import secrets; print(secrets.token_hex(12))")
docker run -d --rm --name placeme-test-pg --network placeme_placeme_net \
  -e POSTGRES_USER=audit -e POSTGRES_PASSWORD="$PW" -e POSTGRES_DB=audit_test postgres:16-alpine
until docker exec placeme-test-pg pg_isready -U audit -d audit_test; do sleep 1; done

# 2. Run migrations + tests in the backend container with DATABASE_URL overridden for this exec only
URL="postgresql+asyncpg://audit:${PW}@placeme-test-pg:5432/audit_test"
docker compose exec -T -e DATABASE_URL="$URL" -e APP_ENV=test backend alembic upgrade head
docker compose exec -T -e DATABASE_URL="$URL" -e RUN_LIVE_DB_TESTS=1 -e APP_ENV=test \
  -e PYTHONDONTWRITEBYTECODE=1 backend pytest -v -p no:cacheprovider

# 3. Dispose
docker stop placeme-test-pg
```

Notes:
- The compose network name is `<project>_placeme_net` (here `placeme_placeme_net`); check with `docker network ls`.
- Shells that do not word-split variables (zsh) may need the commands wrapped in a bash script.
- The throwaway server's `audit` user is a superuser, exactly like the dev DB — this procedure verifies behaviour, **not** runtime-role RLS enforcement (Phase 01).
- A repo-provided helper (or a pytest fixture that provisions an isolated DB and cleans up) is a Phase 01 candidate; it does not exist yet.

## 5. Database and migration testing

| Test | Status |
|---|---|
| `alembic upgrade head` on a fresh DB | **RUN** 2026-12-05 (throwaway DB: 0001→0002→0003) and in CI |
| `alembic downgrade` round trip | RECOMMENDED — never run |
| Single head (`alembic heads`) | RECOMMENDED |
| Model/migration drift (`alembic check`) | RECOMMENDED — the dev guide claims CI runs it; **CI does not** |
| Constraint tests (unique, FK, check) | RECOMMENDED — only exercised incidentally |
| Read-only catalogue checks (roles, RLS flags, policies) | **RUN** 2026-12-05 — see `IMPLEMENTATION_STATUS.md` verification record |

## 6. Tenant-isolation testing

Required for every tenant-owned table (EC-TST-2). Minimum matrix, **run as the runtime role**:

| Case | Expected |
|---|---|
| Tenant A context reads Tenant B row by id | 0 rows / 404 |
| No tenant context | 0 rows (fail closed) |
| Insert row with Tenant B `tenant_id` under Tenant A context | rejected (`WITH CHECK`) |
| Pooled connection reused after a request | context empty |
| API: spoofed `X-Tenant-ID` | 403 |
| API: guessed UUID of another tenant's resource | 404 |

Current coverage: API cases and the `SET LOCAL ROLE placeme_app` read check are **RUN**; the remaining cases were checked **ad hoc via SQL on a throwaway DB** (2026-12-05), not as automated tests.

## 7. Docker health checks and end-to-end

- Compose health checks: Postgres `pg_isready`; backend `/health/live` (stdlib urllib); frontend HTTP fetch. All three reported `healthy` on 2026-12-05.
- Probes **RUN** 2026-12-05: `/health/live`, `/health/ready`, frontend-proxied `/health/ready`, `/api/v1/tenants`, `/docs` → 200; `/auth/me`, `/students` unauthenticated → 401; CORS preflight from an untrusted origin → 400.
- **E2E / browser tests: NOT IMPLEMENTED.** Phase 04 will define the Demo Zero scenario. Persistence across container restart: UNVERIFIED.

## 8. Safe test-data practices

- Use unique suffixes in names/emails (as the existing integration test does) and an isolated DB.
- Demo accounts come only from `seed_demo` and are for local use; do not reuse their password anywhere real.
- Do not commit generated data, `.pytest_cache`, `.ruff_cache`, `dist/` (all gitignored).
- Record exact command, counts, date and commit in the phase report whenever a result is cited.

## 9. CI

| Workflow | Runs | Gaps |
|---|---|---|
| `ci-backend.yml` | uv sync, ruff check/format, `alembic upgrade head`, `pytest -v` with `RUN_LIVE_DB_TESTS=1` (Postgres 16 service) | Superuser DB role (KI-21); no `alembic check`; no type check |
| `ci-frontend.yml` | `npm ci`, lint, typecheck, vitest, build | — |
| *(documented but absent)* `ci-docker.yml` | — | NOT IMPLEMENTED |

Remote GitHub Actions run results: **UNVERIFIED**.
