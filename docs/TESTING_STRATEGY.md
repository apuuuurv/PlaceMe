# PlaceME — Testing Strategy

> **Last verified:** 2026-12-06, Phase 01 remediation (branch `mehul`, uncommitted).
> Every command is tagged **RUN** (executed, result recorded with date) or **RECOMMENDED** (not yet run / not automated). Do not upgrade a tag without running the command and recording the result. The Phase 00 version of this file is preserved in commit `af04625`.
> Governing rules: [ENGINEERING_CONTRACTS.md §9](ENGINEERING_CONTRACTS.md).

## 1. Safety rules (read before running anything)

1. **Never run database-writing tests against your local dev/demo database.** Live-DB tests create tenants, users, sessions and audit rows and do not delete them. Use the disposable-database procedure in §4.
2. **Guard (since Phase 01):** with `RUN_LIVE_DB_TESTS=1`, `tests/conftest.py` aborts the whole session if `DATABASE_URL` or `MIGRATION_DATABASE_URL` targets a protected database name (default `placeme`; override with `PLACEME_PROTECTED_DATABASES`). **RUN** 2026-12-05 with an unreachable host and database `placeme` → session refused before any test.
3. Never run `docker compose down -v`, `DROP DATABASE`, `TRUNCATE`, or `alembic downgrade` against the dev database without an explicit decision and a backup. Adversarial tests (audit deletion as owner/superuser, trigger disabling, privilege escalation, forged context, deliberately failing pool resets) run **only** on a disposable database.
4. Read-only inspection of the dev DB (`SELECT`, `pg_roles`, `pg_policies`, `pg_stat_activity`) is fine.
5. Never print `.env` values; generate throwaway passwords for test databases.
6. Tenant-isolation tests must use the **runtime role's own credentials** (`DATABASE_URL` → `placeme_app`), not `SET ROLE` from a superuser (EC-TST-2). Fixtures are created through the owner engine (`placeme_migrator` → `placeme_owner`), which is still bound by FORCE RLS.
7. **No silent skips (since the remediation):** with `RUN_LIVE_DB_TESTS=1` any skipped test turns the session result into a failure (exit 1, listed under "live-DB run must not skip tests"), so `TEST_ADMIN_DATABASE_URL` (the *disposable* server's superuser) is required for live runs. **RUN** 2026-12-06: live run without it → 21 passed, 2 skipped, exit 1.

## 2. Test inventory (Phase 01 + remediation, 2026-12-06)

| File | Tests | Needs live DB | Covers |
|---|---|---|---|
| `test_health.py` | 25 | 1 of 25 | liveness, readiness 200/503, RFC 7807 404, settings; **tooling settings need no JWT/runtime URL but the API refuses to start without them; published JWT placeholders refused; valid request IDs echoed; missing/empty/oversized/invalid-character/non-ASCII request IDs replaced by a UUID** |
| `test_auth_tenancy.py` | 8 | 1 | hashing, password policy, JWT expiry, 401s; regression scenario (register-when-enabled, login, RBAC, cross-tenant 404/403, CSRF, logout replay, expiry, runtime-role RLS) |
| `test_db_roles.py` | 23 | yes | role attributes, runtime connection identity (`current_user`, `application_name`), FastAPI engine identity, no memberships/ownership for `placeme_app`, migrator SET-only membership, **exact privilege matrix**, 7 forbidden admin operations **each asserting SQLSTATE `42501` and the specific message**, Alembic as migrator (**single head `0005`**), Alembic refuses without migration URL, **superuser refused by guard**, app with superuser URL serves no data (503/500); **remediation:** global default function ACL recorded, **new owner function not executable by `placeme_app`/PUBLIC (42501)**, required auth functions keep explicit grants, **owner engine stays `placeme_owner` after rollback + reuse (pool size 1)**, runtime engine never assumes owner, engines hide bound parameters |
| `test_rls_runtime.py` | 22 | yes | own-tenant visibility, missing context fails closed (4 tables), cross-tenant INSERT rejected, cross-tenant UPDATE matches 0 rows (owner, FORCE RLS), runtime has no UPDATE on profiles, membership writes need tenant context, user context sees only self, refresh sessions user-scoped, rollback clears context, **pooled connection reuse does not leak context**, definer lookups narrow, migrator cannot execute lookups; **remediation:** session-level context (`set_config(..., false)`) cleared on pool check-in (same `pg_backend_pid`, next transaction sees 0 rows), failed reset discards the connection, runtime cannot insert `tnp_admin`/`assessor`/`recruiter`/`university_admin` memberships even with a forged context, student membership needs matching user context, owner provisioning still works, credential lookup exact-match only, lookup function definition/ACL locked down |
| `test_multi_role.py` | 10 | yes | single role auto-select, multi-role 409 + `available_roles`, explicit selection + `require_roles`, login with role, invalid role/header, **revocation immediate**, full revocation, tenant switching changes role and data scope, foreign tenant denied, `/me` reflects DB (`is_active`) |
| `test_registration.py` | 6 | yes | flag default, disabled registration creates nothing and **adds no audit row**, arbitrary slug rejected, enabled path (isolated), seed idempotent + demo/multi-role accounts authenticate (with an explicit `DEMO_SEED_PASSWORD`), **`--reset-passwords` replaces the old demo password** |
| `test_phase01_remediation.py` | 13 | 10 of 13 | limiter unit tests (limit + expiry, bounded memory, no plaintext emails); **40 rejected registrations → 0 new audit rows, 40 log events, no password/email in logs**; per-email limit → 429 + `Retry-After`, no audit row while throttled, other accounts unaffected, success after expiry; identical behaviour for known/unknown emails; per-IP limit across emails + expiry; successful logins not throttled; invalid request IDs never stored in `audit_logs` (×4); **password hash never in responses or logs** |
| `test_seed_config.py` | 9 | no | `DEMO_SEED_PASSWORD` required; published/`CHANGE_ME` placeholders, short and weak values refused without echoing the value; no hardcoded password in the seed source |
| `test_student_integrity.py` | 8 | yes | valid create + audit, unknown user 404, other-tenant user 404, no student membership 400, duplicate profile/roll 409, student cannot read another student, recruiter/student cannot create, **forced-race IntegrityError rolls back the whole unit of work** |
| `test_audit.py` | 8 | 6 | metadata sanitiser (unit ×2), login/logout attribution + request id + no secrets, failed login without identity, tenant switch event, runtime INSERT-only + scope + actor spoofing rejected, owner cannot alter (RLS) / truncate (trigger), **superuser DELETE stopped by the trigger while it is enabled** (owner/superuser can still disable triggers — append-only against the runtime role, not immutable) |
| **Backend total** | **132** | | |
| `frontend/src/App.test.tsx` | 8 | — | route guards, login error, role blocking, logout, **role picker**, **tenant switch navigates to new role**, **switch error shown**, **registration hidden by default** |
| `frontend/src/lib/api-client.test.ts` | 3 | — | 401 → single refresh → retry; no loop when refresh fails; auth endpoints never retried |
| **Frontend total** | **11** | | |

## 3. Standard commands and latest results

| Check | Command | Status |
|---|---|---|
| Backend lint / format | `docker compose exec -T backend ruff check .` · `ruff format --check .` | **RUN** 2026-12-06 — All checks passed · 50 files already formatted |
| Backend full suite | §4 procedure | **RUN** 2026-12-06 — **132 passed**, 0 failed, 0 skipped (admin-refusal tests enabled) |
| Backend without DB | §4 `run` helper with `RUN_LIVE_DB_TESTS` unset | **RUN** 2026-12-06 — 45 passed, 87 skipped |
| Regression-strength check | the new tests re-run against deliberately broken copies of the code (in a temp dir inside the container) and against the disposable DB downgraded to `0004` | **RUN** 2026-12-06 — every mutation detected (see the remediation report §11) |
| Model/migration drift | `alembic check` (as migrator, disposable DB and dev DB via `migrate`) | **RUN** 2026-12-06 — "No new upgrade operations detected" (both) |
| Migration round trip | `alembic downgrade 0004_role_separation_rls_audit` → `upgrade head` (disposable DB only) | **RUN** 2026-12-06 — clean |
| Fresh-DB migration | provision → `alembic upgrade head` from empty | **RUN** 2026-12-06 — 0001→0005 as `placeme_owner`; `alembic heads` = `0005_default_acl_member_insert (head)` only |
| Dev DB migration | `docker compose --profile tools run --rm migrate` after a verified backup | **RUN** 2026-12-06 — `0004 → 0005`; row counts unchanged |
| Provisioning idempotency | run `provision_roles.sh` twice | **RUN** 2026-12-05 — second run succeeds, attributes unchanged |
| Backend type check | — | NOT CONFIGURED (no mypy) |
| Frontend lint | `docker compose exec -T frontend npx eslint .` | **RUN** 2026-12-06 — exit 0; 0 errors, 5 `react-refresh/only-export-components` warnings |
| Frontend types | `npm run typecheck` (= `tsc -b`) | **RUN** 2026-12-06 (final corrections) — clean; 23 `src` files + 2 config files checked; an injected error in a scratch copy fails with exit 2. *Correction:* the earlier `npx tsc --noEmit` checked **0 files** (root `tsconfig.json` `"files": []`) and must not be cited as type-check evidence |
| Frontend tests | `npx vitest run` | **RUN** 2026-12-06 — **11 passed** (2 files) |
| Frontend build | `npx vite build --outDir "$(mktemp -d)" --emptyOutDir` | **RUN** 2026-12-06 — success (234.85 kB JS) |
| Compose | `docker compose config -q`; `docker compose -f docker-compose.yml -f docker-compose.prod.yml config -q` | **RUN** 2026-12-06 — both valid; resolved env names/ports inspected per service |
| Smoke | `./scripts/smoke_check.sh` | RECOMMENDED — equivalent HTTP probes run 2026-12-05 (all expected codes) |

## 4. Procedure: full backend suite against a disposable database

**RUN** 2026-12-06 (132 passed, 0 skipped). Since the remediation the backend container no longer carries `MIGRATION_DATABASE_URL`; the procedure passes the **disposable** database's throwaway URLs explicitly with `-e NAME` (value taken from the shell environment, not the command line). The dev database is not touched. Secrets are generated locally, kept in shell variables, and never printed.

```bash
# 1. Disposable PostgreSQL 16 on the compose network (no volume; removed on stop)
ADMIN_PW=$(python3 -c "import secrets; print(secrets.token_hex(16))")
export PLACEME_APP_PASSWORD=$(python3 -c "import secrets; print(secrets.token_hex(32))")
export PLACEME_MIGRATOR_PASSWORD=$(python3 -c "import secrets; print(secrets.token_hex(32))")
docker run -d --rm --name placeme-test-pg --network placeme_placeme_net \
  -e POSTGRES_USER=tadmin -e POSTGRES_PASSWORD="$ADMIN_PW" -e POSTGRES_DB=placeme_test postgres:16-alpine
until docker exec placeme-test-pg pg_isready -U tadmin -d placeme_test; do sleep 1; done

# 2. Provision roles exactly as in production
PSQL_DOCKER_CONTAINER=placeme-test-pg ./scripts/db/provision_roles.sh

# 3. Migrate as the migrator, then run the suite with the runtime credentials
H=placeme-test-pg:5432/placeme_test
export DATABASE_URL="postgresql+asyncpg://placeme_app:${PLACEME_APP_PASSWORD}@${H}"
export MIGRATION_DATABASE_URL="postgresql+asyncpg://placeme_migrator:${PLACEME_MIGRATOR_PASSWORD}@${H}"
export TEST_ADMIN_DATABASE_URL="postgresql+asyncpg://tadmin:${ADMIN_PW}@${H}"
run() { docker compose exec -T -e DATABASE_URL -e MIGRATION_DATABASE_URL -e TEST_ADMIN_DATABASE_URL \
  -e MIGRATION_DB_ROLE=placeme_owner -e RUN_LIVE_DB_TESTS=1 -e APP_ENV=test \
  -e PYTHONDONTWRITEBYTECODE=1 backend "$@"; }
run alembic upgrade head
run alembic check
run pytest -v -p no:cacheprovider

# 4. Dispose
docker stop placeme-test-pg
```

Notes: zsh users should run this in `bash`. `TEST_ADMIN_DATABASE_URL` is **required** for a passing live run (without it two tests skip and the run fails by design). Never point these variables at the dev database (`placeme` is refused by the guard). The backend container must have been recreated after Phase 01 so it carries the new code.

## 5. Tenant-isolation matrix (EC-TST-2) — status

| Case (runtime role, real credentials) | Expected | Status |
|---|---|---|
| Tenant A context reads tenant B row | 0 rows / API 404 | **RUN** (automated) |
| No tenant context | 0 rows in every RLS table | **RUN** (automated) |
| Insert tenant B row under tenant A context | RLS violation | **RUN** (automated) |
| Update tenant B row under tenant A context | 0 rows (policy) / permission denied (runtime has no UPDATE) | **RUN** (automated) |
| Pooled connection reused | context empty | **RUN** (automated, same `pg_backend_pid`) |
| Session-level context (`set_config(..., false)`) then check-in | context empty on next checkout; next transaction sees 0 rows | **RUN** 2026-12-06 (automated) |
| Pool reset fails | connection discarded (new `pg_backend_pid`) | **RUN** 2026-12-06 (automated) |
| Forged context inserts `tnp_admin`/`assessor` membership | RLS violation (42501) | **RUN** 2026-12-06 (automated) |
| Rollback | context empty | **RUN** (automated) |
| Spoofed `X-Tenant-ID` / foreign tenant switch | 403 | **RUN** (automated) |
| Revoked membership | 403 on next request | **RUN** (automated) |
| Same checks on the live dev DB via `psql` as `placeme_app` | as above | **RUN** 2026-12-05 (manual, read-only + rolled-back insert) |

## 6. End-to-end and Docker

- Compose health checks all `healthy` after Phase 01 (backend/frontend recreated; Postgres untouched).
- Live HTTP probes **RUN** 2026-12-05 against the dev stack: health 200, `/tenants` → `[{slug,name}]`, register → 403, demo logins (student, T&P, multi-role selection/switching), role-gated create, logout, OpenAPI 13 operations, `/docs` 200, frontend proxy 200.
- **Browser E2E tests: NOT IMPLEMENTED** (Phase 04). Persistence across container restart: UNVERIFIED.

## 7. Safe test-data practices

- Per-test unique suffixes (`World` fixture in `conftest.py`); a disposable DB per run.
- Fixtures use the owner engine; assertions use the runtime engine.
- Demo accounts come only from `seed_demo`; never reuse their password anywhere real.
- Record command, counts, date and commit in the phase report for every cited result.

## 8. CI

| Workflow | Runs | Status |
|---|---|---|
| `ci-backend.yml` | uv sync → ruff → **provision roles** (host `psql`, CI-only throwaway passwords) → `alembic upgrade head` as migrator → `alembic check` → `pytest -v` with runtime credentials + admin-refusal tests (`RUN_LIVE_DB_TESTS=1`, so any skip fails the job) | Updated in Phase 01 and the remediation; **not executed yet** (triggers only on `main` pushes/PRs; nothing pushed) — UNVERIFIED. Requires `psql` ≥ 15 on the runner (`\getenv`) |
| `ci-frontend.yml` | `npm ci`, lint, typecheck, vitest, build | unchanged; remote run UNVERIFIED |
| `ci-docker.yml` | — | NOT IMPLEMENTED |
