# PlaceME — Implementation Status

> **Last verified:** 2026-12-05 · **Baseline commit:** `f001d06` (Phase 00 documentation changes uncommitted at time of writing)
> **Maintenance rule:** Update this file at the end of **every** phase. Status reflects *verified source code and tests*, not documentation or roadmap.

## Status labels

| Label | Meaning |
|---|---|
| DONE | Implemented **and** verified (tests or direct inspection) |
| PARTIAL | Implemented but with incomplete behaviour or known gaps |
| SCAFFOLDED | Structure exists; functionality is missing |
| MOCKED | Synthetic, hardcoded or demonstration data |
| PLANNED | Approved or proposed future work (see [PHASE_PLAN.md](PHASE_PLAN.md)) |
| NOT IMPLEMENTED | No meaningful implementation exists |
| UNVERIFIED | Cannot currently be confirmed |

## Verification record for this snapshot

| Check | How verified | Result |
|---|---|---|
| Backend tests | Pre-Phase-00 audit run, 2026-12-05, against a throwaway PostgreSQL 16 container, `RUN_LIVE_DB_TESTS=1` | **15 passed** (re-confirmed 15 collected in Phase 00; not re-executed) |
| Frontend tests | Same audit | **4 passed** (4 `it(...)` blocks present in Phase 00) |
| Ruff lint / format | Same audit | pass / 36 files formatted |
| ESLint / `tsc --noEmit` / `vite build` | Same audit | 0 errors (4 `react-refresh` warnings) / clean / success |
| Live DB state | Read-only `psql` against the dev container, re-checked in Phase 00 | Alembic head `0003_rls_app_role`; app role `placeme` is **superuser + BYPASSRLS**; `placeme_app` is `NOLOGIN` |
| Live API surface | `GET /openapi.json` | 13 operations (listed in [API_CONTRACT.md §0](API_CONTRACT.md)) |
| GitHub Actions results | — | **UNVERIFIED** (workflow files inspected; remote run history not accessible) |

No application tests were run in Phase 00 (documentation-only phase).

---

## Status matrix

| Area | Status | What is actually present | Source / test references | Remaining work |
|---|---|---|---|---|
| **Infrastructure (local dev)** | DONE | Compose stack: `postgres:16-alpine` (named volume), FastAPI backend, Vite frontend; health checks; `.env.example` | `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `scripts/smoke_check.sh` | Restart-persistence not tested (UNVERIFIED) |
| **Authentication** | PARTIAL | Register (student only), login, refresh with rotation, logout, `/me`, switch-tenant; Argon2id; JWT access cookie; opaque hashed refresh sessions; CSRF double-submit | `identity/service.py`, `identity/router.py`, `core/security.py`, `identity/dependencies.py`; `tests/test_auth_tenancy.py` | Rate limiting/lockout, password reset, email verification, refresh-reuse detection, gated registration (KI-03, KI-13, KI-18) |
| **Multi-tenancy** | PARTIAL | `tenants`, `tenant_memberships`, per-request membership validation, `X-Tenant-ID` override gated by membership, per-transaction RLS settings, RLS policies on 2 tables | `dependencies.py:196-241`, `repository.py:13-26`, `0002_…rls.py:245-274` | **Runtime role bypasses RLS (KI-01/KI-02)**; multi-role membership bug (KI-04); no tenant admin/onboarding API |
| **Student management** | PARTIAL | `GET/POST /students`, `GET /students/me`, `GET /students/{id}` with role checks | `students/router.py`, `students/service.py`; integration test | Input validation/ownership checks on create (KI-05); no update/delete; no UI |
| **Student profiles** | PARTIAL | Table `student_profiles`: roll_number, department, graduation_year | `students/models.py`, `0002` | Planned fields (CGPA, backlogs, degree, target roles…) absent |
| **Evidence management** | NOT IMPLEMENTED | — | — | Phase 02 |
| **Competency system** | NOT IMPLEMENTED | — | — | Phase 02 |
| **Role intelligence (JDs)** | NOT IMPLEMENTED | — | — | Phase 03 |
| **Skill-gap engine** | NOT IMPLEMENTED | — | — | Phase 03 |
| **Learning-path recommendations** | NOT IMPLEMENTED | — | — | Phase 03 |
| **GitHub integration** | NOT IMPLEMENTED | Only a design in `ARCHITECTURE.md`; no code, no env vars | — | Phase 05 |
| **Assessments** | NOT IMPLEMENTED | — | — | Phase 06 |
| **Placement orchestration** | NOT IMPLEMENTED | — | — | Phase 06–07 |
| **Student workspace (UI)** | SCAFFOLDED | `/student` renders session/tenant card only | `frontend/src/App.tsx:49-60`, `pages/RoleDashboardPage.tsx` | Everything product-facing |
| **T&P dashboard (UI)** | SCAFFOLDED | `/tnp` placeholder | same | Phase 07 |
| **Recruiter portal (UI)** | SCAFFOLDED | `/recruiter` placeholder | same | Phase 07 |
| **Assessor workspace (UI)** | SCAFFOLDED | `/assessor` placeholder | same | Phase 02+ |
| **University-admin workspace (UI)** | SCAFFOLDED | `/university-admin` placeholder | same | later |
| **Audit and governance** | NOT IMPLEMENTED | No `audit_logs` table or writer; no consent records | — | Phase 01 (audit foundation), later phases |
| **Agentic / AI / ML** | NOT IMPLEMENTED | Word "Agentic" appears only in app description strings | `app/main.py:48` | Phase 08 |
| **Testing** | PARTIAL | 15 backend + 4 frontend tests; ruff, ESLint, tsc configured | `backend/tests/`, `frontend/src/App.test.tsx` | Runtime-role isolation tests; refresh/tenant-switch/error-path tests; migration tests; E2E |
| **CI/CD** | PARTIAL | Backend and frontend lint/test/build workflows | `.github/workflows/` | No Docker build/scan job, no deploy; CI DB user is also a superuser; remote run status UNVERIFIED |
| **Production readiness** | SCAFFOLDED | `docker-compose.prod.yml` + `prod` image targets | `docker-compose.prod.yml` | Untested; no TLS, secure-cookie default, runtime/owner role split, backups, security headers |
| **Documentation** | PARTIAL → reconciled in Phase 00 | Governance docs created; legacy docs annotated | `docs/` | Keep in sync every phase |

---

## Known issues register

Severity: **P0** critical · **P1** high · **P2** medium · **P3** low. "Confirmed" = verified by live inspection or test; "code-inspection" = confirmed by reading source, failure not reproduced.

| ID | Sev | Issue | Evidence | Target |
|---|---|---|---|---|
| KI-01 | **P0** | Runtime DB role is a superuser with `BYPASSRLS`; RLS is **not enforced** for API traffic. Isolation currently relies only on explicit `WHERE tenant_id` filters. *Confirmed live* (`pg_roles`; probe on throwaway DB showed superuser sees all tenants' rows while `placeme_app` sees none without context). | `docker-compose.yml` / `.env` (DB user = `POSTGRES_USER`), `0003_rls_app_role.py` | Phase 01 |
| KI-02 | **P0** | `placeme_app` is `NOLOGIN` and never used by the app; over-broad grants, no default privileges for future tables. *Confirmed live.* | `0003_rls_app_role.py:19-34` | Phase 01 |
| KI-03 | P1 | `POST /auth/register` lets anyone create a student membership in any college via public tenant slug (`GET /tenants` is public). Registered users appear in staff/recruiter student lists. *Code-inspection + live route list.* | `identity/service.py:119`, `identity/router.py:168` | Phase 01 |
| KI-04 | P1 | `get_active_membership` uses `scalar_one_or_none()`, but `UNIQUE(tenant_id,user_id,role)` allows several roles per tenant → `MultipleResultsFound` (HTTP 500). *Code-inspection.* | `identity/repository.py:69-82`, `models.py:77` | Phase 01 |
| KI-05 | P1 | `POST /students` accepts any `user_id` with no existence/tenant-membership check; FK or duplicate `roll_number` violations are unhandled (500). Commit happens inside the repository. *Code-inspection.* | `students/service.py:73-98`, `students/repository.py:46-65` | Phase 01 |
| KI-06 | P1 | No audit-log system (table, writer, API). | — | Phase 01 (foundation) |
| KI-07 | P1 | Student/T&P/recruiter/assessor screens are placeholders. | `pages/RoleDashboardPage.tsx` | Phases 02–07 |
| KI-08 | P1 | No evidence, competency, JD, gap, learning, assessment, placement or AI implementation. | repo-wide search | Phases 02–08 |
| KI-09 | P2 | Architecture/API/schema docs described a far larger system than the code. | see Phase 00 corrections | **Addressed in Phase 00** (annotated; planned designs retained) |
| KI-10 | P2 | Small test surface (auth/tenancy/health only); tests do not run as runtime role. | `backend/tests/` | Phase 01 onward |
| KI-11 | P2 | README's documented test command (`RUN_LIVE_DB_TESTS=1 … pytest`) runs against `DATABASE_URL` = the **dev/demo DB**; the integration test creates tenants/users and never deletes them. | `README.md` (test section), `tests/test_auth_tenancy.py` (no cleanup) | **Warning added in Phase 00**; proper isolation in Phase 01 |
| KI-12 | P2 | `GET /tenants` is public (lists all active colleges). Intentional for sign-up UX, but enables enumeration. | `identity/router.py:168` | Phase 01 (with KI-03) |
| KI-13 | P2 | No login rate limiting/lockout; no security headers (CSP, HSTS, X-Frame-Options, nosniff). Login timing/409 leak account existence. | live header probe; `service.py:199-206` | Phase 01 |
| KI-14 | P2 | Frontend: no 401→refresh→retry in `apiRequest`; tenant switch (`AppShell.tsx:105`) does not navigate, so a role change lands on `/unauthorized` (code-inspection); switch errors unhandled. | `lib/api-client.ts`, `layout/AppShell.tsx` | Phase 01/02 |
| KI-15 | P2 | Root `.dockerignore` does not apply to `./backend` / `./frontend` build contexts (none exist there). Prod compose lacks `COOKIE_SECURE`, TLS, proxy headers. | `docker-compose*.yml`, file listing | Phase 01 / pre-production |
| KI-16 | P3 | `vite` is not a direct devDependency (resolved transitively via `vitest`, v5.4.21). | `frontend/package.json`, lockfile | Phase 01 housekeeping |
| KI-17 | P3 | `PROJECT_HISTORY.md` links use a teammate's absolute local paths (`file:///Users/<teammate>/…`) and are dead on other machines. Preserved (history is append-only); see correction record. | `docs/PROJECT_HISTORY.md` | Left as-is by design |
| KI-18 | P2 | Refresh rotation has no reuse detection (a replayed revoked token returns 401 but does not revoke the session family). | `identity/service.py:252-302` | Phase 01 (optional) |
| KI-19 | P3 | `/auth/me` hardcodes `is_active=True` and echoes the JWT role claim rather than the DB membership; `commit()` is called inside service/repository functions (no unit of work). | `identity/router.py:113-139` | Opportunistic |
| KI-20 | P3 | `frontend/src/pages/DashboardPage.tsx` is unused dead code. | no importers | Opportunistic |
| KI-21 | P2 | CI backend job connects as a superuser, so CI cannot detect RLS bypass either. | `.github/workflows/ci-backend.yml` | Phase 01 |
