# PlaceME — Initial API Contract

> **Base URL:** `/api/v1`  
> **Serialization:** JSON (`application/json`) with camelCase or snake_case? **Standardize on `snake_case`** in JSON payloads matching Pydantic schemas and PostgreSQL columns (OpenAPI schema serves as single source of truth).  
> **Specification Standard:** Auto-generated OpenAPI 3.1 from FastAPI (`/openapi.json`, disabled or gated in production if required).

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
| Method | Path | Auth | Purpose & Response |
|---|---|---|---|
| `GET` | `/health/live` | Public | `200 {"status": "ok"}` — process liveness. |
| `GET` | `/health/ready` | Public | `200 {"status": "ready", "database": "ok"}` or `503` — verifies PostgreSQL connectivity. |

### 3.2 Authentication & Tenant Context (`identity`)
| Method | Path | Auth | Request / Response Contract |
|---|---|---|---|
| `POST` | `/api/v1/auth/login` | Public | Req: `{email, password, tenant_slug?}`<br>Res `200`: `{user: {id, email, full_name, is_platform_admin}, active_tenant_id, active_role, memberships: [...]}` + sets HttpOnly cookies.<br>Errors: `401 AUTH_INVALID_CREDENTIALS`, `423 ACCOUNT_DISABLED`. |
| `POST` | `/api/v1/auth/refresh` | Cookie | Rotates refresh token; `200 {active_tenant_id, active_role}` or `401`. |
| `POST` | `/api/v1/auth/logout` | Authenticated | Revokes current `refresh_sessions` row, clears cookies. `204 No Content`. |
| `GET` | `/api/v1/auth/me` | Authenticated | Returns current user, active tenant context, role, and memberships. |
| `POST` | `/api/v1/auth/switch-tenant` | Authenticated | Req: `{tenant_id}` -> verifies membership, re-issues `placeme_access` scoped to new tenant. `200`. |

### 3.3 Tenants & Memberships (`identity`)
| Method | Path | Role | Contract |
|---|---|---|---|
| `POST` | `/api/v1/tenants` | `platform_admin` | Req: `{slug, name, settings?}` -> `201 TenantOut`. |
| `GET` | `/api/v1/tenants` | `platform_admin` | Paginated list of tenants. |
| `POST` | `/api/v1/tenants/{tenant_id}/members` | `tenant_admin` / `platform_admin` | Req: `{email, full_name, role, organization_id?}` -> `201 MembershipOut`. |
| `GET` | `/api/v1/tenants/{tenant_id}/members` | `tenant_admin` | Filterable by `role`, `status`. |

### 3.4 Student Profiles (`students`)
| Method | Path | Role | Contract |
|---|---|---|---|
| `GET` | `/api/v1/students/me` | `student` | `200 StudentProfileOut` (academic info, CGPA, active backlogs, completeness). |
| `PUT` | `/api/v1/students/me` | `student` | Req: `{headline?, target_role_ids?}` (Note: authoritative `cgpa`, `roll_number`, `active_backlogs` are admin-controlled or locked once verified, configurable per tenant policy). |
| `GET` | `/api/v1/students/{student_id}` | `tenant_admin`, `verifier`, or consented `recruiter` | Returns profile; enforces blind screening & consent check when caller is `recruiter`. |
| `PATCH` | `/api/v1/students/{student_id}/academic-record` | `tenant_admin` | Req: `{cgpa, active_backlogs, department, graduation_year}` -> `200` + audit log entry. |

### 3.5 GitHub Integration (`github_integration`)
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
| Method | Path | Role | Contract |
|---|---|---|---|
| `POST` | `/api/v1/assessments` | `tenant_admin`, `verifier` | Creates assessment + questions (`201`). |
| `GET` | `/api/v1/assessments` | Any authenticated | Lists published assessments (admins see drafts too). |
| `POST` | `/api/v1/assessments/{assessment_id}/attempts` | `student` | Starts timed attempt; returns questions **without `correct_option_ids`**. `201`. |
| `POST` | `/api/v1/assessments/attempts/{attempt_id}/submit` | `student` | Req: `{answers: {question_id: [option_ids]}}` -> deterministic score, enforces deadline, updates `student_skill_profiles` if passed. `200`. |

### 3.9 Placement Drives, Versioned Rules & Applications (`drives`)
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
| Method | Path | Role | Contract |
|---|---|---|---|
| `GET` | `/api/v1/recruiter/candidates` | `recruiter` | Query: `?drive_id=&skill_ids=&min_level=&eligible_only=true` -> returns **only** students with active `consent_records` (`recruiter_discovery` or `drive_application` for that drive). Respects `blind_screening_enabled`. |
| `POST` | `/api/v1/recruiter/shortlists` | `recruiter` | Req: `{drive_id?, student_id, notes?}` -> `201` (verifies consent + logs audit event). |
| `GET` | `/api/v1/recruiter/shortlists` | `recruiter` | Lists recruiter's shortlisted candidates in current tenant. |

### 3.11 Governance, Fairness & Analytics (`governance`, `analytics`)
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
