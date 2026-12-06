# Phase 01 — Security Remediation and Completion — Completion Report

> Template: [TEMPLATES/PHASE_COMPLETION_TEMPLATE.md](../TEMPLATES/PHASE_COMPLETION_TEMPLATE.md) · Original report: [PHASE_01_FOUNDATION.md](PHASE_01_FOUNDATION.md) · History: [PROJECT_HISTORY.md](../PROJECT_HISTORY.md) ("Phase 01 security remediation")
>
> **Status: remediation complete (2026-12-06).** A second independent review concluded **approvable with required fixes**; the three required fixes are done and recorded in **§20**. Phase 01 is committed once on `mehul` and pushed to `origin/mehul` as a **controlled hackathon demo candidate** — not production-ready, not merged into `main`. Phase 02 has not been started.
>
> *Correction notice:* §5 (T9), §6 (T9 paragraph), §11 (`tsc --noEmit`) and §13 understated or mis-stated KI-24/KI-28 or the typecheck; the corrected statements are in §20 and marked inline.

## 1. Phase ID and title
Phase 01 (remediation) — fixes for the findings of the independent adversarial review of Phase 01, plus review item T9.

## 2. Objective
Fix every confirmed finding, prove each fix with a test or a configuration check, verify the real database and container configuration, and correct documentation that overstated the security guarantees.

## 3. Baseline Git state (recorded before any change, 2026-12-05 23:4x local)
- `git status --short --branch` → `## mehul...origin/mehul`; 44 modified + 25 untracked paths (uncommitted Phase 01 work), preserved untouched.
- `git diff --stat` → 44 files changed, 2103 insertions(+), 945 deletions(-).
- `git diff --check` → exit 0 (clean).
- HEAD `af04625`. No stash, reset, clean, rebase, branch switch, commit or push was performed.

## 4. Scope
- **In:** review findings §3–§10 of the remediation instruction and T9; tests; migration `0005`; Compose/env/seed changes; documentation.
- **Out:** product features, Phase 02, distributed rate limiting (Redis), security headers, WORM audit storage, CI run on GitHub.

## 5. Acceptance criteria and results

| # | Criterion (instruction §12) | Status | Evidence |
|---|---|---|---|
| 1 | API connections use `placeme_app` | **DONE** | `test_runtime_connection_identity`, `test_fastapi_app_connects_as_runtime_role` |
| 2 | API is not a superuser/BYPASSRLS role | **DONE** | `test_role_attributes`; guard tests with the disposable superuser |
| 3 | API has no migration credential | **DONE** | env names of the running `placeme-backend`: no `MIGRATION_DATABASE_URL`; no `.env` file in the container |
| 4 | Migration service upgrades and exits | **DONE** | `docker compose --profile tools run --rm migrate` → `0004 → 0005` on the dev DB; no `migrate` container left afterwards |
| 5 | App role cannot execute a new owner function by default | **DONE** | `test_new_owner_function_is_not_executable_by_runtime_role` (42501); fails at `0004` |
| 6 | Runtime audit update/delete denied | **DONE** | `test_audit.py` runtime INSERT-only tests (unchanged, passing) |
| 7 | RLS tenant-isolation tests pass | **DONE** | `test_rls_runtime.py` (22 passed) |
| 8 | Missing tenant context returns no protected data | **DONE** | `test_missing_tenant_context_fails_closed` |
| 9 | Cross-tenant reads/writes blocked | **DONE** | `test_tenant_a_sees_only_its_own_profiles`, `test_cross_tenant_insert_is_rejected`, API tests |
| 10 | Context cleared on pooled-connection reuse | **DONE** | `test_session_level_context_is_cleared_on_pool_checkin`, `test_failed_context_reset_discards_the_connection` |
| 11 | Owner engine role survives rollback and reuse | **DONE** | `test_owner_engine_role_survives_rollback_and_reuse` (pool size 1, same backend PID) |
| 12 | Rejected registration adds no audit rows | **DONE** | `test_rejected_registrations_do_not_grow_audit_log` (40 → 0 rows); live: 25 requests → audit count 9 → 9 |
| 13 | Request IDs validated | **DONE** | `test_health.py` (valid ×4, invalid ×9), `test_invalid_request_id_is_not_stored_in_audit` (×4); live probes |
| 14 | Runtime cannot insert privileged memberships | **DONE** | `test_runtime_cannot_insert_privileged_membership_even_with_forged_context` (×4 roles) |
| 15 | Login rate limiting works | **DONE** (in-process; see KI-30) | email limit, IP limit, enumeration parity, expiry, success-not-counted tests |
| 16 | One Alembic head, no drift | **DONE** | `alembic heads` = `0005_default_acl_member_insert (head)`; `alembic check` clean on disposable and dev DB |
| E1 | Admin password rotated in PostgreSQL | **DONE** | new credential authenticates over TCP/SCRAM; previous (published) credential rejected |
| E2 | New `JWT_SECRET` ≠ published placeholder | **DONE** | 64 hex chars; not in the placeholder set; live token verifies with new secret, not with the old |
| E3 | `.env` untracked; no secret in tracked files or diff | **DONE** | `git ls-files .env` empty; mode 600; scan of 7 secret values against diff + 133 files → 0 hits |
| E4 | `postgres` does not receive the full `.env` | **DONE** | container env names: `POSTGRES_DB`, `POSTGRES_PASSWORD`, `POSTGRES_USER` only (+ image defaults) |
| E5 | Host ports loopback-only | **DONE** | `127.0.0.1:5432/8000/5173`; LAN IP and `::1` closed |
| E6 | Migrate service has the intended credential | **DONE** | env names: `APP_ENV`, `DEMO_SEED_PASSWORD`, `MIGRATION_DATABASE_URL`, `MIGRATION_DB_ROLE` (+ `LOG_LEVEL`) |
| E7 | Data preserved | **DONE** | counts before/after the migration identical (see §8) |
| T9 | Credential lookup access minimised; hashes never exposed | **PARTIAL** | access already minimal and now regression-tested; hashes never in responses/logs (tested). **Residual:** arbitrary SQL as `placeme_app` can fetch the hash of a known email (KI-28) *[corrected §20: it can enumerate all emails + hashes]* |
| CI | CI fails when an expected live test is skipped | **DONE locally / UNVERIFIED on GitHub** | live run without admin URL → exit 1; workflow not executed |

## 6. Findings and resolutions

| Ref | Finding (review) | Resolution | Proof |
|---|---|---|---|
| R-03A | Admin password = published `.env.example` value; superuser login confirmed | Changed in PostgreSQL with a locally computed **SCRAM-SHA-256 verifier** sent over stdin (plaintext never reached the server, argv, logs or history); `.env` staged (0600) before the `ALTER ROLE`, then atomically replaced | TCP login checks (new ok, old rejected) |
| R-03B | `JWT_SECRET` = published value | New `secrets.token_hex(32)`; backend recreated; Settings refuse published/`CHANGE_ME*` values | token verification checks; `test_published_jwt_placeholders_are_refused` |
| R-03C | Ports on `0.0.0.0` / `[::]` | `127.0.0.1:` host bindings for postgres, backend, frontend (container-internal networking unchanged; Vite still listens on `0.0.0.0` *inside* the container). Prod overlay: postgres/backend unpublished, frontend `80:80` only (`!override`) | `docker compose ps`, `lsof`, `nc` |
| R-03D | Postgres container got the whole `.env` | `env_file` removed; only `POSTGRES_DB/USER/PASSWORD` | container env names |
| R-03E | Published credentials in examples / seed fallback | `.env.example` → invalid `CHANGE_ME_*`; seed requires `DEMO_SEED_PASSWORD` (≥ 12, upper/lower/digit, not a placeholder; never echoed); `provision_roles.sh` refuses `CHANGE_ME*`; dev demo accounts reset to a local value | `test_seed_config.py`; live: published demo password → 401 |
| R-04 | Migrator credential inside the API container | New `migrate` service (profile `tools`, `restart: "no"`, default command `alembic upgrade head`) is the only holder; backend env trimmed; Settings make `JWT_SECRET`/`DATABASE_URL` API-only requirements (`validate_for_api`) so tooling needs neither | env inspection; `test_tooling_settings_need_no_jwt_secret_but_api_does` |
| R-05 | 0004 default-privilege revoke ineffective | Migration `0005`: `ALTER DEFAULT PRIVILEGES FOR ROLE placeme_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC` (global). Existing functions reviewed: auth lookups keep `EXECUTE` for `placeme_app`; trigger function owner-only | `pg_default_acl` row `(placeme_owner, 0, {placeme_owner=X/placeme_owner})`; 3 tests |
| R-06 | Session-level context survives pool reuse | `PoolEvents.reset` hook: rollback → `RESET app.current_tenant_id` → `RESET app.current_user_id` → commit (so the pool's own rollback cannot undo it). Any exception propagates; SQLAlchemy 2.1 then invalidates the connection (verified in `_finalize_fairy`) | 2 tests on the real asyncpg engine |
| R-07 | Owner engine reverts to migrator after rollback | `SET ROLE` on connect is now committed (the asyncpg adapter opens an implicit transaction) | pool-size-1 test; runtime engine never assumes owner (test) |
| R-08 | 300 rejected registrations → 300 audit rows | Structured log event `auth.registration.rejected` (reason + validated slug + request ID; no email/password); 403 unchanged | test (40 → 0 rows) + live probe (25 → 0) |
| R-08b | `X-Request-ID` stored unvalidated | `^[A-Za-z0-9._-]{1,64}$` else UUID4; used consistently in response header, problem body, logs, audit | 17 tests + live probes |
| R-09A | Forged context could insert `tnp_admin` membership | `tenant_memberships_insert_runtime_student` (`placeme_app`: student, own user, own tenant) + `tenant_memberships_insert_provisioning` (`placeme_owner`) | 4 negative + 2 positive tests |
| R-09B | No login throttling | In-process per-IP/per-email failed-attempt limiter (ADR-0015), bounded memory, enumeration-safe 429 + `Retry-After`, no DB access while throttled | 7 tests |
| R-09C | Weak admin-operation assertion; skipped live tests passed CI | SQLSTATE `42501` + specific message per statement; live runs with any skip exit 1 | mutation/skip checks (§11) |
| R-10 | Overstated RLS and audit claims | Corrected in contracts, schema, architecture, testing strategy, ADR-0005/0006/0011/0013/0014, KI-02/23/24/26, Phase 01 report; stale line references replaced by symbols | §7 doc list |
| T9 | Credential function returns hashes to the runtime role | Reviewed: SECURITY DEFINER, owner `placeme_owner`, `search_path` pinned, EXECUTE only owner + `placeme_app`, exact match only, called only from `identity/repository.py::lookup_login_credentials` (login, and the duplicate check of the disabled registration path). Engines now use `hide_parameters=True`, so SQLAlchemy does not render bound values (e.g. a new user's hash in a failed `INSERT`) into error text or logs — verified on the disposable DB: a bound marker value was absent from the error text, while PostgreSQL's own message still quoted the *offending* value of a failed cast, so this is a mitigation, not a guarantee; the unhandled-error log message now carries only the exception class (the traceback is still logged, with parameters hidden) | `test_credential_lookup_is_exact_match_only`, `test_credential_lookup_function_definition_is_locked_down`, `test_password_hash_never_appears_in_responses_or_logs`, `test_engines_hide_bound_parameters` |

**T9 is not fully fixed** and is not claimed to be: verification runs in the API (Argon2id is unavailable in PostgreSQL), so the runtime role must be able to read the hash of the email being checked. Anyone executing arbitrary SQL as `placeme_app` can therefore fetch the hash of an account whose email they know (they cannot enumerate accounts through the function). Closing this needs a separate credential-verification role/service (KI-28). *[Corrected §20.2: the parenthesis was misleading — such SQL does not need the function; it can enumerate every email and hash via `SELECT` under forged context.]*

## 7. Files added, modified or deleted (by this remediation)

**Added (6 code/test + 2 docs):** `backend/alembic/versions/0005_default_acl_member_insert.py`, `backend/app/core/rate_limit.py`, `backend/tests/test_phase01_remediation.py`, `backend/tests/test_seed_config.py`, `docs/decisions/ADR-0015-interim-login-throttling-and-anonymous-event-logging.md`, this report.

**Modified — backend:** `app/core/config.py`, `app/core/database.py`, `app/core/exceptions.py`, `app/core/logging.py`, `app/main.py`, `app/modules/identity/router.py`, `app/modules/identity/service.py`, `app/modules/audit/service.py`, `app/scripts/seed_demo.py`, `tests/conftest.py`, `tests/test_db_roles.py`, `tests/test_rls_runtime.py`, `tests/test_registration.py`, `tests/test_health.py`.
**Modified — infrastructure:** `docker-compose.yml`, `docker-compose.prod.yml`, `.env.example`, `scripts/db/provision_roles.sh`.
**Modified — docs:** `CLAUDE.md`, `README.md`, `docs/{PROJECT_CONTEXT,PROJECT_HISTORY (append only),IMPLEMENTATION_STATUS,PHASE_PLAN,DECISIONS,ENGINEERING_CONTRACTS,ARCHITECTURE,DATABASE_SCHEMA,API_CONTRACT,TESTING_STRATEGY,DEVELOPMENT_GUIDE}.md`, `docs/PHASES/PHASE_01_FOUNDATION.md` (correction notice + marked corrections), `docs/decisions/ADR-0004, 0005, 0006, 0011, 0013, 0014`.
**Unchanged:** frontend source (no change needed), `.github/workflows/*` (already runs `RUN_LIVE_DB_TESTS=1` with `TEST_ADMIN_DATABASE_URL`; the new skip rule applies automatically), migration `0004` (never edited).
**Deleted:** none. **Local only, not in Git:** `.env` (updated in place), backups in `~/placeme-backups/`.

## 8. Database changes, backup and data preservation

**Development database identity:** container `placeme-postgres` (image `postgres:16-alpine`), named volume `placeme_postgres_data` → `/var/lib/postgresql/data`, database `placeme`, administrator role `placeme` (superuser). Only user database on the server. Data: 2 tenants and 7 users on `northbridge.demo` / `southgate.demo` — synthetic demo data only.

**Backups (outside the repository, directory mode 700, files mode 600):**

| File | Taken | Size | Verification |
|---|---|---|---|
| `~/placeme-backups/placeme-phase01-remediation-20261205-234705.dump` (+ `.roles.sql`, `.list.txt`) | before any credential/container change; DB at `0004` | 32,482 B (roles 1,473 B) | `pg_restore --list` exit 0; 74 TOC entries; `TABLE DATA` for all 7 tables; policies/functions present |
| `~/placeme-backups/placeme-phase01-remediation-pre0005-20261206-000026.dump` (+ `.list.txt`) | after rotation, before `0005` | 32,482 B | `pg_restore --list` OK; 74 entries; 7 `TABLE DATA` |

**Migration `0005_default_acl_member_insert`** (down: `0004_role_separation_rls_audit`; 30-char ID because `alembic_version.version_num` is `varchar(32)` — the first, 34-char ID failed on the disposable DB and the transactional migration rolled back completely): asserts `current_user = placeme_owner`; global default function ACL; drops `tenant_memberships_insert`; creates `tenant_memberships_insert_runtime_student` and `tenant_memberships_insert_provisioning`. Downgrade restores the 0004 policy and the built-in default; no data is touched either way.

**Dev DB row counts** (tenants / users / memberships / profiles / refresh_sessions / audit_logs): before remediation 2 / 7 / 8 / 2 / 5 / 7 at `0004` → after recreation 2 / 7 / 8 / 2 / 5 / 7 → after `0005` 2 / 7 / 8 / 2 / 5 / 7. Subsequent live verification logins added normal application rows (audit 7 → 9, refresh sessions +1); 25 rejected registrations added none. No row was deleted. The 7 demo users' `password_hash` values were replaced (`seed_demo --reset-passwords`).

## 9. Credential rotation (no secret values recorded)

| Credential | Action | Verification |
|---|---|---|
| PostgreSQL administrator (`placeme`) | rotated in the database (SCRAM verifier); `.env` `POSTGRES_PASSWORD` updated | TCP + `scram-sha-256` rule: new → success, previous published → failure |
| `JWT_SECRET` | regenerated (64 hex); backend recreated | `/me` 200 with a newly issued token; token verifies with the new secret only; token re-signed with the published secret → 401 |
| `DEMO_SEED_PASSWORD` | generated (32 chars, local `.env` only); 7 demo accounts reset | new password → 200; published demo password → 401 |
| Runtime (`placeme_app`) / migrator passwords | **not rotated** | 64-char random values, never in Git history (`git log -S` → 0 commits), not in any tracked/untracked file; the database holds only synthetic data; only SCRAM verifiers (not plaintext) were readable through the exposed superuser. Per instruction §3A they were kept, verified unique, and the migrator credential was removed from the API |

Effects: all access tokens signed before the rotation are invalid. Refresh sessions are opaque random tokens stored as SHA-256 hashes (`core/security.py::hash_token`), **not** signed with `JWT_SECRET`, so unexpired, unrevoked refresh sessions can still obtain new access tokens; revoke them in the database if the old secret is believed abused. The previous admin password and JWT placeholder remain in public Git history but no longer grant anything.

## 10. Docker configuration and service environments (names only)

| Service | Env var names received | Host ports |
|---|---|---|
| `postgres` | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `127.0.0.1:5432` |
| `backend` | `APP_NAME`, `APP_ENV`, `LOG_LEVEL`, `CORS_ORIGINS`, `DATABASE_URL`, `JWT_SECRET`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `COOKIE_SECURE`, `ALLOW_PUBLIC_REGISTRATION` | `127.0.0.1:8000` |
| `frontend` | `VITE_API_BASE_URL`, `VITE_PROXY_TARGET`, `VITE_ENABLE_SELF_REGISTRATION` | `127.0.0.1:5173` |
| `migrate` (profile `tools`, one-shot) | `APP_ENV`, `LOG_LEVEL`, `MIGRATION_DATABASE_URL`, `MIGRATION_DB_ROLE`, `DEMO_SEED_PASSWORD` | none |

Commands: `docker compose --profile tools run --rm migrate` (upgrade head) · `… migrate alembic current|heads|check` · `… migrate python -m app.scripts.seed_demo [--reset-passwords]`. Prod: `docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile tools run --rm migrate` (prod image, no bind mounts, `APP_ENV=production`, empty `DEMO_SEED_PASSWORD`; seed refuses production anyway).

## 11. Automated tests and exact results (2026-12-06, branch `mehul`, uncommitted)

All backend commands ran inside the backend container; live tests against a **disposable** `postgres:16-alpine` container (`placeme-test-pg`, database `placeme_test`, no volume) with roles provisioned by `scripts/db/provision_roles.sh` and throwaway passwords passed by variable name only.

| Command | Result |
|---|---|
| `ruff check .` / `ruff format --check .` | All checks passed / 50 files already formatted |
| `alembic upgrade head` on empty disposable DB | 0001 → 0005 applied |
| `alembic heads` / `alembic current` / `alembic check` | `0005_default_acl_member_insert (head)` (only head) / same / "No new upgrade operations detected" |
| `alembic downgrade 0004_role_separation_rls_audit` → `upgrade head` (disposable only) | clean |
| `pytest -v -p no:cacheprovider` (`RUN_LIVE_DB_TESTS=1`, runtime + migrator + disposable-superuser URLs) | **132 passed, 0 failed, 0 skipped** (6.5 s) |
| `pytest -q` without `RUN_LIVE_DB_TESTS` | 45 passed, 87 skipped |
| live run without `TEST_ADMIN_DATABASE_URL` (`tests/test_db_roles.py`) | 21 passed, 2 skipped → **exit status 1** (skips reported as failures) |
| Frontend `npx eslint .` | exit 0; 0 errors, 5 warnings (`react-refresh/only-export-components`, pre-existing) |
| `npx tsc --noEmit` | clean *[corrected §20.3: this checked **0 files** — not evidence; replaced by `npm run typecheck` = `tsc -b`]* |
| `npx vitest run` | 11 passed (2 files) |
| `npx vite build --outDir "$(mktemp -d)"` | built (234.85 kB JS) |
| `docker compose config -q`; dev + prod overlay | valid |
| `git diff --check` | clean (see §17) |

**Regression strength (each new test fails without its fix).** The tests were re-run against copies of the code in a temporary directory inside the container (the running API was not touched), and against the disposable DB downgraded to `0004`:

| Mutation | Result |
|---|---|
| Pool reset hook not installed | 2 failed (session-level leak, failed-reset discard) |
| Owner `SET ROLE` not committed | 1 failed (owner role after rollback) |
| Request ID not validated | 12 failed |
| Login limiter disabled | 3 failed |
| `hide_parameters=False` | 1 failed |
| Audit row written again for rejected registration | 2 failed |
| DB at `0004` (default ACL + membership tests) | 7 failed, 1 passed (owner provisioning, expected to pass under both) |

Test-design corrections during the work: (1) an `AsyncSession` releases its connection on `commit()`, so the first version of the session-level leak test observed the reset too early — rewritten with an explicit `engine.connect()`; (2) `Row.t` attribute names triggered deprecation warnings — renamed; (3) the request-ID audit test counted rows globally and was polluted by the deliberate mutation run on the same disposable DB — now compares before/after. One mutation script was blocked by the session's safety check (it used `rm -rf` inside the container); it was rewritten to use fresh `mktemp -d` directories without any deletion.

## 12. Manual verification (live dev stack)
- `docker compose up -d` recreated all three containers (volume preserved); all healthy.
- `pg_restore --list` on both backups; role list unchanged (`placeme`, `placeme_owner`, `placeme_migrator`, `placeme_app`; no unexpected roles).
- `pg_default_acl`: one global row for `placeme_owner`; `tenant_memberships` policies: `…_insert_provisioning {placeme_owner}`, `…_insert_runtime_student {placeme_app}`, `…_select`, `…_update`.
- Live HTTP: published demo password 401; new demo password 200 (`student`); `/me` 200; forged token 401; 25 × `POST /register` → 403, 0 new audit rows, 25 `auth.registration.rejected` log lines (WARNING, `data: {reason, tenant_slug}`, `request_id` present), 0 occurrences of the submitted password or emails in logs; `X-Request-ID: has space<x>` → UUID, `ok-id_1.2` → echoed, 65 × `a` → UUID; OpenAPI still 13 operations.
- Ports: `nc` to the host's LAN address and `::1` closed for 5432/8000/5173; `127.0.0.1` open.

## 13. Security review (after remediation)
- **RLS scope:** a database-level safeguard against unscoped queries and missing tenant filters. The application binds trusted context only after DB-verified membership; settings are transaction-local; every pool check-in clears them. It is **not** a boundary against arbitrary SQL executed as `placeme_app` (KI-24): such SQL can call `set_config` — and, as the second review demonstrated, thereby forge refresh sessions for any user (account takeover) and enumerate all credentials (§20.1–20.2). Parameterised SQL is mandatory; keeping the migrator and admin credentials out of the API limits escalation from an API compromise to the runtime role's own (minimal) privileges.
- **Audit integrity:** append-only against the normal application runtime role. `placeme_owner` can disable triggers, change RLS or drop the table; a superuser can bypass the triggers. External WORM/anchoring is deferred (KI-27).
- **Credentials:** no published secret is in use; dev services reachable only from this machine; each container sees only its own variables.
- **Logging:** SQLAlchemy does not render bound parameters into error text or logs (`hide_parameters=True`; PostgreSQL's own message may still quote an offending value); the unhandled-exception message carries only the class name (the traceback, which includes SQL text without parameters, is still logged for debugging); no request bodies, passwords or tokens in log events.

## 14. Remaining known issues
KI-24 (forged context → session forgery/account takeover, cross-tenant writes; residual), KI-32 (definer-only session creation — production hardening), KI-27 (audit not tamper-proof against privileged DB users), KI-28 (all emails + hashes enumerable by arbitrary SQL; residual), KI-30 (in-process limiter), KI-13 (security headers still missing), KI-15, KI-18, KI-22, KI-07/08; CI not run on GitHub (KI-21 UNVERIFIED). Full register: [IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md#known-issues-register).

## 15. Deferred production hardening
Shared-store or proxy-level rate limiting with trusted forwarded headers; security headers; tamper-evident audit sink; separate credential-verification path; secret manager instead of `.env`; TLS and `COOKIE_SECURE=true`; `.dockerignore`; Docker image scanning/CI job; refresh-token reuse detection; end-to-end run of the prod overlay.

## 16. Rollback and migration notes
- Code/config: discard the remediation changes (they are uncommitted; Phase 01 changes are interleaved in the same files, so revert selectively by reviewing `git diff`).
- Schema: `docker compose --profile tools run --rm migrate alembic downgrade 0004_role_separation_rls_audit` (data-preserving) — only after a fresh backup; not done on the dev DB.
- Credentials: there is no rollback to the published values; to restore an earlier role state use the roles dump above (administrator only).
- Full restore: `pg_restore --clean --if-exists` from the backup (destructive; administrator only).

## 17. Updated implementation status
KI-23, KI-26, KI-29, KI-31 → RESOLVED; KI-25 → resolved (registration) / mitigated (login); KI-13 → PARTIAL; KI-02 corrected; new KI-27, KI-28, KI-30 open. Matrix updated (Infrastructure, Database roles, Authentication, Multi-tenancy & RLS — scope stated, Registration, Audit, Testing, Production readiness). See [IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md).

## 18. Manual steps still required
1. Independent re-review of this remediation, then the owner's decision to approve Phase 01 and commit/push it (explicit file staging; `.env` and backups must never be staged).
2. Other developers with existing volumes: pull, update `.env` (new `DEMO_SEED_PASSWORD`; replace any value still equal to an old published example; §0.6 of the development guide for the in-database admin password), `docker compose up -d`, then `docker compose --profile tools run --rm migrate`.
3. The demo-account password is now your local `.env` `DEMO_SEED_PASSWORD` (read it locally; it is not documented anywhere).
4. Run the backend CI on GitHub when a PR to `main` is eventually opened.
5. ~~Optional: revoke outstanding refresh sessions issued before the JWT rotation.~~ Done in §20.4 (2026-12-06).

## 19. Completion status and verification date
*Superseded by §20.6.* Original text: **Remediation implemented — pending independent re-review and approval** (verified 2026-12-06). All instruction §12 criteria are DONE except T9 (PARTIAL by nature, residual documented) and the GitHub CI run (UNVERIFIED). Phase 01 is not marked approved. Not committed or pushed; Phase 02 not started.

## 20. Final corrections after the second independent review (2026-12-06)

The second independent review re-verified the code and environment remediation against real PostgreSQL and the running containers and concluded **APPROVABLE WITH REQUIRED FIXES**: (1) correct the KI-24/KI-28 documentation, (2) fix the frontend typecheck command and its evidence, (3) back up the dev DB and revoke refresh sessions created while the administrator password was public. All three are done. Git state before the work: `## mehul...origin/mehul`, HEAD = `origin/mehul` = `af04625`, 48 tracked modified + 26 untracked files (matches the review), `git diff --check` clean.

### 20.1 KI-24 corrected (forged context ⇒ session forgery)
**Precondition:** arbitrary SQL execution as the shared runtime role `placeme_app`, or compromise of the API process. The reviewer found no SQL-injection surface in the inspected code. Demonstrated by the reviewer on a disposable DB: with forged `app.current_user_id`/`app.current_tenant_id` such SQL can insert a `refresh_sessions` row for another user and redeem it through `POST /api/v1/auth/refresh`, obtaining an authenticated session as that user (potentially a **T&P Admin**), and can create users and student enrolments in other tenants. Status: **residual security limitation / production hardening — not resolved, not harmless.** New tracked item **KI-32**: `SECURITY DEFINER` session creation/rotation with the runtime role's direct `INSERT` on `refresh_sessions` revoked (not implemented now). Updated: `IMPLEMENTATION_STATUS.md` (KI-24, KI-32, RLS row), ADR-0005 (final update), `ENGINEERING_CONTRACTS.md` EC-TEN-9, `DATABASE_SCHEMA.md`, `DECISIONS.md` (deferred decisions), `PROJECT_CONTEXT.md`.

### 20.2 KI-28 corrected (all emails + hashes enumerable)
1. `auth_lookup_user_credentials` is restricted to its intended callers (owner + `placeme_app`, exact match, pinned `search_path`). 2. The API and frontend do not expose password hashes through normal responses. 3. **However**, arbitrary SQL as `placeme_app` can use the runtime role's ordinary `SELECT` grants with forged context to enumerate every user's email and Argon2id hash without knowing any email — the reviewer retrieved all **1,067** hashes in the disposable DB. 4. Precondition: arbitrary SQL as the shared runtime role or compromise of the API process. 5. No SQL-injection surface was found in the inspected code. 6. This remains an **architectural security boundary limitation** (not resolved). Updated: `DATABASE_SCHEMA.md`, `IMPLEMENTATION_STATUS.md` KI-28 (severity P3 → P2, conditional), ADR-0011 (inline corrections + final update), this report. No authentication redesign and no separate login role were introduced.

### 20.3 Frontend typecheck corrected
Root `frontend/tsconfig.json` has `"files": []` with project references, so `tsc --noEmit` checked **0 files** (`--listFilesOnly` → 0). `frontend/package.json` `typecheck` changed from `tsc --noEmit` to **`tsc -b`** (the `build` script already used `tsc -b`); `.github/workflows/ci-frontend.yml` already calls `npm run typecheck`, so CI needed no change. All frontend commands ran inside the `placeme-frontend` container (the host `frontend/node_modules` is an empty mount point):

| Check | Result |
|---|---|
| `npm run typecheck` (`tsc -b --verbose --force`) | builds `tsconfig.app.json` (23 `src` files) and `tsconfig.node.json` (`vite.config.ts`, `vitest.config.ts`); exit 0 |
| Deliberate failure: scratch copy (`mktemp -d` inside the container, source copied without `node_modules`), `export const x: number = "…"` appended to `src/App.tsx` | `npm run typecheck` → `TS2322`, **exit 2**; old `tsc --noEmit` on the same copy → exit 0 (missed). Original `src/App.tsx` blob hash identical before/after |
| `npm run lint` | exit 0 — 0 errors, 5 pre-existing `react-refresh/only-export-components` warnings |
| `npm run test` (`vitest run`) | **11 passed** (2 files) |
| `npm run build -- --outDir "$(mktemp -d)"` (`tsc -b && vite build`) | success (234.85 kB JS) |

GitHub CI remains **UNVERIFIED** (no workflow run; workflows trigger on `main`).

### 20.4 Dev DB backup and refresh-session revocation
- **Database identity:** container `placeme-postgres` (`postgres:16-alpine`, PostgreSQL 16.16), volume `placeme_postgres_data`, database `placeme`, administrator role `placeme`; Alembic `0005_default_acl_member_insert`.
- **Backup:** `~/placeme-backups/placeme-phase01-final-prerevoke-20261206-131806.dump` (`pg_dump -Fc` via the container's local socket; no password or URL on any command line), mode 600, 33,624 bytes; `pg_restore --list` exit 0, 91 TOC entries, `TABLE DATA` for all 7 tables (listing saved beside it as `.list.txt`, mode 600).
- **Before:** tenants 2, users 7, memberships 8, profiles 2, audit 9, refresh sessions 6 total / **3 active** (unrevoked and unexpired).
- **Revocation:** no bulk mechanism exists in the code (the service revokes one session at a time by setting `revoked_at`), so the same semantics were applied in **one transaction** (`psql -1`, `ON_ERROR_STOP`) as the PostgreSQL administrator: `UPDATE refresh_sessions SET revoked_at = now() WHERE revoked_at IS NULL` → `UPDATE 3`, committed. No row deleted, no truncation; no identifiers, cookies or tokens displayed.
- **After:** **0 active** sessions; tenants/users/memberships/profiles/audit 2/7/8/2/9; MD5 over the full `audit_logs` content identical before and after; still at `0005`.
- **API still works:** `/health/live` 200, `/health/ready` 200; fresh login (`student@northbridge.demo`) 200 with role `student`; `/auth/me` 200; logout 204; `/auth/me` afterwards 401. This smoke test added its own normal rows (audit 9 → 11, one session that the logout revoked; active sessions remain 0).
- **Effect: all demo users must sign in again.** Runtime and migrator passwords were not rotated (review: unique, strong, absent from Git).

### 20.5 Final automated verification (2026-12-06)
| Command | Result |
|---|---|
| Disposable `postgres:16-alpine` (`placeme-test-pg`, no volume) → `provision_roles.sh` → `alembic upgrade head` | 0001 → 0005; roles: `placeme_app`/`placeme_migrator` login, no superuser/BYPASSRLS |
| `alembic heads` / `alembic check` | `0005_default_acl_member_insert (head)` / "No new upgrade operations detected." |
| `pytest -p no:cacheprovider -q` (`RUN_LIVE_DB_TESTS=1`, runtime + migrator + disposable admin URLs) | **132 passed**, 0 failed, 0 skipped (6.42 s) |
| `ruff check --no-cache .` / `ruff format --check --no-cache .` | All checks passed / 50 files already formatted |
| Frontend | see §20.3 |
| `docker compose config --quiet`; `--profile tools`; dev + prod overlay | all valid |
| Prod overlay resolved ports | `postgres`, `backend`, `migrate`: none published; `frontend`: `80:80` only; no `env_file` anywhere |
| Dev bindings | `127.0.0.1:5432`, `127.0.0.1:8000`, `127.0.0.1:5173` |
| Container env names | `postgres`: `POSTGRES_DB/USER/PASSWORD` only; `backend`: no `MIGRATION_DATABASE_URL`, no admin password, no `.env` in `/app` |
| `.env` | ignored by Git, not tracked, mode 600 |
| Dev DB | `0005`; backup verified; 0 active refresh sessions |

The disposable test database was stopped (container removed by `--rm`). The dev DB was never used for tests.

### 20.6 Completion status
**Phase 01 remediation complete** (2026-12-06). KI-24 and KI-28 are **residual security limitations** (documented, not resolved); KI-32 tracks the session-creation hardening; KI-30 is an in-process limiter, not distributed protection; the GitHub CI run is **UNVERIFIED**. Committed once on `mehul` and pushed to `origin/mehul` as a **controlled hackathon demo candidate**; deployment handoff: [DEPLOYMENT_HANDOFF_PHASE_01.md](../DEPLOYMENT_HANDOFF_PHASE_01.md). Phase 02 not started.
