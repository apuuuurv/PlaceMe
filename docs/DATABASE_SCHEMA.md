# PlaceME — Database Schema & Entity Relationship Plan

> ## ⚠ STATUS (reconciled in Phase 00, 2026-12-05)
> This document combines the **real schema (§0)** with the original **planned design (§1–§5)**. Only **6 application tables** exist (plus `alembic_version`). Every table not listed in §0 is **PLANNED — NOT IMPLEMENTED**. The migrations in `backend/alembic/versions/` and the live database outrank this document ([ENGINEERING_CONTRACTS.md §1](ENGINEERING_CONTRACTS.md)).
> **Phase 01 (2026-12-05):** the earlier critical finding (KI-01/KI-02 — application connected as a superuser, so RLS was bypassed) is **resolved**: the API now runs as the non-superuser role `placeme_app` and RLS is enforced ([ADR-0006](decisions/ADR-0006-separate-runtime-and-migration-db-roles.md), [ADR-0011](decisions/ADR-0011-table-classification-and-preauth-lookups.md)).
> **Phase 01 remediation (2026-12-06):** migration `0005` fixes the ineffective function default-privilege revoke and restricts runtime membership inserts to students; the audit integrity claim is corrected to "append-only against the runtime role" ([PHASES/PHASE_01_REMEDIATION.md](PHASES/PHASE_01_REMEDIATION.md)).

> **Database Engine:** PostgreSQL 16  
> **ORM / Migration Tool:** SQLAlchemy 2.x + Alembic (strictly migration-driven; no `create_all()` at runtime)  
> **Primary Keys:** `UUID` across all entities

---

## 0. Implemented schema (verified 2026-12-06, Phase 01 remediation)

Alembic head: **`0005_default_acl_member_insert`** (single head). Models: `identity/models.py`, `students/models.py`, `audit/models.py`. Naming convention `ix_/uq_/ck_/fk_/pk_` (`core/database.py`). All PKs are UUID; timestamps `TIMESTAMPTZ`. Verified on the dev database (migrated in place) and on fresh disposable databases (`alembic check`: no model drift).

| Migration | Content |
|---|---|
| `0001_initial_baseline` | Empty baseline |
| `0002_identity_and_tenant_rls` | `tenants`, `users`, `tenant_memberships`, `refresh_sessions`, `student_profiles`; RLS (enable + force) on memberships and profiles |
| `0003_rls_app_role` | *(historical)* `placeme_app` NOLOGIN role; blanket CRUD grants — superseded by 0004 |
| `0004_role_separation_rls_audit` | Least-privilege runtime grants; membership policies split by command; RLS on `users` (self) and `refresh_sessions` (owner); `SECURITY DEFINER` pre-auth lookups; `refresh_sessions.active_role`; `audit_logs` + append-only triggers; a schema-scoped default-privilege statement that turned out to be **ineffective** (see 0005). **Requires** roles from `scripts/db/provision_roles.sh` and runs only as `placeme_owner` |
| `0005_default_acl_member_insert` | *(Phase 01 remediation)* **Global** `ALTER DEFAULT PRIVILEGES FOR ROLE placeme_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC` (the 0004 `IN SCHEMA public` form cannot revoke a global default, so nothing had been recorded); replaces `tenant_memberships_insert` with `tenant_memberships_insert_runtime_student` (`placeme_app`: student, own user, own tenant only) and `tenant_memberships_insert_provisioning` (`placeme_owner`). Runs only as `placeme_owner`. Downgrade restores the 0004 policy and the built-in default |

### Database roles (ADR-0006)

| Role | LOGIN | SUPERUSER | BYPASSRLS | Owns | Used by |
|---|---|---|---|---|---|
| `POSTGRES_USER` (dev: `placeme`) | yes | yes | yes | database | provisioning/administration only |
| `placeme_owner` | no | no | no | all tables + functions in `public` | migrations (via SET ROLE) |
| `placeme_migrator` | yes | no | no | nothing | Alembic, seed — credential only in the one-shot `migrate` Compose service; member of owner `WITH INHERIT FALSE, SET TRUE` |
| `placeme_app` | yes | no | no | nothing | **FastAPI** (member of no role; NOINHERIT) |

### Tables, classification and runtime grants (ADR-0011)

| Table | Class | Key columns / constraints | RLS | `placeme_app` grants |
|---|---|---|---|---|
| `tenants` | Global tenant directory | `slug` unique, `name`, `status` | No | SELECT |
| `users` | Global identity | `email` unique, `password_hash`, `full_name`, `is_active` | ENABLE (no FORCE) — self only | SELECT, INSERT |
| `tenant_memberships` | Tenant-owned | `UNIQUE(tenant_id,user_id,role)`; role CHECK (5 roles); `status` | ENABLE + FORCE | SELECT, INSERT |
| `refresh_sessions` | User-owned session data | `token_hash` unique, `expires_at`, `revoked_at`, `active_tenant_id`, **`active_role`** (CHECK role set or NULL) | ENABLE (no FORCE) — owner only | SELECT, INSERT, UPDATE |
| `student_profiles` | Tenant-owned | `UNIQUE(tenant_id,id)`, `UNIQUE(tenant_id,user_id)`, `UNIQUE(tenant_id,roll_number)` | ENABLE + FORCE | SELECT, INSERT |
| `audit_logs` | Tenant- or user-scoped, append-only | see below | ENABLE + FORCE | **INSERT only** |
| `alembic_version` | Migration metadata | — | No | none |

No `DELETE`, `TRUNCATE`, `REFERENCES` or `TRIGGER` privilege is granted to the runtime role on any table; it has no `CREATE` on schema `public`. Tables get **no default grants** — each migration grants explicitly (enforced by `tests/test_db_roles.py::test_runtime_privilege_matrix`). Functions: since `0005` a **global** default ACL (`pg_default_acl`: `placeme_owner`, namespace 0, `{placeme_owner=X/placeme_owner}`) means new `placeme_owner` functions are executable only by their owner until a migration grants `EXECUTE` explicitly (`test_new_owner_function_is_not_executable_by_runtime_role`). Existing functions keep explicit ACLs: `auth_lookup_user_credentials` / `auth_lookup_refresh_session` → owner + `placeme_app`; `audit_logs_block_mutation` → owner only.

### RLS policies

Context values: `ctx_tenant = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid`, `ctx_user = NULLIF(current_setting('app.current_user_id', true), '')::uuid` (set per transaction with `set_config(..., true)`; every pool check-in also runs `RESET` on both settings — `core/database.py::_install_context_reset`).

**Scope of this protection.** RLS here stops unscoped queries and forgotten tenant filters in application code. It does **not** stop arbitrary SQL executed as `placeme_app` (e.g. via SQL injection or a compromised API process), because that role can call `set_config` itself (KI-24). The second independent review demonstrated the impact on a disposable DB: such SQL can insert a `refresh_sessions` row for any user and redeem it via `POST /api/v1/auth/refresh` (account takeover, including a T&P Admin), create users/student memberships/profiles in other tenants, and enumerate all user emails and password hashes (KI-28). Precondition: arbitrary SQL as `placeme_app` or a compromised API process; no SQL-injection surface was found in the inspected code. Planned hardening: KI-32. Mitigations: all SQL is parameterised; the API holds only the runtime credential (no migrator/admin credential); runtime grants are minimal; `placeme_app` can insert only student memberships.

| Table | Policy | Command | Rule |
|---|---|---|---|
| `tenant_memberships` | `tenant_memberships_select` | SELECT | `tenant_id = ctx_tenant OR user_id = ctx_user` |
| | `tenant_memberships_insert_runtime_student` *(0005)* | INSERT, role `placeme_app` | `tenant_id = ctx_tenant AND user_id = ctx_user AND role = 'student'` |
| | `tenant_memberships_insert_provisioning` *(0005)* | INSERT, role `placeme_owner` | `tenant_id = ctx_tenant` (trusted tooling: seed, future admin provisioning) |
| | `tenant_memberships_update` | UPDATE | `tenant_id = ctx_tenant` (USING + CHECK) |
| `student_profiles` | `student_profiles_tenant_isolation` | ALL | `tenant_id = ctx_tenant` |
| `users` | `users_self_select` / `_insert` / `_update` | SELECT / INSERT / UPDATE | `id = ctx_user` |
| `refresh_sessions` | `refresh_sessions_owner` | ALL | `user_id = ctx_user` |
| `audit_logs` | `audit_logs_insert` | INSERT | `(tenant_id IS NULL OR tenant_id = ctx_tenant) AND (actor_user_id IS NULL OR actor_user_id = ctx_user)` |
| | `audit_logs_owner_read` | SELECT, role `placeme_owner` | `true` |

**Pre-authentication functions** (`SECURITY DEFINER`, owner `placeme_owner`, `search_path = pg_catalog, pg_temp`, EXECUTE only for `placeme_app`):
`auth_lookup_user_credentials(p_email text) → (user_id, password_hash, is_active)` and `auth_lookup_refresh_session(p_token_hash text) → (session_id, user_id)`. `users` and `refresh_sessions` are not FORCEd so these owner-defined functions can read them. Both are exact-match lookups (no pattern matching; `test_credential_lookup_is_exact_match_only`).

**Residual risk (review T9, KI-28):** `auth_lookup_user_credentials` returns the Argon2id hash for any *known* email to the runtime role, because password verification happens in the API (Argon2id is not available inside PostgreSQL). Its access cannot be narrowed further without moving verification into the database or adding a separate credential service. ~~Consequently anyone able to run arbitrary SQL as `placeme_app` can obtain the hash of an account whose email they know (not enumerate accounts).~~ **Corrected 2026-12-06 (second independent review):** the function is not the limiting factor. Arbitrary SQL as `placeme_app` (precondition: SQL execution as the shared runtime role or a compromised API process) can forge tenant context to list `tenant_memberships`, then forge user context to `SELECT` every `users` row — **enumerating all emails and Argon2id hashes without knowing any email** (all 1,067 in the reviewer's disposable DB). The function itself remains restricted to its intended callers. This is an architectural boundary limitation, not resolved (KI-28). Hashes are never returned by the API and did not appear in logs on any tested path (`hide_parameters=True` on engines; regression `test_password_hash_never_appears_in_responses_or_logs`). PostgreSQL's own error text can still quote an offending value (e.g. a duplicate-key `DETAIL`), so `hide_parameters` is a mitigation, not a guarantee.

**Verified behaviour on the runtime connection (`placeme_app`, password login, no SET ROLE):** no context ⇒ 0 rows in every RLS table; tenant context ⇒ only that tenant's rows; inserting another tenant's row ⇒ `new row violates row-level security policy`; `SELECT/UPDATE/DELETE` on `audit_logs` and `UPDATE` on `student_profiles` ⇒ `permission denied`; context cleared after rollback/commit and on pooled-connection reuse, **including a session-level value** set with `set_config(..., false)`; a runtime insert of a `tnp_admin`/`assessor`/`recruiter`/`university_admin` membership is rejected by RLS even with a fully forged context (`42501`).

### `audit_logs` (ADR-0014)

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `tenant_id` | UUID NULL → `tenants` (RESTRICT) | NULL for user/system-level events |
| `actor_user_id` | UUID NULL → `users` (RESTRICT) | NULL for unauthenticated events |
| `event_type` | varchar(64) | CHECK `^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$` |
| `entity_type`, `entity_id` | varchar(64), UUID, NULL | affected entity |
| `request_id` | varchar(64) NULL | caller's `X-Request-ID` only if it matches `^[A-Za-z0-9._-]{1,64}$`, otherwise a server-generated UUID |
| `metadata` | JSONB NOT NULL default `{}` | CHECK object, ≤ 4096 bytes; sanitised by the writer |
| `created_at` | timestamptz default `now()` | |

Indexes: `(tenant_id, created_at)`, `(actor_user_id, created_at)`, `(event_type, created_at)`. Triggers `audit_logs_no_update_delete` (row) and `audit_logs_no_truncate` (statement) raise `audit_logs is append-only`.

**Integrity claim (corrected in the remediation):** audit records are **append-only against the normal application runtime role** — `placeme_app` has INSERT only and cannot update, delete or truncate rows. They are **not immutable**: `placeme_owner` (i.e. anyone holding the migrator credential) can disable the triggers, alter RLS or drop the table, and a PostgreSQL superuser bypasses triggers and RLS entirely. Resistance to privileged tampering requires external WORM storage or cryptographic anchoring (deferred, KI-27).

**Event catalogue (Phase 01)**

| `event_type` | tenant_id | actor | metadata |
|---|---|---|---|
| `auth.login.succeeded` | active tenant | user | `active_role`, `role_selection_required` |
| `auth.login.failed` | NULL | NULL (unknown/bad password) or user (disabled / no membership) | `reason` |
| `auth.logout` | NULL | user | — (entity = session) |
| `auth.context.switched` | target tenant | user | `from_tenant_id`, `from_role`, `to_role`, `role_selection_required` |
| `auth.registration.succeeded` | tenant | new user | — |
| `membership.created` | tenant | new user | `role`, `source`, `user_id` |
| `student_profile.created` | tenant | staff user | `student_user_id`, `actor_role` |

`auth.registration.rejected` was an audit event until the remediation; it is now an **application-log event** (structured JSON, `event` + `data: {reason, tenant_slug}`) because every rejected anonymous request created a row (300 requests → 300 rows in the review). Rows written before the change remain in `audit_logs` (append-only). Throttled logins are logged as `auth.login.rate_limited` and are not audited. 7 audit event types are current.

### Live dev data after Phase 01

Original demo data preserved (2 tenants, 6 users, 2 profiles). The seed added one multi-role account (`multirole@northbridge.demo`: `tnp_admin` + `assessor`) → 7 users, 8 memberships. Remediation (2026-12-06): migrated `0004 → 0005` in place via the `migrate` service; no rows removed; the 7 demo accounts' password hashes were reset to the local `DEMO_SEED_PASSWORD` (`seed_demo --reset-passwords`), so the formerly published demo password no longer works.

### Not implemented vs. design principles (§1)

| Principle | Actual |
|---|---|
| Tenant-owned tables carry `tenant_id` | Yes |
| Composite `(tenant_id, id)` foreign keys | Not yet needed (no child tables); `UNIQUE(tenant_id,id)` ready on `student_profiles` |
| RLS on tenant-owned tables | **Yes, runtime-enforced since Phase 01** |
| Explicit audited bypass role/function for platform ops | Only the two narrow pre-auth lookup functions |
| Immutability of audit tables | `audit_logs` append-only **against the runtime role** (grants + RLS + triggers); not immutable against `placeme_owner`/superuser (KI-27) |

---

## 1. Schema Design Principles

1. **UUID Primary Keys:** Every table uses `id UUID PRIMARY KEY DEFAULT gen_random_uuid()` (generated in PostgreSQL or via application `uuid.uuid4()`), preventing enumeration attacks and simplifying distributed/import workflows.
2. **Explicit Multi-Tenant Ownership:**
   - Every tenant-owned table includes `tenant_id UUID NOT NULL REFERENCES tenants(id)`.
   - Composite unique keys `(tenant_id, id)` allow **composite foreign keys** (`FOREIGN KEY (tenant_id, student_id) REFERENCES student_profiles(tenant_id, id)`), guaranteeing at the database level that a row in Tenant A can never reference an entity in Tenant B.
   - **Global Catalog Tables:** `tenants`, `users`, `organizations`, `skill_categories`, and canonical `skills` (`tenant_id IS NULL`) live outside single-tenant isolation; custom tenant skills set `tenant_id NOT NULL`.
3. **PostgreSQL Row-Level Security (RLS):**
   - Tenant-owned tables enable `ALTER TABLE ... ENABLE ROW LEVEL SECURITY;`.
   - Standard policies check `tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid`.
   - Platform-level operations use an explicit, audited bypass role/function rather than disabling RLS globally.
4. **Immutability & Snapshots:**
   - `eligibility_rule_versions`, `eligibility_evaluations`, `audit_logs`, and `assessment_attempts` (once submitted) are append-only for the runtime role (true immutability against privileged database users needs external WORM/anchoring — see §0) to preserve placement auditability.
5. **Standard Timestamps:** All mutable tables carry `created_at TIMESTAMPTZ NOT NULL DEFAULT now()` and `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`.

---

## 2. Entity Relationship Overview

> **PLANNED design.** Only `TENANTS`, `USERS`, `TENANT_MEMBERSHIPS`, `REFRESH_SESSIONS` and `STUDENT_PROFILES` (with fewer columns, see §0) exist.


```mermaid
erDiagram
    TENANTS ||--o{ TENANT_MEMBERSHIPS : has
    USERS ||--o{ TENANT_MEMBERSHIPS : holds
    USERS ||--o{ REFRESH_SESSIONS : owns

    TENANTS ||--o{ STUDENT_PROFILES : scopes
    USERS ||--o{ STUDENT_PROFILES : represents
    STUDENT_PROFILES ||--o{ GITHUB_CONNECTIONS : authorizes
    GITHUB_CONNECTIONS ||--o{ GITHUB_AUTHORIZED_REPOS : scopes
    GITHUB_CONNECTIONS ||--o{ INTEGRATION_SYNC_JOBS : triggers

    SKILL_CATEGORIES ||--o{ SKILLS : groups
    STUDENT_PROFILES ||--o{ EVIDENCE_ITEMS : submits
    EVIDENCE_ITEMS ||--o{ EVIDENCE_SKILL_CLAIMS : claims
    SKILLS ||--o{ EVIDENCE_SKILL_CLAIMS : referenced_by
    STUDENT_PROFILES ||--o{ STUDENT_SKILL_PROFILES : achieves
    SKILLS ||--o{ STUDENT_SKILL_PROFILES : tracks

    TENANTS ||--o{ JOB_ROLES : defines
    JOB_ROLES ||--o{ JOB_ROLE_SKILLS : requires
    SKILLS ||--o{ JOB_ROLE_SKILLS : required_in
    STUDENT_PROFILES ||--o{ SKILL_GAP_SNAPSHOTS : evaluated_for
    JOB_ROLES ||--o{ SKILL_GAP_SNAPSHOTS : targets
    STUDENT_PROFILES ||--o{ LEARNING_PATHS : follows
    LEARNING_PATHS ||--o{ LEARNING_PATH_ITEMS : contains

    ASSESSMENTS ||--o{ ASSESSMENT_QUESTIONS : contains
    ASSESSMENTS ||--o{ ASSESSMENT_ATTEMPTS : taken_in
    STUDENT_PROFILES ||--o{ ASSESSMENT_ATTEMPTS : submits

    ORGANIZATIONS ||--o{ PLACEMENT_DRIVES : sponsors
    TENANTS ||--o{ PLACEMENT_DRIVES : hosts
    PLACEMENT_DRIVES ||--o{ ELIGIBILITY_RULE_VERSIONS : versions
    PLACEMENT_DRIVES ||--o{ DRIVE_APPLICATIONS : receives
    STUDENT_PROFILES ||--o{ DRIVE_APPLICATIONS : submits
    DRIVE_APPLICATIONS ||--o{ ELIGIBILITY_EVALUATIONS : produces
    ELIGIBILITY_RULE_VERSIONS ||--o{ ELIGIBILITY_EVALUATIONS : evaluates_with

    STUDENT_PROFILES ||--o{ CONSENT_RECORDS : grants
    TENANTS ||--o{ AUDIT_LOGS : records
    TENANTS ||--o{ FAIRNESS_METRIC_SNAPSHOTS : aggregates
    TENANTS ||--o{ REPORTS : generates
```

---

## 3. Detailed Table Specifications

> **PLANNED design** unless a table is listed in §0. Column lists below for `tenants`, `users`, `tenant_memberships`, `refresh_sessions` and `student_profiles` describe the *target*, not the current tables.


### Domain A: Multi-Tenancy & Identity (`identity`)
> **Status: PARTIAL** — see §0 for actual columns. Planned roles here (`tenant_admin`, `verifier`) are not the implemented role set.


#### `tenants` (Global)
Represents an educational institution / campus workspace.
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `slug` | `VARCHAR(64)` | `NOT NULL, UNIQUE` | URL/header-safe identifier |
| `name` | `VARCHAR(200)` | `NOT NULL` | Display name |
| `status` | `VARCHAR(24)` | `NOT NULL DEFAULT 'active'` | `active`, `suspended`, `archived` |
| `settings` | `JSONB` | `NOT NULL DEFAULT '{}'` | Grading scale, blind-screening defaults |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `users` (Global)
Represents an authenticated human identity across the platform.
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `email` | `VARCHAR(320)` | `NOT NULL, UNIQUE` | Normalized lowercase |
| `password_hash` | `TEXT` | `NOT NULL` | Argon2id hash |
| `full_name` | `VARCHAR(200)` | `NOT NULL` | |
| `is_platform_admin` | `BOOLEAN` | `NOT NULL DEFAULT false` | Platform governance only |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT true` | |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `tenant_memberships` (Tenant-Scoped)
Maps users to tenants with explicit roles (enables recruiters or alumni/admins to belong to specific campuses without global leakage).
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL, FK -> tenants(id)` | |
| `user_id` | `UUID` | `NOT NULL, FK -> users(id)` | |
| `role` | `VARCHAR(32)` | `NOT NULL` | `tenant_admin`, `verifier`, `recruiter`, `student` |
| `organization_id` | `UUID` | `NULL, FK -> organizations(id)` | Required when `role = 'recruiter'` |
| `status` | `VARCHAR(24)` | `NOT NULL DEFAULT 'active'` | `active`, `invited`, `revoked` |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| **Constraints** | | `UNIQUE(tenant_id, user_id, role)` | |

#### `refresh_sessions` (Global, User-Owned)
Tracks rotating refresh tokens bound to HttpOnly cookies for instant session revocation.
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `user_id` | `UUID` | `NOT NULL, FK -> users(id)` | |
| `active_tenant_id` | `UUID` | `NULL, FK -> tenants(id)` | Last selected tenant |
| `token_hash` | `VARCHAR(128)` | `NOT NULL, UNIQUE` | SHA-256 of opaque refresh token |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | Set on logout or token reuse detection |
| `user_agent` / `ip_address` | `VARCHAR` | `NULL` | Security auditing |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |

---

### Domain B: Student Profiles & GitHub Integration (`students`, `github_integration`)
> **Status: PARTIAL** — `student_profiles` (reduced) exists; `github_connections`, `github_authorized_repos`, `integration_sync_jobs` are **NOT IMPLEMENTED** (Phase 05).


#### `student_profiles` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL, FK -> tenants(id)` | `UNIQUE(tenant_id, id)` for composite FKs |
| `user_id` | `UUID` | `NOT NULL, FK -> users(id)` | `UNIQUE(tenant_id, user_id)` |
| `roll_number` | `VARCHAR(64)` | `NOT NULL` | `UNIQUE(tenant_id, roll_number)` |
| `department` | `VARCHAR(100)` | `NOT NULL` | e.g., `CSE`, `ECE` |
| `degree_program` | `VARCHAR(100)` | `NOT NULL` | e.g., `B.Tech` |
| `graduation_year` | `INTEGER` | `NOT NULL` | Indexed for eligibility/cohorts |
| `cgpa` | `NUMERIC(4,2)` | `NOT NULL DEFAULT 0.00` | Validated `0.00 <= cgpa <= 10.00` |
| `active_backlogs` | `INTEGER` | `NOT NULL DEFAULT 0` | `>= 0` |
| `headline` | `VARCHAR(240)` | `NULL` | |
| `target_role_ids` | `JSONB` | `NOT NULL DEFAULT '[]'` | Student career preferences |
| `fairness_cohort_key` | `VARCHAR(64)` | `NULL` | Optional anonymized group tag for disparity checks |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `github_connections` (Tenant-Owned)
Stores server-side encrypted OAuth/App tokens; **never exposed in API DTOs**.
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, student_id)` |
| `student_id` | `UUID` | `NOT NULL` | `UNIQUE(tenant_id, student_id)` |
| `github_user_id` | `BIGINT` | `NOT NULL` | |
| `github_username` | `VARCHAR(100)` | `NOT NULL` | |
| `installation_id` | `BIGINT` | `NULL` | GitHub App installation ID if applicable |
| `encrypted_access_token` | `TEXT` | `NULL` | Cleared/NULLed upon revocation |
| `token_key_version` | `VARCHAR(16)` | `NOT NULL DEFAULT 'v1'` | Supports encryption key rotation |
| `scopes_granted` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | Strictly read-only scopes recorded |
| `status` | `VARCHAR(24)` | `NOT NULL DEFAULT 'active'` | `active`, `revoked`, `expired` |
| `authorized_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | |

#### `github_authorized_repos` (Tenant-Owned)
Explicit student allowlist of repositories permitted for read-only metadata sync.
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `connection_id` | `UUID` | `NOT NULL, FK -> github_connections(id)` | |
| `repo_external_id` | `BIGINT` | `NOT NULL` | GitHub repository ID |
| `full_name` | `VARCHAR(255)` | `NOT NULL` | `owner/repo` |
| `default_branch` | `VARCHAR(100)` | `NOT NULL DEFAULT 'main'` | |
| `is_private` | `BOOLEAN` | `NOT NULL DEFAULT false` | |
| `is_enabled` | `BOOLEAN` | `NOT NULL DEFAULT true` | Student can toggle off anytime |
| `last_synced_at` | `TIMESTAMPTZ` | `NULL` | |
| **Constraints** | | `UNIQUE(connection_id, repo_external_id)` | |

#### `integration_sync_jobs` (Tenant-Owned)
Tracks non-blocking repository analysis jobs.
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `connection_id` | `UUID` | `NOT NULL, FK -> github_connections(id)` | |
| `status` | `VARCHAR(24)` | `NOT NULL DEFAULT 'pending'` | `pending`, `running`, `completed`, `failed` |
| `repos_processed` | `INTEGER` | `NOT NULL DEFAULT 0` | |
| `summary_payload` | `JSONB` | `NOT NULL DEFAULT '{}'` | Extracted languages, manifests, commit stats |
| `error_message` | `TEXT` | `NULL` | Sanitized error only (no tokens) |
| `started_at` / `completed_at` / `created_at` | `TIMESTAMPTZ` | | |

---

### Domain C: Skill Taxonomy & Evidence (`taxonomy`, `evidence`)
> **Status: PLANNED — NOT IMPLEMENTED** (Phase 02). Competency-state vocabulary will follow [ADR-0007](decisions/ADR-0007-evidence-status-vs-competency-state.md), which keeps evidence review status separate from competency state.


#### `skill_categories` (Catalog — Global or Tenant)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NULL, FK -> tenants(id)` | `NULL` = canonical platform category |
| `slug` | `VARCHAR(80)` | `NOT NULL` | `UNIQUE(COALESCE(tenant_id, zero_uuid), slug)` |
| `name` | `VARCHAR(120)` | `NOT NULL` | e.g., `Backend Engineering`, `Databases` |

#### `skills` (Catalog — Global or Tenant)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NULL, FK -> tenants(id)` | `NULL` = canonical skill |
| `category_id` | `UUID` | `NOT NULL, FK -> skill_categories(id)` | |
| `slug` | `VARCHAR(100)` | `NOT NULL` | e.g., `python`, `postgresql`, `react` |
| `name` | `VARCHAR(150)` | `NOT NULL` | |
| `aliases` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | For deterministic/rule-based matching |
| `proficiency_scale_max` | `INTEGER` | `NOT NULL DEFAULT 5` | Standard 1–5 scale |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT true` | |

#### `evidence_items` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | `UNIQUE(tenant_id, id)` |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `student_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, student_id)` |
| `source_type` | `VARCHAR(32)` | `NOT NULL` | `github_repo`, `project`, `certification`, `internship`, `assessment` |
| `title` | `VARCHAR(240)` | `NOT NULL` | |
| `description` | `TEXT` | `NULL` | |
| `external_url` | `TEXT` | `NULL` | Validated `https://` URL |
| `source_metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | e.g., GitHub repo stats, commit count, manifests |
| `status` | `VARCHAR(24)` | `NOT NULL DEFAULT 'draft'` | `draft`, `submitted`, `under_review`, `verified`, `rejected`, `revoked` |
| `submitted_at` | `TIMESTAMPTZ` | `NULL` | |
| `reviewed_by` | `UUID` | `NULL, FK -> users(id)` | |
| `reviewed_at` | `TIMESTAMPTZ` | `NULL` | |
| `review_rationale` | `TEXT` | `NULL` | Mandatory on rejection/revocation |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `evidence_skill_claims` (Tenant-Owned)
Links an evidence item to claimed skills and verified proficiency levels.
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `evidence_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, evidence_id)` |
| `skill_id` | `UUID` | `NOT NULL, FK -> skills(id)` | |
| `claimed_level` | `INTEGER` | `NOT NULL` | `1..5` |
| `verified_level` | `INTEGER` | `NULL` | Populated only when `evidence.status = 'verified'` |
| `claim_origin` | `VARCHAR(24)` | `NOT NULL DEFAULT 'student'` | `student`, `github_manifest`, `ai_suggested`, `assessment` |
| **Constraints** | | `UNIQUE(evidence_id, skill_id)` | |

#### `student_skill_profiles` (Tenant-Owned, Materialized/Deterministic Rollup)
Aggregated verified competency state per student per skill. Updated deterministically whenever evidence or assessments are verified/revoked.
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `student_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, student_id)` |
| `skill_id` | `UUID` | `NOT NULL, FK -> skills(id)` | |
| `verified_level` | `INTEGER` | `NOT NULL DEFAULT 0` | `0..5` (max or weighted deterministic rollup) |
| `verification_sources_count` | `INTEGER` | `NOT NULL DEFAULT 0` | Count of verified evidence/assessment sources |
| `last_verified_at` | `TIMESTAMPTZ` | `NULL` | |
| **Constraints** | | `UNIQUE(tenant_id, student_id, skill_id)` | |

---

### Domain D: Job Roles, Skill-Gap, Assessments & Learning (`job_roles`, `skill_gap`, `assessments`)
> **Status: PLANNED — NOT IMPLEMENTED** (Phase 03; assessments Phase 06).


#### `job_roles` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | `UNIQUE(tenant_id, id)` |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `title` | `VARCHAR(160)` | `NOT NULL` | e.g., `Backend Software Engineer` |
| `level` | `VARCHAR(48)` | `NOT NULL DEFAULT 'entry'` | `intern`, `entry`, `associate` |
| `description` | `TEXT` | `NULL` | Raw JD text (optional) |
| `created_by` | `UUID` | `NOT NULL, FK -> users(id)` | |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT true` | |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `job_role_skills` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `job_role_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, job_role_id)` |
| `skill_id` | `UUID` | `NOT NULL, FK -> skills(id)` | |
| `required_level` | `INTEGER` | `NOT NULL` | `1..5` |
| `weight` | `NUMERIC(5,2)` | `NOT NULL DEFAULT 1.00` | Used in deterministic gap score |
| `is_mandatory` | `BOOLEAN` | `NOT NULL DEFAULT false` | |
| **Constraints** | | `UNIQUE(job_role_id, skill_id)` | |

#### `assessments` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | `UNIQUE(tenant_id, id)` |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `skill_id` | `UUID` | `NOT NULL, FK -> skills(id)` | Primary skill verified |
| `title` | `VARCHAR(200)` | `NOT NULL` | |
| `duration_minutes` | `INTEGER` | `NOT NULL` | |
| `pass_percentage` | `NUMERIC(5,2)` | `NOT NULL` | |
| `awarded_level` | `INTEGER` | `NOT NULL` | Skill level awarded on pass (`1..5`) |
| `is_published` | `BOOLEAN` | `NOT NULL DEFAULT false` | |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `assessment_questions` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `assessment_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, assessment_id)` |
| `prompt` | `TEXT` | `NOT NULL` | |
| `question_type` | `VARCHAR(24)` | `NOT NULL` | `single_choice`, `multi_choice` |
| `options` | `JSONB` | `NOT NULL` | Array of `{id, label}` |
| `correct_option_ids` | `JSONB` | `NOT NULL` | Never returned during active attempt |
| `points` | `INTEGER` | `NOT NULL DEFAULT 1` | |

#### `assessment_attempts` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `assessment_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, assessment_id)` |
| `student_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, student_id)` |
| `status` | `VARCHAR(24)` | `NOT NULL DEFAULT 'in_progress'` | `in_progress`, `submitted`, `expired` |
| `answers` | `JSONB` | `NOT NULL DEFAULT '{}'` | Submitted option map |
| `score_earned` | `NUMERIC(6,2)` | `NULL` | Deterministic score |
| `score_total` | `NUMERIC(6,2)` | `NULL` | |
| `passed` | `BOOLEAN` | `NULL` | |
| `started_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `submitted_at` | `TIMESTAMPTZ` | `NULL` | |

#### `skill_gap_snapshots` (Tenant-Owned)
Persisted deterministic gap analysis results for explainability and tracking progress over time.
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `student_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, student_id)` |
| `job_role_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, job_role_id)` |
| `readiness_score` | `NUMERIC(5,2)` | `NOT NULL` | `0.00..100.00` deterministic weighted score |
| `gap_breakdown` | `JSONB` | `NOT NULL` | Per-skill `{skill_id, required, verified, gap, weight, mandatory_met}` |
| `computed_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `learning_paths` & `learning_path_items` (Tenant-Owned)
- `learning_paths`: `(id, tenant_id, student_id, job_role_id, gap_snapshot_id, title, generation_mode ['deterministic'|'ai_assisted'], status, created_at, updated_at)`
- `learning_path_items`: `(id, tenant_id, learning_path_id, skill_id, title, resource_url, resource_type, priority_order, status ['pending'|'in_progress'|'completed'], completed_at)`

---

### Domain E: Placement Drives, Eligibility & Recruiter Search (`drives`, `recruiter`)
> **Status: PLANNED — NOT IMPLEMENTED** (Phases 06–07).


#### `organizations` (Global Partner Directory)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `name` | `VARCHAR(200)` | `NOT NULL` | Company name |
| `domain` | `VARCHAR(160)` | `NULL, UNIQUE` | Verified corporate domain |
| `industry` | `VARCHAR(120)` | `NULL` | |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `placement_drives` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | `UNIQUE(tenant_id, id)` |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `organization_id` | `UUID` | `NOT NULL, FK -> organizations(id)` | |
| `job_role_id` | `UUID` | `NULL` | Composite FK `(tenant_id, job_role_id)` |
| `title` | `VARCHAR(200)` | `NOT NULL` | |
| `description` | `TEXT` | `NULL` | |
| `status` | `VARCHAR(24)` | `NOT NULL DEFAULT 'draft'` | `draft`, `open`, `closed`, `completed`, `cancelled` |
| `application_deadline` | `TIMESTAMPTZ` | `NULL` | |
| `blind_screening_enabled` | `BOOLEAN` | `NOT NULL DEFAULT false` | Hides PII during initial recruiter review |
| `active_rule_version_id` | `UUID` | `NULL` | Published eligibility rule version |
| `created_by` | `UUID` | `NOT NULL, FK -> users(id)` | |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `eligibility_rule_versions` (Tenant-Owned, Immutable Once Published)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | `UNIQUE(tenant_id, id)` |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `drive_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, drive_id)` |
| `version` | `INTEGER` | `NOT NULL` | Monotonic per drive (`UNIQUE(drive_id, version)`) |
| `rules_spec` | `JSONB` | `NOT NULL` | Typed schema: `min_cgpa`, `max_backlogs`, `allowed_departments`, `graduation_years`, `required_skills` |
| `is_published` | `BOOLEAN` | `NOT NULL DEFAULT false` | Immutable once `true` |
| `published_by` | `UUID` | `NULL, FK -> users(id)` | |
| `published_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `drive_applications` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | `UNIQUE(tenant_id, id)` |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `drive_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, drive_id)` |
| `student_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, student_id)` |
| `consent_record_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, consent_record_id)` |
| `status` | `VARCHAR(24)` | `NOT NULL DEFAULT 'applied'` | `applied`, `eligible`, `ineligible`, `shortlisted`, `offered`, `withdrawn` |
| `applied_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| **Constraints** | | `UNIQUE(drive_id, student_id)` | |

#### `eligibility_evaluations` (Tenant-Owned, Immutable)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `drive_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, drive_id)` |
| `student_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, student_id)` |
| `rule_version_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, rule_version_id)` |
| `is_eligible` | `BOOLEAN` | `NOT NULL` | Deterministic boolean result |
| `input_snapshot` | `JSONB` | `NOT NULL` | CGPA, backlogs, verified skills at eval time |
| `clause_results` | `JSONB` | `NOT NULL` | Array of `{clause, expected, actual, passed, reason}` |
| `evaluated_at` | `TIMESTAMPTZ` | `NOT NULL` | |

#### `recruiter_shortlists` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `drive_id` | `UUID` | `NULL` | Optional drive association |
| `recruiter_user_id` | `UUID` | `NOT NULL, FK -> users(id)` | |
| `student_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, student_id)` |
| `notes` | `TEXT` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| **Constraints** | | `UNIQUE(tenant_id, drive_id, recruiter_user_id, student_id)` | |

---

### Domain F: Governance, Consent, Fairness & Reporting (`governance`, `analytics`)
> **Status: PLANNED — NOT IMPLEMENTED.** `audit_logs` foundation proposed for Phase 01; consent/fairness/reports later.


#### `consent_records` (Tenant-Owned)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | `UNIQUE(tenant_id, id)` |
| `tenant_id` | `UUID` | `NOT NULL` | |
| `student_id` | `UUID` | `NOT NULL` | Composite FK `(tenant_id, student_id)` |
| `purpose` | `VARCHAR(48)` | `NOT NULL` | `recruiter_discovery`, `drive_application`, `fairness_analytics` |
| `scope_target_id` | `UUID` | `NULL` | e.g., `drive_id` or `organization_id`; `NULL` = general campus discovery |
| `granted_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | Active iff `revoked_at IS NULL` |

#### `audit_logs` (Tenant-Scoped, Append-Only)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `tenant_id` | `UUID` | `NULL, FK -> tenants(id)` | `NULL` only for platform-level auth events |
| `actor_user_id` | `UUID` | `NULL, FK -> users(id)` | |
| `action` | `VARCHAR(100)` | `NOT NULL` | e.g., `evidence.verified`, `github.revoked`, `eligibility.evaluated` |
| `resource_type` | `VARCHAR(64)` | `NOT NULL` | |
| `resource_id` | `UUID` | `NULL` | |
| `request_id` | `VARCHAR(64)` | `NULL` | HTTP request correlation ID |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'` | Non-sensitive context diff/reason |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | Indexed `(tenant_id, created_at DESC)` |

#### `fairness_metric_snapshots` (Tenant-Owned)
- `(id, tenant_id, drive_id, cohort_dimension, group_label, sample_size, eligible_count, shortlisted_count, selection_rate, disparity_ratio, suppressed_below_k, computed_at)`
- Rows with `sample_size < 5` set `suppressed_below_k = true` and mask sensitive rate fields.

#### `reports` (Tenant-Owned)
- `(id, tenant_id, report_type, requested_by, parameters, status ['pending'|'ready'|'failed'], artifact_path, created_at, completed_at)`

---

## 4. Deterministic State Machines

> **PLANNED design.** The evidence lifecycle below is the teammate's proposal; competency states and transitions are to be defined by ADR before Phase 02 ([ADR-0007](decisions/ADR-0007-evidence-status-vs-competency-state.md)).


### Evidence Item Lifecycle
```text
draft ──(student submit)──▶ submitted ──(verifier claim)──▶ under_review
  ▲                             │                               │
  └──(student revise)─────── rejected ◀──(verifier reject)──────┤
                                                                ▼
                                                            verified ──(admin/verifier revoke)──▶ revoked
```
*Only `verified` evidence contributes to `student_skill_profiles`. Transitioning to `rejected` or `revoked` triggers deterministic recalculation of `student_skill_profiles`.*

### Placement Drive Lifecycle
`draft` → `open` (requires at least one published `eligibility_rule_version`) → `closed` → `completed` (or `cancelled` from `draft`/`open`).

---

## 5. Indexing & Migration Strategy

> **Status: guidance.** The migration rules are now binding via [ENGINEERING_CONTRACTS.md §8](ENGINEERING_CONTRACTS.md).
> *Phase 00 note:* the migration filename planned below (`0001_initial_identity_rls.py`) was **not used**; the actual migrations are `0001_initial_baseline`, `0002_identity_and_tenant_rls`, `0003_rls_app_role` (§0). Migrations run in CI, but **not** automatically on container start-up — locally they are a manual step.


- **Tenant Prefix Indexes:** All tenant-owned tables place `tenant_id` as the leading column of composite indexes (e.g., `ix_evidence_tenant_student (tenant_id, student_id, status)`, `ix_audit_tenant_created (tenant_id, created_at DESC)`).
- **JSONB Indexes:** GIN indexes only on queried fields (`eligibility_evaluations.clause_results` if needed later; avoid speculative GIN indexes on every JSONB column).
- **Alembic Workflow:** Migrations live in `backend/alembic/versions/` with descriptive names (`0001_initial_identity_rls.py`), executed explicitly in CI and container startup/release steps (`uv run alembic upgrade head`).
