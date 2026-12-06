# PlaceME — API Contract

> ## ⚠ STATUS (reconciled in Phase 00, 2026-12-05)
> This document is **mostly a planned design** inherited from the original blueprint. **Only the 13 operations in §0 are implemented** (§0 updated for Phase 01). Everything in §1–§3 is **PLANNED** unless §0 or a section note says otherwise. Where this document and the live `/openapi.json` differ, **the running code wins** ([ENGINEERING_CONTRACTS.md §1](ENGINEERING_CONTRACTS.md)).
> Original title was "Initial API Contract"; its planned content is preserved below.

> **Base URL:** `/api/v1`  
> **Serialization:** JSON (`application/json`) with camelCase or snake_case? **Standardize on `snake_case`** in JSON payloads matching Pydantic schemas and PostgreSQL columns (OpenAPI schema serves as single source of truth).  
> **Specification Standard:** Auto-generated OpenAPI 3.1 from FastAPI (`/openapi.json`, disabled or gated in production if required).

---

## 0. Implemented API (verified 2026-12-06, Phase 01 remediation, against live `/openapi.json` and source)

Base path `/api/v1` (health endpoints are unprefixed). Errors are RFC 7807 `application/problem+json` with `type: "about:blank"`, `title`, `status`, `detail`, `instance`, `error_code`, `request_id`, plus `errors[]` on 422 and optional extension members (e.g. `available_roles`). Every response carries `X-Request-ID`.

**Request IDs (remediation):** a client-supplied `X-Request-ID` is accepted only if it matches `^[A-Za-z0-9._-]{1,64}$`; a missing, empty, oversized or malformed value is replaced by a server-generated UUID4. The resolved value is echoed in the `X-Request-ID` response header, in `request_id` of problem responses, in application logs and in `audit_logs.request_id`.

**Cookie auth:** `placeme_access` (JWT, HttpOnly), `placeme_refresh` (opaque, HttpOnly, path `/api/v1/auth`), `placeme_csrf` (readable). All **authenticated** mutating requests must send `X-CSRF-Token` equal to the `placeme_csrf` cookie. `login`, `register` and `refresh` do not require CSRF.

**Tenant and role context (Phase 01, ADR-0012):** the server-side session stores the requested active tenant and role. Optional selector headers `X-Tenant-ID` (UUID) and `X-Active-Role` (role value) may override them per request. Selectors are never trusted: the caller's active memberships are re-read and verified on every tenant-scoped request.

| Situation on a tenant-scoped endpoint | Response |
|---|---|
| No membership in the tenant (or tenant inactive) | `403 AUTH_TENANT_FORBIDDEN` |
| Requested role not (or no longer) held | `403 AUTH_ROLE_FORBIDDEN` + `available_roles` |
| Several roles held and none selected | `409 AUTH_ROLE_SELECTION_REQUIRED` + `available_roles` |
| Exactly one role held, none selected | that role is used |
| Malformed `X-Tenant-ID` / `X-Active-Role` | `400 INVALID_TENANT_HEADER` / `400 INVALID_ROLE_HEADER` |
| No tenant selected at all | `400 TENANT_CONTEXT_REQUIRED` |

| Method | Path | Auth / roles | Request | Success response | Errors (`error_code`) |
|---|---|---|---|---|---|
| GET | `/health/live` | Public | — | `200 {status, service, environment}` | — |
| GET | `/health/ready` | Public | — | `200 {status:"ready", service, environment, checks:{database:"ok"}}` | `503` same shape, `status:"not_ready"` (DB down **or** DB login role refused as privileged) |
| GET | `/api/v1/tenants` | Public | — | `200 [{slug, name}]` — **no UUIDs since Phase 01** | — |
| POST | `/api/v1/auth/register` | Public; **disabled unless `ALLOW_PUBLIC_REGISTRATION=true`** | `{email, password, full_name, tenant_slug, roll_number?, department?, graduation_year?}` | `201 AuthSessionOut` + cookies (only when enabled) | `403 AUTH_REGISTRATION_DISABLED` (default; logged as the application event `auth.registration.rejected`, **not** written to `audit_logs`); when enabled: `404 TENANT_NOT_FOUND`, `409 AUTH_EMAIL_EXISTS`, `409 AUTH_REGISTRATION_CONFLICT`, `422` |
| POST | `/api/v1/auth/login` | Public | `{email, password, tenant_slug?, role?}` | `200 AuthSessionOut` + cookies | `401 AUTH_INVALID_CREDENTIALS`, `403 AUTH_ACCOUNT_DISABLED`, `403 AUTH_NO_MEMBERSHIP`, `403 AUTH_TENANT_FORBIDDEN`, `403 AUTH_ROLE_FORBIDDEN`, **`429 AUTH_RATE_LIMITED`** + `Retry-After` (remediation; in-process, see below) |
| POST | `/api/v1/auth/refresh` | Refresh cookie | — | `200 AuthSessionOut` + rotated cookies (keeps a still-valid role; auto-selects only if exactly one remains) | `401 AUTH_UNAUTHENTICATED`, `401 AUTH_SESSION_EXPIRED` |
| POST | `/api/v1/auth/logout` | Authenticated + CSRF | — | `204` | `401 …`, `403 AUTH_CSRF_INVALID` |
| GET | `/api/v1/auth/me` | Authenticated | — | `200 AuthSessionOut` (role and `is_active` from the DB) | `401 AUTH_UNAUTHENTICATED`, `401 AUTH_SESSION_EXPIRED` |
| POST | `/api/v1/auth/switch-tenant` | Authenticated + CSRF | `{tenant_id, role?}` — same tenant allowed (role switch) | `200 AuthSessionOut` + new cookies (old session revoked) | `403 AUTH_TENANT_FORBIDDEN`, `403 AUTH_ROLE_FORBIDDEN`, `403 AUTH_CSRF_INVALID` |
| GET | `/api/v1/students/me` | active role `student` | — | `200 StudentProfileOut` | `404 STUDENT_NOT_FOUND`, `403 AUTH_FORBIDDEN`, context errors above |
| GET | `/api/v1/students` | `tnp_admin`, `university_admin`, `assessor`, `recruiter` | — | `200 [StudentProfileOut]` (**unpaginated**) | `403 AUTH_FORBIDDEN` |
| POST | `/api/v1/students` | `tnp_admin`, `university_admin` | `{user_id, roll_number, department, graduation_year}` | `201 StudentProfileOut` (tenant from verified context) | `404 STUDENT_USER_NOT_FOUND` (unknown user **or** user in another college), `400 STUDENT_MEMBERSHIP_REQUIRED`, `409 STUDENT_PROFILE_EXISTS`, `409 STUDENT_ROLL_NUMBER_EXISTS`, `409 STUDENT_PROFILE_CONFLICT` |
| GET | `/api/v1/students/{student_id}` | all five roles; `student` limited to own profile | — | `200 StudentProfileOut` | `404 STUDENT_NOT_FOUND`, `403 AUTH_FORBIDDEN` |

**Schemas**
- `AuthSessionOut` = `{user:{id,email,full_name,is_active}, active_tenant_id|null, active_role|null, available_roles:[role], role_selection_required:bool, memberships:[{tenant_id,tenant_slug,tenant_name,role,status}]}` — `memberships` has one entry per (tenant, role); `active_role` is non-null only when it is still a valid membership.
- `StudentProfileOut` = `{id, tenant_id, user_id, roll_number, department, graduation_year}`.
- `role` ∈ `student | tnp_admin | recruiter | assessor | university_admin`.

**Login throttling (remediation, ADR-0015):** failed credential checks (`401 AUTH_INVALID_CREDENTIALS`) are counted per client IP and per email within a window (defaults: 900 s, 30 per IP, 10 per email). Once either limit is reached, login returns `429 AUTH_RATE_LIMITED` with a `Retry-After` header (seconds) for that IP/email — even with a correct password — without touching the database. Known and unknown emails behave identically. The limiter is per process (not shared across workers/instances) and uses the direct peer address. Successful logins are not counted. Refresh is not throttled.

**Phase 01 contract changes (all backward-compatible except where noted):** added `role` to login and switch-tenant requests; added `available_roles` and `role_selection_required` to `AuthSessionOut`; `user.is_active` now reflects the DB; new error codes listed above; **breaking:** `GET /tenants` no longer returns `id`; **behavioural:** registration now returns 403 by default; multi-role users receive 409 until a role is selected. **Remediation (2026-12-06):** new `429 AUTH_RATE_LIMITED` on login; malformed `X-Request-ID` values are replaced instead of echoed; no change to paths or schemas (live OpenAPI still lists 13 operations).

### Differences between this contract's planned design and the implementation

| Planned (§1–§3) | Actual |
|---|---|
| Roles `platform_admin`, `tenant_admin`, `verifier` | Not in code. Code has `tnp_admin`, `university_admin`, `assessor` (+ `student`, `recruiter`), several per user per college |
| `user.is_platform_admin` in login response | Not present |
| Disabled account → `423 ACCOUNT_DISABLED` | `403 AUTH_ACCOUNT_DISABLED` |
| `/health/ready` → `{status, database}` | `{status, service, environment, checks:{database}}` |
| `/auth/refresh` → `{active_tenant_id, active_role}` | Full `AuthSessionOut` |
| `GET /tenants` platform-admin only, paginated; `POST /tenants`, member endpoints | Public `[{slug, name}]`; no tenant/member management endpoints |
| `PUT /students/me`, `PATCH …/academic-record`, CGPA/backlogs/headline | Not implemented |
| Pagination envelope | Not used |
| Error `type` as URL | `about:blank` |
| Audit log API, consent, GitHub, evidence, skills, job roles, gaps, learning, assessments, drives, recruiter, analytics, reports | **NOT IMPLEMENTED** (audit log exists only as a database table, no API) |

---

## 1. API Conventions & Cross-Cutting Headers

### Authentication & Session Transport
- **Zero `localStorage` Tokens:** Authentication uses `HttpOnly`, `SameSite=Lax`, `Secure` (HTTPS) cookies:
  - `placeme_access` (short-lived JWT, e.g., 15 minutes)
  - `placeme_refresh` (opaque rotating refresh token, e.g., 7 days)
- **CSRF Protection:** State-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) from browser origins must include `X-CSRF-Token` matching the non-HttpOnly `placeme_csrf` cookie (or verified `Origin` + SameSite policy).
- **Tenant Context Header:**
  - `X-Tenant-ID: <uuid>` (optional if user has a single active tenant stored in JWT/session; required when operating across multiple tenant memberships).
  - Backend strictly verifies that the authenticated user has an `active` `tenant_memberships` record for `X-Tenant-ID` before setting PostgreSQL RLS `app.current_tenant_id`.

### Correlation & Standard Error Envelope (RFC 7807)
Every response returns `X-Request-ID`. Errors use `application/problem+json`:
```json
{
  "type": "https://placeme.local/errors/forbidden",
  "title": "Insufficient permissions",
  "status": 403,
  "detail": "Only verifiers or tenant admins may verify evidence items.",
  "instance": "/api/v1/evidence/7f3c.../review",
  "error_code": "AUTH_FORBIDDEN",
  "request_id": "req_01J..."
}
```

### Standard Pagination Envelope
```json
{
  "items": [],
  "total": 42,
  "limit": 20,
  "offset": 0
}
```

---

## 2. Role-Based Access Control (RBAC) Matrix

> **Status: PLANNED design with non-code role names.** The implemented roles are `student`, `tnp_admin`, `recruiter`, `assessor`, `university_admin`; the table below uses the blueprint's names (`platform_admin`, `tenant_admin`, `verifier`). The mapping is **undecided** (see [DECISIONS.md](DECISIONS.md) open questions).

| Role | Scope | Capabilities |
|---|---|---|
| `platform_admin` | Platform | Create/manage `tenants`, canonical `skills`, `organizations`. No silent bypass of student privacy. |
| `tenant_admin` | Single Tenant | Manage campus members, drives, immutable eligibility rule versions, job roles, assessments, view analytics/fairness/audit logs. |
| `verifier` | Single Tenant | Review submitted student evidence items, verify or reject with rationale, revoke compromised evidence. |
| `recruiter` | Single Tenant (via membership + `organization_id`) | View assigned drives, search/shortlist **consented** students, view explainable eligibility & verified skills. |
| `student` | Single Tenant (Self) | Manage own academic profile, authorize/revoke GitHub repos, submit evidence, run skill-gap analysis, take assessments, grant/revoke consents, apply to drives. |

---

## 3. Endpoint Specifications

### 3.1 Health & Observability
> **Status: DONE** (see §0 for the actual response shape — it differs from the table below).

| Method | Path | Auth | Purpose & Response |
|---|---|---|---|
| `GET` | `/health/live` | Public | `200 {"status": "ok"}` — process liveness. |
| `GET` | `/health/ready` | Public | `200 {"status": "ready", "database": "ok"}` or `503` — verifies PostgreSQL connectivity. |

### 3.2 Authentication & Tenant Context (`identity`)
> **Status: PARTIAL.** `login`, `refresh`, `logout`, `me`, `switch-tenant` are implemented (with the differences listed in §0); `register` exists but is not described here.

| Method | Path | Auth | Request / Response Contract |
|---|---|---|---|
| `POST` | `/api/v1/auth/login` | Public | Req: `{email, password, tenant_slug?}`<br>Res `200`: `{user: {id, email, full_name, is_platform_admin}, active_tenant_id, active_role, memberships: [...]}` + sets HttpOnly cookies.<br>Errors: `401 AUTH_INVALID_CREDENTIALS`, `423 ACCOUNT_DISABLED`. |
| `POST` | `/api/v1/auth/refresh` | Cookie | Rotates refresh token; `200 {active_tenant_id, active_role}` or `401`. |
| `POST` | `/api/v1/auth/logout` | Authenticated | Revokes current `refresh_sessions` row, clears cookies. `204 No Content`. |
| `GET` | `/api/v1/auth/me` | Authenticated | Returns current user, active tenant context, role, and memberships. |
| `POST` | `/api/v1/auth/switch-tenant` | Authenticated | Req: `{tenant_id}` -> verifies membership, re-issues `placeme_access` scoped to new tenant. `200`. |

### 3.3 Tenants & Memberships (`identity`)
> **Status: NOT IMPLEMENTED** as designed below. Only a public `GET /api/v1/tenants` exists (§0).

| Method | Path | Role | Contract |
|---|---|---|---|
| `POST` | `/api/v1/tenants` | `platform_admin` | Req: `{slug, name, settings?}` -> `201 TenantOut`. |
| `GET` | `/api/v1/tenants` | `platform_admin` | Paginated list of tenants. |
| `POST` | `/api/v1/tenants/{tenant_id}/members` | `tenant_admin` / `platform_admin` | Req: `{email, full_name, role, organization_id?}` -> `201 MembershipOut`. |
| `GET` | `/api/v1/tenants/{tenant_id}/members` | `tenant_admin` | Filterable by `role`, `status`. |

### 3.4 Student Profiles (`students`)
> **Status: PARTIAL.** Implemented: `GET /students/me`, `GET /students/{id}`, plus `GET /students` and `POST /students` (not listed below). `PUT /students/me` and `PATCH …/academic-record` are **PLANNED**.

| Method | Path | Role | Contract |
|---|---|---|---|
| `GET` | `/api/v1/students/me` | `student` | `200 StudentProfileOut` (academic info, CGPA, active backlogs, completeness). |
| `PUT` | `/api/v1/students/me` | `student` | Req: `{headline?, target_role_ids?}` (Note: authoritative `cgpa`, `roll_number`, `active_backlogs` are admin-controlled or locked once verified, configurable per tenant policy). |
| `GET` | `/api/v1/students/{student_id}` | `tenant_admin`, `verifier`, or consented `recruiter` | Returns profile; enforces blind screening & consent check when caller is `recruiter`. |
| `PATCH` | `/api/v1/students/{student_id}/academic-record` | `tenant_admin` | Req: `{cgpa, active_backlogs, department, graduation_year}` -> `200` + audit log entry. |

### 3.5 GitHub Integration (`github_integration`)
> **Status: PLANNED — NOT IMPLEMENTED.** Deferred to Phase 05.

> **Security Rule:** No endpoint ever returns `encrypted_access_token` or raw GitHub OAuth credentials.

| Method | Path | Role | Contract |
|---|---|---|---|
| `POST` | `/api/v1/integrations/github/authorize` | `student` | Returns `{authorization_url, state}` (PKCE/CSRF state stored server-side). |
| `GET` | `/api/v1/integrations/github/callback` | `student` (via OAuth redirect) | Exchanges code server-side, encrypts & stores token, records read-only scopes, redirects to `/student/integrations/github?connected=true`. |
| `GET` | `/api/v1/integrations/github/connection` | `student` | `200 {status, github_username, scopes_granted, authorized_at, authorized_repos_count}` (`404` if not connected). |
| `GET` | `/api/v1/integrations/github/available-repos` | `student` | Lists repos visible to the installation/grant so student can select specific ones. |
| `PUT` | `/api/v1/integrations/github/repos` | `student` | Req: `{repositories: [{repo_external_id, full_name, default_branch, is_private, is_enabled}]}` -> saves explicit allowlist. |
| `POST` | `/api/v1/integrations/github/sync` | `student` | Triggers non-executing read-only metadata sync on `is_enabled=true` allowlisted repos. `202 {job_id, status: "pending"}`. |
| `GET` | `/api/v1/integrations/github/sync/{job_id}` | `student` | Polls sync status & extracted repository metadata summary. |
| `DELETE` | `/api/v1/integrations/github/connection` | `student` | Revokes GitHub token, clears `encrypted_access_token`, sets `status='revoked'`, logs audit event. `204`. |

### 3.6 Skill Taxonomy & Evidence Verification (`taxonomy`, `evidence`)
> **Status: PLANNED — NOT IMPLEMENTED.** Phase 02. Note: competency state names will follow [ADR-0007](decisions/ADR-0007-evidence-status-vs-competency-state.md).

| Method | Path | Role | Contract |
|---|---|---|---|
| `GET` | `/api/v1/skills` | Any authenticated | Query: `?search=&category_id=&limit=&offset=` -> canonical + tenant skills. |
| `POST` | `/api/v1/skills` | `platform_admin` (canonical) / `tenant_admin` (tenant) | Req: `{category_id, slug, name, aliases}` -> `201 SkillOut`. |
| `GET` | `/api/v1/students/{student_id}/competencies` | Self, `verifier`, `tenant_admin`, consented `recruiter` | Returns deterministic `student_skill_profiles` + backing verified evidence IDs. |
| `POST` | `/api/v1/evidence` | `student` | Req: `{source_type, title, description, external_url?, source_metadata?, skill_claims: [{skill_id, claimed_level}]}` -> `201` in `draft` state. |
| `GET` | `/api/v1/evidence` | `student` (own) / `verifier` & `tenant_admin` (tenant queue) | Filter by `status`, `source_type`, `student_id`. |
| `POST` | `/api/v1/evidence/{evidence_id}/submit` | `student` | Transitions `draft` -> `submitted` (validates at least 1 skill claim). `200`. |
| `POST` | `/api/v1/evidence/{evidence_id}/review` | `verifier`, `tenant_admin` | Req: `{decision: "verify" | "reject" | "revoke", rationale, verified_claims?: [{skill_id, verified_level}]}` -> deterministic transition + recalculates `student_skill_profiles` + writes `audit_logs`. `200`. |

### 3.7 Job Roles, Skill-Gap Analysis & Learning Paths (`job_roles`, `skill_gap`)
> **Status: PLANNED — NOT IMPLEMENTED.** Phase 03.

| Method | Path | Role | Contract |
|---|---|---|---|
| `POST` | `/api/v1/job-roles` | `tenant_admin`, `recruiter` | Req: `{title, level, description?, required_skills: [{skill_id, required_level, weight, is_mandatory}]}` -> `201`. |
| `GET` | `/api/v1/job-roles` | Any authenticated | Lists active tenant job roles. |
| `POST` | `/api/v1/job-roles/parse-jd` | `tenant_admin`, `recruiter` | Req: `{raw_description}` -> invokes `JDParserAdapter`; returns `{status: "rule_based"|"ai_assisted"|"not_configured", suggested_skills: [...]}` (never auto-saves). |
| `POST` | `/api/v1/skill-gaps/analyze` | `student`, `tenant_admin` | Req: `{job_role_id, student_id?}` -> computes deterministic gap & persists `skill_gap_snapshots`. `201 SkillGapSnapshotOut`. |
| `GET` | `/api/v1/skill-gaps/{snapshot_id}` | Self, `tenant_admin` | Returns readiness score and per-skill deterministic breakdown. |
| `POST` | `/api/v1/learning-paths` | `student` | Req: `{gap_snapshot_id}` -> generates ordered learning milestones for non-zero gaps. `201`. |
| `PATCH` | `/api/v1/learning-paths/{path_id}/items/{item_id}` | `student` | Req: `{status: "pending" | "in_progress" | "completed"}` -> `200`. |

### 3.8 Assessments (`assessments`)
> **Status: PLANNED — NOT IMPLEMENTED.** Phase 06.

| Method | Path | Role | Contract |
|---|---|---|---|
| `POST` | `/api/v1/assessments` | `tenant_admin`, `verifier` | Creates assessment + questions (`201`). |
| `GET` | `/api/v1/assessments` | Any authenticated | Lists published assessments (admins see drafts too). |
| `POST` | `/api/v1/assessments/{assessment_id}/attempts` | `student` | Starts timed attempt; returns questions **without `correct_option_ids`**. `201`. |
| `POST` | `/api/v1/assessments/attempts/{attempt_id}/submit` | `student` | Req: `{answers: {question_id: [option_ids]}}` -> deterministic score, enforces deadline, updates `student_skill_profiles` if passed. `200`. |

### 3.9 Placement Drives, Versioned Rules & Applications (`drives`)
> **Status: PLANNED — NOT IMPLEMENTED.** Phase 06.

| Method | Path | Role | Contract |
|---|---|---|---|
| `POST` | `/api/v1/drives` | `tenant_admin` | Req: `{organization_id, job_role_id?, title, description?, application_deadline?, blind_screening_enabled}` -> `201` (`draft`). |
| `POST` | `/api/v1/drives/{drive_id}/rules` | `tenant_admin` | Req: `{rules_spec: {min_cgpa, max_backlogs, allowed_departments, graduation_years, required_skills}, publish: bool}` -> creates monotonic `version`. Published versions are immutable. `201`. |
| `POST` | `/api/v1/drives/{drive_id}/publish` | `tenant_admin` | Transitions drive `draft` -> `open` (requires a published rule version; `422` otherwise). |
| `GET` | `/api/v1/drives` | Any tenant member | Lists drives (students see `open`/`closed`, admins see all, recruiters see assigned org drives). |
| `POST` | `/api/v1/drives/{drive_id}/check-eligibility` | `student` | Dry-run deterministic eligibility preview against active published rule version (does not submit application). |
| `POST` | `/api/v1/drives/{drive_id}/apply` | `student` | Req: `{consent_granted: true}` -> creates `consent_records` entry, runs & persists immutable `eligibility_evaluations` snapshot, creates `drive_applications` row. `201`. |
| `POST` | `/api/v1/drives/{drive_id}/evaluate-batch` | `tenant_admin` | Re-evaluates applicants under the active `rule_version_id` and records immutable `eligibility_evaluations`. |

### 3.10 Recruiter Discovery & Shortlists (`recruiter`)
> **Status: PLANNED — NOT IMPLEMENTED.** Phase 07.

| Method | Path | Role | Contract |
|---|---|---|---|
| `GET` | `/api/v1/recruiter/candidates` | `recruiter` | Query: `?drive_id=&skill_ids=&min_level=&eligible_only=true` -> returns **only** students with active `consent_records` (`recruiter_discovery` or `drive_application` for that drive). Respects `blind_screening_enabled`. |
| `POST` | `/api/v1/recruiter/shortlists` | `recruiter` | Req: `{drive_id?, student_id, notes?}` -> `201` (verifies consent + logs audit event). |
| `GET` | `/api/v1/recruiter/shortlists` | `recruiter` | Lists recruiter's shortlisted candidates in current tenant. |

### 3.11 Governance, Fairness & Analytics (`governance`, `analytics`)
> **Status: PLANNED — NOT IMPLEMENTED.** Audit-log foundation proposed for Phase 01; the rest Phase 07.

| Method | Path | Role | Contract |
|---|---|---|---|
| `GET` | `/api/v1/consents/me` | `student` | Lists active and historical consent records. |
| `POST` | `/api/v1/consents` | `student` | Req: `{purpose, scope_target_id?}` -> `201`. |
| `DELETE` | `/api/v1/consents/{consent_id}` | `student` | Revokes consent immediately (`revoked_at = now()`) + logs audit event. `200`. |
| `GET` | `/api/v1/audit-logs` | `tenant_admin` (tenant) / `student` (own resource events) | Query: `?action=&resource_type=&from=&to=&limit=&offset=`. |
| `GET` | `/api/v1/analytics/placement` | `tenant_admin` | Returns placement funnel counts, top verified skills, role readiness averages. |
| `GET` | `/api/v1/analytics/fairness` | `tenant_admin` | Query: `?drive_id=&dimension=department|graduation_year` -> returns deterministic selection-rate ratios with $k$-anonymity ($k \ge 5$) suppression. |
| `POST` | `/api/v1/reports` | `tenant_admin` | Req: `{report_type, format: "json"|"csv", parameters}` -> `201 ReportOut`. |
| `GET` | `/api/v1/reports/{report_id}/download` | `tenant_admin` | Streams generated CSV/JSON report + writes audit event. |
