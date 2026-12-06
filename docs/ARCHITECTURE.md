# PlaceME — System Architecture

> ## ⚠ STATUS (reconciled in Phase 00, 2026-12-05)
> This file is the teammate's **pre-implementation blueprint** (kept intact for design intent) with a new **§0 "Actual architecture"** that describes what the code really is. **Treat §1–§10 as PLANNED design** unless §0 or a section note says it is implemented. The original header below ("Architecture Blueprint (Pre-Implementation Review)") is preserved and remains accurate.
> Binding rules live in [ENGINEERING_CONTRACTS.md](ENGINEERING_CONTRACTS.md); decisions in [DECISIONS.md](DECISIONS.md).

> **Status:** Architecture Blueprint (Pre-Implementation Review)  
> **Architecture Style:** Multi-Tenant Modular Monolith  
> **Team Size:** 3 Engineers  
> **Fixed Stack:** React + TypeScript + Vite + Tailwind CSS + shadcn/ui + React Router | Python 3.12 + FastAPI + Pydantic + SQLAlchemy 2.x + Alembic | PostgreSQL 16 | Docker Compose | `uv` + `npm`

---

## 0. Actual architecture (verified 2026-12-06, Phase 01 remediation)

```mermaid
flowchart LR
    Browser["React SPA (Vite dev 127.0.0.1:5173)"] -->|"/api, /health proxy"| API["FastAPI 127.0.0.1:8000"]
    API -->|"asyncpg as placeme_app (no superuser, no BYPASSRLS)"| DB[("PostgreSQL 16 127.0.0.1:5432")]
    Tools["one-shot migrate service: Alembic / seed"] -->|"placeme_migrator → SET ROLE placeme_owner"| DB
```

| Aspect | Actual |
|---|---|
| Style | Modular monolith, one FastAPI process (`backend/app/main.py:create_app`) |
| Modules implemented | `identity` (auth, sessions, tenants, memberships, active-role resolution), `students` (minimal profile API), `audit` (append-only event writer). Layering: `router → service → repository → models` + `schemas`, `dependencies` |
| Cross-cutting | `core/config.py` (API-only requirements checked by `validate_for_api`; published placeholders refused), `core/database.py` (runtime engine, owner engine for tooling, **privileged-role connection guard**, **pool check-in reset of RLS context**, owner `SET ROLE` committed so it survives rollbacks, `hide_parameters=True`), `core/rate_limit.py` (in-process login limiter), `core/security.py`, `core/exceptions.py` (RFC 7807 + extension members + headers), `core/logging.py` (JSON logs, structured security events, validated request IDs), `shared/base_model.py` |
| Database roles | owner / migrator / runtime separation ([ADR-0006](decisions/ADR-0006-separate-runtime-and-migration-db-roles.md)); provisioning via `scripts/db/provision_roles.sh`. **Credential placement:** API container = runtime `DATABASE_URL` only; `migrate` tools service = `MIGRATION_DATABASE_URL` only; `postgres` = `POSTGRES_DB/USER/PASSWORD` only; no container uses `env_file` |
| Tenant isolation | Application-level `WHERE tenant_id` **plus runtime-enforced RLS**; every table classified ([ADR-0011](decisions/ADR-0011-table-classification-and-preauth-lookups.md)); membership verified under user context before tenant context is bound. RLS is a safeguard against unscoped queries, **not** against arbitrary SQL run as `placeme_app` (KI-24) |
| Roles | Multiple roles per user per college; explicit, DB-verified active role ([ADR-0012](decisions/ADR-0012-multi-role-active-role.md)) |
| Auditability | `audit_logs` foundation ([ADR-0014](decisions/ADR-0014-audit-log-foundation.md)), append-only against the runtime role (not immutable against owner/superuser); rejected anonymous registrations and throttled logins go to the application log instead; no query API yet |
| Not implemented | `github_integration`, `taxonomy`, `evidence`, `job_roles`, `skill_gap`, `assessments`, `drives`, `recruiter`, `governance` (consent), `analytics`; adapters/protocols (`ai_protocols`, `JDParserAdapter`, `GitHubProvider`, `TenantScopedRepository`); background tasks; queue; cache |
| Frontend | React 18 SPA, React Router 7, auth context + `ProtectedRoute`, `apiRequest` (cookies, CSRF header, one refresh-and-retry on 401). Routes: `/`, `/login`, `/register` (disabled notice by default), `/unauthorized`, `/select-role`, `/status`, `/student`, `/tnp`, `/recruiter`, `/assessor`, `/university-admin` (workspaces are **placeholders**) |
| Intelligence | None. No AI/ML/agent code |
| Infrastructure | Docker Compose (postgres, backend, frontend + `migrate` under the `tools` profile); every service receives only explicit env vars; host ports bound to `127.0.0.1` in dev; prod override keeps the separation (untested end to end); 2 CI workflows |

Details: [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md), [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md), [API_CONTRACT.md §0](API_CONTRACT.md), [DATABASE_SCHEMA.md §0](DATABASE_SCHEMA.md).

---

## 1. Executive Summary & Core Pillars

PlaceME is an **Agentic Placement Intelligence Platform** designed to transform raw student work (repositories, projects, certifications, assessments) into verified competency profiles, compute deterministic skill-gap analyses against target industry roles, guide personalized learning paths, and power transparent, auditable campus placement drives.

The system is anchored on four core pillars:

1. **Evidence-Based Competency Profiling:** Every claimed skill traces back to verifiable artifacts (GitHub metadata/static analysis, submitted projects, verified credentials, or proctored/scored assessments) with explicit verification status transitions.
2. **Skill-Gap Analysis & Personalised Learning:** Deterministic gap scoring between a student's verified skill profile and target job role requirements, augmented by pluggable AI/ML adapters for semantic matching and learning path recommendations.
3. **Automated Campus Hiring:** Campus placement drives driven by immutable, versioned eligibility rules, deterministic evaluation snapshots, and consent-gated recruiter search and shortlisting.
4. **Trust, Privacy, Explainability & Multi-Tenant Governance:** Strict institutional tenant isolation (application layer + PostgreSQL Row-Level Security), server-side encrypted OAuth credentials, explicit student consent records, immutable audit logs, and aggregated fairness monitoring.

---

## 2. Architectural Principles & Modular Monolith Design

> **Status: PARTIAL.** Layering, UUID PKs, Alembic-only schema creation and explicit tenant context are followed. Service-interface-only cross-module access is **not enforced by tooling**. `app.current_tenant_id` is bound per transaction and, since Phase 01, enforced by PostgreSQL for the non-superuser runtime role. "Frontend handles presentation only" holds today because no business logic exists.


PlaceME uses a **strictly bounded modular monolith** on the backend and a **feature-sliced SPA** on the frontend:

- **No Premature Microservices:** All domain modules run inside a single FastAPI process, sharing one PostgreSQL 16 database with strict module boundaries. Communication between modules happens through explicit **Python service interfaces** (never cross-module ORM table joins or direct repository imports).
- **Layered Module Internal Structure:** Every backend domain module follows a consistent internal boundary:
  - `router.py` — HTTP transport, request validation, response serialization, dependency wiring (no business logic).
  - `schemas.py` — Pydantic v2 DTOs for API input/output.
  - `service.py` — Pure business logic, deterministic state transitions, authorization checks, audit event emission.
  - `repository.py` — Tenant-scoped SQLAlchemy 2.x data access.
  - `models.py` — SQLAlchemy ORM definitions (tenant-owned tables inherit `TenantOwnedMixin`).
- **Explicit Tenant Context:** Every tenant-scoped request resolves a verified `(user_id, tenant_id, role)` context via FastAPI dependencies and binds `app.current_tenant_id` on the PostgreSQL transaction.
- **UUID Primary Keys & Explicit Migrations:** All tables use UUID primary keys (`uuid.uuid4` / PostgreSQL `gen_random_uuid()`). Schema creation happens exclusively through Alembic migrations (`alembic upgrade head`), never `Base.metadata.create_all()` at startup.
- **Frontend Separation:** React components handle presentation and UI state only; all eligibility, scoring, permission, and workflow state transitions reside in the backend.

---

## 3. Identified Architectural Conflicts & Resolutions

> **Status: design rationale — resolutions are PLANNED unless noted.** Conflict 2 (cookie tokens) is **implemented**. Conflicts 1, 3, 4, 6, 7 concern unimplemented features. Conflict 5 (deterministic vs AI) is proposed in [ADR-0008](decisions/ADR-0008-deterministic-first-intelligence.md). The role names used here (`platform_admin`, `tenant_admin`, `verifier`, `auditor`) are not in code.


Before writing implementation code, the following architectural tensions were identified and resolved:

### Conflict 1: Multi-Tenant Isolation vs. Cross-Tenant Recruiters & Global Skill Taxonomy
- **Conflict:** Tenant-owned data requires strict `tenant_id` isolation (e.g., Campus A must never see Campus B's students or drives). However, **Recruiters** recruit across multiple campuses, and the **Skill Taxonomy** must stay comparable across institutions.
- **Resolution:** Classify data into three explicit ownership tiers:
  1. **Platform Catalog (`tenant_id IS NULL` for canonical records):** Canonical `skills`, `skill_categories`, and base `organizations` (companies). Managed by `platform_admin` (with optional tenant-custom skills where `tenant_id IS NOT NULL`).
  2. **Tenant-Owned (`tenant_id NOT NULL` + RLS):** `student_profiles`, `evidence_items`, `placement_drives`, `eligibility_rule_versions`, `drive_applications`, `consent_records`, `audit_logs`, etc.
  3. **Scoped Cross-Tenant Access:** A recruiter user belongs to a company (`organizations`), and accesses a specific campus exclusively via an explicit `tenant_memberships` record (`role = recruiter`) for that campus `tenant_id`. Every API request operates under a single active `tenant_id` context.

### Conflict 2: "Never Store Access Tokens in Frontend Local Storage" vs. Typical SPA JWT Flows
- **Conflict:** Standard React SPAs frequently store JWT access/refresh tokens in `localStorage` or `sessionStorage`, which exposes tokens to XSS and conflicts with the strict prohibition on storing access tokens in browser local storage.
- **Resolution:**
  - **PlaceME Session Tokens:** Issue short-lived access JWTs and rotating refresh tokens inside **`HttpOnly; Secure; SameSite=Lax` cookies** (plus a CSRF double-submit header for mutating requests in production). No token is ever written to `localStorage` or `sessionStorage`.
  - **GitHub OAuth Tokens:** Managed entirely server-side (`github_connections` table). Tokens are encrypted at rest using symmetric authenticated encryption (`Fernet` / AES-GCM with a dedicated `TOKEN_ENCRYPTION_KEY`, separate from `JWT_SECRET`) and are **never** serialized in any API response.

### Conflict 3: GitHub "Selected Repositories" Read-Only Access vs. Standard OAuth App Scopes
- **Conflict:** Traditional GitHub OAuth Apps only expose coarse scopes (`public_repo` or `repo`), where `repo` grants **read/write** access to *all* private repositories — violating both "read-only" and "selected repositories" principles.
- **Resolution:**
  - Design the `GitHubProvider` abstraction around a **GitHub App (User-to-Server + Installation)** model where the student explicitly selects individual repositories and grants `Contents: Read-only` and `Metadata: Read-only` permissions.
  - Enforce a server-side `github_authorized_repos` allowlist table so even if a broader token exists in local dev/testing (e.g., a fallback public-only OAuth mode during hackathon setup), PlaceME refuses to fetch or index any repository not explicitly authorized by the student.
  - Revocation deletes/nullifies the encrypted token, revokes the GitHub installation/grant via API where supported, and marks the connection `revoked_at`.

### Conflict 4: Static Code Inspection vs. "Never Execute Imported Repository Code" & Request Timeouts
- **Conflict:** Deep repository analysis (walking file trees, inspecting dependency manifests, parsing ASTs) can exceed HTTP request timeouts and poses security risks if untrusted repository contents or git hooks are ever executed.
- **Resolution:**
  - **Zero Execution Guarantee:** Analysis operates strictly via GitHub REST/GraphQL API reads (tree listing, language bytes, commit metadata, bounded file reads of `README.md`, `pyproject.toml`, `package.json`, etc.) or in-memory AST/regex parsing of plain text files. Never invoke `git clone` with hooks, `subprocess`, `eval`, or package managers on student code.
  - **Async Job Pattern:** Sync requests create an `integration_sync_jobs` row (`pending` -> `running` -> `completed`/`failed`) executed via FastAPI `BackgroundTasks` in the modular monolith, with an interface structured so a dedicated worker queue (e.g., ARQ/Celery + Redis) can be swapped in later without changing API contracts.

### Conflict 5: Deterministic Evaluation vs. AI/ML Capabilities & Explainability
- **Conflict:** Eligibility, evidence verification, assessment scoring, and skill-gap calculations must be **100% deterministic and auditable**, whereas JD parsing, semantic matching, and learning recommendations leverage AI/ML adapters.
- **Resolution:**
  - **Strict Provenance Tagging:** AI adapters can only produce *unverified suggestions* (e.g., `proposed_skills`, `recommended_resources`) tagged with `source="ai_adapter"` and `confidence`. They **never** directly mutate `student_skill_profiles` verification levels or drive eligibility outcomes.
  - **Honest Capability Degradation:** All AI adapters implement typed Python `Protocol` interfaces with deterministic/rule-based fallbacks or explicit `capability_status = "unavailable"` responses when no external provider key is configured—never fabricating AI results.

### Conflict 6: Mutable Student Profiles vs. Immutable Placement Drive Eligibility Audits
- **Conflict:** If a student updates their CGPA or gains a new skill *after* applying to a placement drive, or if a placement officer modifies drive criteria mid-drive, past shortlisting outcomes become irreproducible.
- **Resolution:**
  - `eligibility_rule_versions` are append-only/immutable once published (`version` integer).
  - `eligibility_evaluations` persist an immutable JSONB snapshot of the input metrics, evaluated rule version ID, per-clause pass/fail breakdown, and final deterministic decision at evaluation time.

### Conflict 7: Fairness Monitoring vs. Student Privacy & Blind Screening
- **Conflict:** Fairness monitoring needs aggregate distribution checks across cohorts/departments/optional attributes to detect bias, while privacy and consent rules restrict what recruiters see.
- **Resolution:** Separate recruiter candidate views (gated by explicit `consent_records` and supporting anonymized/blind mode) from `fairness_metric_snapshots`, which store only k-anonymized / aggregated cohort statistics accessible solely to `tenant_admin` and `auditor` roles.

---

## 4. Proposed System Architecture

> **PLANNED design.** Only Identity/Auth, a minimal Student module and the PostgreSQL connection in this diagram exist (see §0). No adapters exist.


```mermaid
flowchart TD
    Browser["React + TypeScript SPA (Vite + Tailwind + shadcn/ui)"]
    Nginx["Reverse Proxy / Vite Dev Server"]
    API["FastAPI Modular Monolith (Python 3.12)"]

    subgraph Modules["Backend Domain Modules"]
        Auth["Identity, Auth & Tenant RBAC"]
        Profile["Student Profiles & Consent"]
        GitHubMod["GitHub Integration Service"]
        Evidence["Evidence & Verification Engine"]
        Taxonomy["Skill Taxonomy & Competency"]
        Matching["Job Roles, Gap Engine & Learning"]
        Assess["Assessment Engine"]
        Hiring["Placement Drives & Eligibility"]
        Gov["Audit Logs, Analytics, Fairness & Reports"]
    end

    subgraph Adapters["External & Intelligence Adapters (Behind Protocols)"]
        GHAdapter["GitHub API Adapter (Read-Only)"]
        AIAdapter["AI/ML Adapter (JD Parse / Recommend)"]
        Storage["Artifact / Report Storage Adapter"]
    end

    DB[("PostgreSQL 16 (Shared Schema + RLS)")]

    Browser -->|"HTTPS + HttpOnly Cookies"| Nginx
    Nginx -->|"/api/v1/*"| API
    API --> Modules
    GitHubMod --> GHAdapter
    Matching --> AIAdapter
    Gov --> Storage
    Modules -->|"SQLAlchemy 2.x + Tenant Context"| DB
```

---

## 5. Proposed Repository & Folder Structure

> **PLANNED structure.** The real structure is in [PROJECT_CONTEXT.md §6](PROJECT_CONTEXT.md). Differences include: no `tests/unit` / `tests/integration` split, no `ci-docker.yml`, no `shared/ai_protocols.py`, and most module folders do not exist.


The repository keeps frontend and backend cleanly separated at the top level, with shared infrastructure and documentation:

```text
PlaceMe/
├── .github/
│   ├── workflows/
│   │   ├── ci-backend.yml          # Ruff, mypy/typecheck, pytest with PostgreSQL 16 service
│   │   ├── ci-frontend.yml         # ESLint, typecheck (tsc -b), Vitest, Vite production build
│   │   └── ci-docker.yml           # Compose build & migration smoke check
│   └── PULL_REQUEST_TEMPLATE.md
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DATABASE_SCHEMA.md
│   ├── API_CONTRACT.md
│   └── DEVELOPMENT_GUIDE.md
├── backend/
│   ├── pyproject.toml              # uv project config, dependencies, ruff/pytest config
│   ├── uv.lock                     # Locked Python dependencies
│   ├── alembic.ini
│   ├── Dockerfile
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/               # Versioned DB migrations (no auto-create tables)
│   ├── app/
│   │   ├── main.py                 # FastAPI app factory, lifespan, middleware, router registration
│   │   ├── core/
│   │   │   ├── config.py           # Pydantic Settings (env validation)
│   │   │   ├── database.py         # Async SQLAlchemy engine, session factory, RLS tenant setter
│   │   │   ├── security.py         # Password hashing (Argon2/bcrypt), JWT, Fernet token encryption
│   │   │   ├── exceptions.py       # Domain exceptions + RFC 7807 error handlers
│   │   │   ├── logging.py          # Structured JSON logging + request_id correlation
│   │   │   └── dependencies.py     # Current user, tenant context, RBAC permission guards
│   │   ├── shared/
│   │   │   ├── base_model.py       # UUIDMixin, TimestampMixin, TenantOwnedMixin
│   │   │   ├── base_repository.py  # Generic tenant-scoped async CRUD helper
│   │   │   ├── pagination.py       # Cursor/offset pagination schemas
│   │   │   └── ai_protocols.py     # Protocol interfaces for future AI/ML adapters
│   │   └── modules/
│   │       ├── identity/           # Users, auth sessions, tenants, memberships, RBAC
│   │       ├── students/           # Student academic profiles & cohort attributes
│   │       ├── github_integration/ # OAuth/App connection, encrypted tokens, repo allowlist, sync jobs
│   │       ├── taxonomy/           # Canonical skill categories, skills, proficiency scales
│   │       ├── evidence/           # Evidence items, deterministic verification state machine
│   │       ├── job_roles/          # Job roles, required skill matrices, JD parser adapter hook
│   │       ├── skill_gap/          # Deterministic gap calculator & learning path engine
│   │       ├── assessments/        # Assessments, question bank, deterministic scoring
│   │       ├── drives/             # Organizations, placement drives, versioned eligibility rules, applications
│   │       ├── recruiter/          # Consent-gated candidate search & shortlists
│   │       ├── governance/         # Consent records, audit log access (append-only; external anchoring planned)
│   │       └── analytics/          # Admin dashboards, fairness metrics, report generation
│   └── tests/
│       ├── conftest.py             # Ephemeral Postgres fixtures, tenant/user factories, AsyncClient
│       ├── unit/                   # Pure deterministic engine tests (eligibility, gap, scoring)
│       └── integration/            # API + PostgreSQL RLS + migration tests per module
├── frontend/
│   ├── package.json                # npm manifest
│   ├── package-lock.json           # Locked Node dependencies
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── components.json             # shadcn/ui configuration
│   ├── Dockerfile
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx                 # Router provider & global providers (Query, Toast, Auth)
│       ├── lib/
│       │   ├── api-client.ts       # Fetch wrapper (credentials: include, CSRF, RFC 7807 error parsing)
│       │   └── utils.ts            # Tailwind cn() helper
│       ├── types/                  # Shared API response/request TypeScript interfaces
│       ├── components/
│       │   ├── ui/                 # shadcn/ui primitives
│       │   └── layout/             # AppShell, RoleSidebar, TenantSwitcher, ProtectedRoute
│       └── features/
│           ├── auth/               # Login, tenant selection, session context
│           ├── student/            # Profile, GitHub connect, evidence, skill gaps, assessments, learning, drives, consents
│           ├── verifier/           # Faculty/verifier evidence review queue
│           ├── recruiter/          # Candidate discovery, shortlists, drive applicant review
│           └── admin/              # Placement drives, eligibility rule builder, analytics, fairness, audit logs
├── docker-compose.yml              # postgres, backend, frontend services
├── .env.example                    # Template environment variables (zero real secrets)
└── README.md                       # Team quickstart & verification commands
```

---

## 6. Backend Module Responsibilities

> **Status: 2 of 12 modules exist** — `identity` (PARTIAL: no tenant CRUD, no `platform_admin`) and `students` (PARTIAL). Modules 3–12 are **NOT IMPLEMENTED**.


All 18 required modules are mapped onto cohesive domain modules without creating artificial microservice boundaries:

| # | Domain Module | Planned Capabilities Covered | Core Responsibilities |
|---|---|---|---|
| 1 | `identity` | Authentication & RBAC, Multi-tenancy | User registration/login, Argon2 password verification, HttpOnly cookie JWT + rotating refresh sessions, tenant CRUD, tenant membership & role resolution (`platform_admin`, `tenant_admin`, `verifier`, `recruiter`, `student`). |
| 2 | `students` | Student profiles | Academic profile (roll number, branch/department, graduation year, CGPA, backlog count, career preferences), profile completeness, tenant-scoped student directory. |
| 3 | `github_integration` | GitHub integration | Behind `GitHubProvider` protocol: read-only authorization flow, server-side encrypted token storage, explicit repository allowlist (`github_authorized_repos`), revocation, and non-executing static metadata/manifest extraction via `integration_sync_jobs`. |
| 4 | `taxonomy` | Skill taxonomy & verification | Canonical skill catalog, categories, aliases, and aggregated `student_skill_profiles` computed deterministically from verified evidence & assessments. |
| 5 | `evidence` | Evidence management | Project/certificate/GitHub/internship evidence submission, deterministic state machine (`draft` -> `submitted` -> `under_review` -> `verified` / `rejected` / `revoked`), verifier review queue, provenance links. |
| 6 | `job_roles` | Job roles & skill requirements | Role definitions, weighted skill requirement matrices (`required_level`, `weight`, `is_mandatory`), and optional `JDParserAdapter` protocol for extracting suggested skill requirements (human-confirmed before saving). |
| 7 | `skill_gap` | Skill-gap analysis, Personal learning paths | Deterministic gap computation (`gap = max(0, target_level - verified_level)` weighted by role priority) and structured learning paths with milestone tracking; optional `LearningRecommenderAdapter` for curated suggestions. |
| 8 | `assessments` | Assessment engine | Role/skill assessments, structured question bank (MCQ/rubric/structured), timed attempts, 100% deterministic auto-scoring, and verified skill level updates upon passing thresholds. |
| 9 | `drives` | Placement drives, Versioned eligibility rules | Company (`organizations`) association, drive lifecycle (`draft` -> `open` -> `closed` -> `completed`), immutable versioned eligibility rule sets (CGPA, backlogs, branches, mandatory verified skills), deterministic evaluation engine with stored pass/fail clause breakdown, student applications. |
| 10 | `recruiter` | Recruiter search | Consent-gated search across eligible/consented students within the active campus tenant, skill/evidence filtering, explainable match breakdown, shortlist management. |
| 11 | `governance` | Consent management, Audit logging | Granular student consent records (`purpose`, `scope`, `granted_at`, `revoked_at`), append-only audit log writer for all security, verification, eligibility, and data-access events. |
| 12 | `analytics` | Admin analytics, Fairness monitoring, Reporting | Placement readiness & drive funnel metrics, k-anonymized cohort fairness disparity checks (deterministic statistical parity / selection-rate ratios), CSV/JSON exportable reports. |

### Cross-Module Dependency Rules
- `identity` and `governance` (audit logging) sit at the foundation and may be imported by all domain services.
- `github_integration` emits normalized repository artifact payloads to `evidence` via an internal service contract; `students` never imports GitHub API clients directly.
- `drives` queries `students` and `taxonomy` read-interfaces to run deterministic eligibility checks and records outcomes locally in `eligibility_evaluations`.
- `recruiter` never reads `student_profiles` directly without first checking `governance` consent gates.

---

## 7. Frontend Route & Page Plan

> **Status: PLANNED, mostly NOT IMPLEMENTED.** Implemented routes are listed in §0 (e.g. `/student`, not `/student/dashboard`). `/select-tenant`, `/student/*` sub-pages, `/verifier/*`, `/admin/*` do not exist; tenant switching is a dropdown in `AppShell`.


The React SPA uses React Router with layout shells enforcing role-based navigation and clear separation between UI presentation and backend business rules.

### Public & Auth Routes
| Route | Page | Purpose |
|---|---|---|
| `/login` | Sign In | Email/password sign-in, redirects to active tenant dashboard. |
| `/select-tenant` | Tenant Switcher | Displayed when a user holds memberships in multiple institutions. |
| `/unauthorized` | Access Denied | Clear explanation when role or tenant permissions reject a route. |

### Student Portal (`/student/*`, Role: `student`)
| Route | Page | Purpose |
|---|---|---|
| `/student/dashboard` | Competency Overview | Verified skill summary, readiness score, active drive deadlines, pending learning milestones. |
| `/student/profile` | Academic Profile | Edit academic details (department, graduation year, CGPA summary) and career targets. |
| `/student/integrations/github` | GitHub Access | Authorize read-only repo access, select/deselect specific repos, trigger sync, inspect sync status, revoke access. |
| `/student/evidence` | Evidence Portfolio | Submit projects/certifications/GitHub repos, track verification status (`draft`, `submitted`, `verified`, `rejected`). |
| `/student/skill-gaps` | Skill-Gap Explorer | Select target job role, view deterministic gap breakdown (verified vs. required level) and explainable weights. |
| `/student/learning-paths` | Learning Paths | Follow personalized gap-closing modules and mark milestones complete. |
| `/student/assessments` | Assessments | Browse available skill assessments, take timed assessments, review deterministic scorecards. |
| `/student/drives` | Placement Drives | View open drives, inspect transparent per-clause eligibility result, grant consent and apply. |
| `/student/privacy` | Consent & Data Log | Manage active recruiter/analytics consents, revoke access, inspect personal access audit trail. |

### Verifier / Faculty Portal (`/verifier/*`, Role: `verifier` or `tenant_admin`)
| Route | Page | Purpose |
|---|---|---|
| `/verifier/queue` | Verification Queue | Review submitted student evidence items, inspect repository metadata/artifacts, approve or reject with structured rationale. |

### Recruiter Portal (`/recruiter/*`, Role: `recruiter`)
| Route | Page | Purpose |
|---|---|---|
| `/recruiter/drives` | Assigned Drives | View campus drives assigned to the recruiter's organization and applicant eligibility statuses. |
| `/recruiter/candidates` | Candidate Search | Search consented candidates by verified skills, proficiency, and drive eligibility (with explainability cards). |
| `/recruiter/shortlists` | Shortlists | Organize shortlisted candidates and export consented candidate packets. |

### Placement Admin Portal (`/admin/*`, Role: `tenant_admin` / `platform_admin`)
| Route | Page | Purpose |
|---|---|---|
| `/admin/overview` | Placement Analytics | Campus placement funnel, skill supply vs. role demand, drive conversion metrics. |
| `/admin/drives` | Drive Management | Create placement drives, bind company organizations, manage drive lifecycle. |
| `/admin/drives/:driveId/rules` | Eligibility Rule Builder | Author and publish immutable versioned eligibility rule sets and run batch evaluations. |
| `/admin/taxonomy` | Skill & Role Catalog | Manage job roles, skill requirement matrices, and (for platform admin) canonical taxonomy. |
| `/admin/fairness` | Fairness Monitor | View anonymized cohort selection-rate parity alerts and eligibility bottleneck diagnostics. |
| `/admin/audit-logs` | Audit Trail | Filterable, read-only log of verifications, eligibility evaluations, consent changes, and recruiter queries. |
| `/admin/reports` | Reports | Generate and download placement, readiness, and audit reports. |

---

## 8. Intelligence Architecture (Deterministic vs. AI/ML Boundary)

> **Status: PLANNED — NOT IMPLEMENTED.** There is no deterministic engine and no adapter. See [ADR-0008](decisions/ADR-0008-deterministic-first-intelligence.md) (Proposed).


PlaceME enforces a strict boundary between **Deterministic Engines** and **AI/ML Adapters**:

### Deterministic Core (Mandatory, Auditable, Zero-Hallucination)
1. **Eligibility Engine:** Evaluates versioned rule ASTs (`min_cgpa`, `max_active_backlogs`, `allowed_branches`, `graduation_years`, `required_skills[{skill_id, min_level}]`) against verified student state. Produces identical outputs on replay.
2. **Evidence Status Transitions:** Finite state machine preventing invalid jumps (e.g., a student cannot transition `draft` directly to `verified`; only `verifier`/`tenant_admin` can verify or reject).
3. **Assessment Scoring:** Pure deterministic calculation from stored question keys/weights (`earned_points / total_points`), updating verified skill proficiency only when passing rules are met.
4. **Skill-Gap Calculations:** Deterministic vector comparison between `student_skill_profiles` (verified levels) and `job_role_skills` (target levels and weights).
5. **Permission & Consent Enforcement:** Explicit RBAC + tenant + consent predicate checks on every endpoint and database transaction.

### Pluggable AI/ML Adapters (`app/shared/ai_protocols.py`)
1. `JDParserAdapter`: Extracts candidate skill requirements from raw job descriptions into **draft** `job_role_skills` that a human admin/recruiter must review and save.
2. `SkillExtractorAdapter`: Suggests skill tags from GitHub repository metadata (`README`, dependency manifests) as **unverified claims** requiring evidence verification.
3. `LearningRecommenderAdapter`: Ranks curated learning resources for identified deterministic skill gaps.
4. `TrendAnalyzerAdapter`: Summarizes aggregated industry skill demand trends (future milestone; requires real dataset & evaluation benchmark before activation).

> **Strict Rule:** When no AI provider is configured or a capability is not yet implemented, adapters either execute a documented rule-based keyword matcher (tagged `source="rule_based"`) or return `status="not_configured"`. Unsupported capabilities are never mocked as real AI intelligence.

---

## 9. Security, Privacy & Governance Considerations

> **Status: PARTIAL — read each bullet against reality:** Argon2id ✔ implemented · HttpOnly cookies, no `localStorage` ✔ implemented · "Multi-Tenant Defense in Depth … RLS" ✔ runtime-enforced since Phase 01 (`TenantScopedRepository` does not exist; composite FKs not yet needed) · append-only `audit_logs` ✔ foundation since Phase 01 (append-only against the runtime role; **not** immutable against `placeme_owner`/superuser — WORM/anchoring deferred) · GitHub token encryption, no-code-execution, consent-first sharing, k-anonymity fairness — **NOT IMPLEMENTED** (planned).


- **Multi-Tenant Defense in Depth:** Every tenant-owned query runs inside a SQLAlchemy session where `SET LOCAL app.current_tenant_id = '<uuid>'` activates PostgreSQL Row-Level Security (RLS) policies, backed by `TenantScopedRepository` filters and composite `(tenant_id, id)` foreign keys.
- **Credential & Token Hygiene:**
  - Passwords hashed with Argon2id (`pwdlib` / `argon2-cffi`).
  - PlaceME auth tokens stored solely in `HttpOnly`, `SameSite=Lax`, `Secure` (in HTTPS environments) cookies — never `localStorage`.
  - GitHub tokens encrypted at rest via `cryptography.fernet` / AES-GCM with rotatable key versioning, decrypted only inside `github_integration` service calls, never logged or returned to clients.
- **No Untrusted Code Execution:** Repository inspection uses read-only API calls and pure-data parsers with strict payload size limits and timeouts.
- **Consent-First Data Sharing:** Recruiters can only view student profiles and evidence when an active, unrevoked `consent_records` entry covers the drive/search purpose. Revocation takes effect immediately on subsequent queries.
- **Immutable Audit Logging:** Security-critical actions (logins, role changes, GitHub connect/revoke, evidence verification, rule publishing, eligibility evaluation, recruiter exports, consent grant/revoke) emit structured `audit_logs` records containing actor, tenant, action, target entity, correlation ID, and timestamp.
- **PII Minimization:** Fairness monitoring aggregates at cohort/department granularity with minimum group-size suppression ($k \ge 5$) to prevent re-identification.

---

## 10. Ordered Implementation Milestones

> **Status of the teammate's milestones (M-labels) as of 2026-12-05** — retained as history; the plan of record is [PHASE_PLAN.md](PHASE_PLAN.md):
>
> | Milestone | Status | Note |
> |---|---|---|
> | M0 Repo & Infrastructure | **DONE** (local) | Compose healthy; CI workflows exist (remote results UNVERIFIED) |
> | M1 Multi-Tenancy, Identity & RBAC | **DONE (Phase 01)** | Runtime-enforced RLS, role separation, multi-role RBAC and `audit_logs` foundation delivered in Phase 01 (was PARTIAL at Phase 00) |
> | M2 – M8 | **NOT IMPLEMENTED** | Redistributed across Phases 02–07 |


Each milestone produces working, tested, migrated vertical slices verified before starting the next:

| Phase | Milestone | Key Deliverables & Verification Gate |
|---|---|---|
| **M0** | **Repo & Infrastructure Foundation** | `docker-compose.yml` (Postgres 16, Backend, Frontend), `.env.example`, `uv` + `npm` lockfiles, FastAPI health endpoints, Alembic baseline, React + Vite + Tailwind + shadcn/ui shell, GitHub Actions CI workflows. **Gate:** `docker compose up` healthy + CI passes. |
| **M1** | **Multi-Tenancy, Identity & RBAC** | `tenants`, `users`, `tenant_memberships`, `refresh_sessions`, RLS session middleware, HttpOnly cookie auth, login/tenant-switch UI, `audit_logs` foundation. **Gate:** Cross-tenant isolation integration tests pass under RLS. |
| **M2** | **Student Profiles & Skill Taxonomy** | `student_profiles`, `skill_categories`, `skills`, `student_skill_profiles`, seed canonical taxonomy command, Student Profile & Admin Catalog UI. **Gate:** CRUD + role permission tests pass. |
| **M3** | **Evidence Engine & Verifier Workflow** | `evidence_items`, `evidence_skill_claims`, deterministic state machine, Verifier review queue UI, Student portfolio UI, deterministic skill profile aggregation. **Gate:** State-transition & skill rollup tests pass. |
| **M4** | **GitHub Integration (Read-Only & Encrypted)** | `GitHubProvider` protocol, OAuth/App callback, encrypted token storage, repo allowlist, `integration_sync_jobs`, non-executing manifest/language analyzer, revocation flow, GitHub connect UI. **Gate:** Encryption, revocation, and zero-execution mocked-GitHub tests pass. |
| **M5** | **Job Roles, Skill-Gap & Learning Paths** | `job_roles`, `job_role_skills`, deterministic gap engine, `learning_paths`, rule-based + protocol-ready `JDParserAdapter`, Student Skill-Gap & Learning Path UI. **Gate:** Deterministic gap calculation unit + API tests pass. |
| **M6** | **Assessment Engine** | `assessments`, `assessment_questions`, `assessment_attempts`, deterministic scorer, verified skill promotion on pass, Student Assessment Runner UI. **Gate:** Timing/scoring/promotion tests pass. |
| **M7** | **Placement Drives, Versioned Rules & Recruiter Search** | `organizations`, `placement_drives`, `eligibility_rule_versions`, `eligibility_evaluations`, `drive_applications`, `consent_records`, `recruiter_shortlists`, Admin Rule Builder + Student Drive Apply + Recruiter Search UI. **Gate:** Rule immutability, eligibility determinism, and consent-gate tests pass. |
| **M8** | **Analytics, Fairness Monitoring & Reporting** | `fairness_metric_snapshots`, `reports`, cohort disparity calculator, Admin Analytics, Fairness & Audit Log UI, CSV/JSON report export. **Gate:** $k$-anonymity suppression, metric accuracy, and end-to-end smoke suite pass. |
