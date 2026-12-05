# PlaceME — Engineering Contracts

> **Purpose:** The non-negotiable rules every PlaceME change must satisfy.
> **Authority:** Established in Phase 00 (2026-12-05). These contracts are *targets the codebase must meet*, not a description of what it already does. The **Compliance** column records the honest current state.
> **Change control:** A contract may only be changed through an Accepted ADR in [`decisions/`](decisions/) and a [DECISIONS.md](DECISIONS.md) entry. Never weaken a contract silently, in code review comments, or in a phase report.

Status labels follow [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md): DONE, PARTIAL, SCAFFOLDED, MOCKED, PLANNED, NOT IMPLEMENTED, UNVERIFIED. In the Compliance columns, **MET** / **NOT MET** / **PARTIAL** / **N/A YET** describe whether the *current repository* satisfies the contract (verified 2026-12-05 against commit `f001d06`).

---

## 1. Source-of-truth hierarchy

When two sources disagree, the higher one wins, and the lower one must be corrected (with a dated correction record in [PROJECT_HISTORY.md](PROJECT_HISTORY.md), never a silent edit).

1. Actual source code and database migrations.
2. Verified test results.
3. Current API and schema implementation (live `/openapi.json`, `pg_catalog`).
4. Approved Architecture Decision Records.
5. Project documentation.
6. Proposed roadmap and future ideas.

Documentation must never claim that a planned feature is implemented because it appears in a roadmap or design specification.

---

## 2. Tenant isolation

| ID | Contract | Compliance (2026-12-05) |
|---|---|---|
| EC-TEN-1 | Every tenant-owned record carries a non-null `tenant_id` referencing `tenants(id)`. | PARTIAL — true for `tenant_memberships`, `student_profiles` (the only tenant-owned tables). |
| EC-TEN-2 | The database itself enforces the tenant boundary through PostgreSQL RLS (`ENABLE` + `FORCE`) on every tenant-owned table, in addition to application-level scoping. | PARTIAL — policies exist on both tenant-owned tables (`alembic/versions/0002_identity_and_tenant_rls.py:245-274`). |
| EC-TEN-3 | **RLS must be exercised by a non-superuser, non-`BYPASSRLS` runtime role.** Migrations run as a separate owner role. Tests that claim isolation must run as the runtime role. | **NOT MET** — the app connects as `placeme`, a superuser with `BYPASSRLS` (verified live). `placeme_app` is `NOLOGIN` and unused at runtime. Tracked as **KI-01**, scheduled for Phase 01. |
| EC-TEN-4 | Missing tenant context fails safe (zero rows / rejected write), never "all rows". | PARTIAL — policy behaviour verified fail-closed under `placeme_app`; not in force for the runtime role (see EC-TEN-3). |
| EC-TEN-5 | No cross-tenant access, via API, direct DB query, background task or shared resource. | UNVERIFIED at DB level — API-level isolation is tested (`backend/tests/test_auth_tenancy.py`); DB-level isolation is bypassed at runtime. |
| EC-TEN-6 | Tenant context is set per transaction (`set_config(..., true)`), never per connection/session, so pooled connections cannot leak context. | MET — `identity/repository.py:13-26`. |
| EC-TEN-7 | New tenant-owned tables use composite `(tenant_id, id)` keys so children cannot reference another tenant's parent. | NOT MET / N/A YET — only a `UNIQUE(tenant_id, id)` exists on `student_profiles`; no child tables yet. |
| EC-TEN-8 | Every migration that adds a table also grants the runtime role exactly the privileges it needs (no blanket grants, no reliance on one-off `GRANT ... ON ALL TABLES`). | NOT MET — `0003` grants only on tables existing at that time and grants more than needed (e.g. `DELETE` on `alembic_version`). |

## 3. Authentication and authorisation

| ID | Contract | Compliance |
|---|---|---|
| EC-AUTH-1 | Every protected endpoint depends on `get_current_auth` or `require_roles(...)`. Public endpoints are an explicit, reviewed allow-list. | MET for current endpoints; public set = health, `/tenants`, register, login, refresh. |
| EC-AUTH-2 | Sensitive actions enforce role-based authorisation server-side. The frontend `ProtectedRoute` is a UX convenience only. | MET for current endpoints. |
| EC-AUTH-3 | **JWT claims never replace database-backed membership validation.** Tenant and role are re-derived from `tenant_memberships` on each request. | MET — `identity/dependencies.py:196-241`. (`/auth/me` still echoes the JWT role claim; see KI-19.) |
| EC-AUTH-4 | Tokens live only in HttpOnly cookies; never in `localStorage`/`sessionStorage`. Mutating cookie-authenticated requests require the CSRF double-submit header. | MET. |
| EC-AUTH-5 | Secrets are never committed, logged, printed in docs or exposed via API/`VITE_*`. `.env` stays untracked. | MET (`.env` is gitignored and untracked). |
| EC-AUTH-6 | Account creation into a tenant requires an authorisation path (invite, enrolment list or admin action); a public tenant slug alone is not sufficient. | **NOT MET** — **KI-03**. |
| EC-AUTH-7 | Authentication endpoints are rate-limited / lockout-protected. | NOT MET — **KI-13**. |
| EC-AUTH-8 | A user may hold several roles in one tenant, or the model forbids it explicitly; code and schema must agree. | **NOT MET** — schema allows it, code assumes one (`identity/repository.py:82`). **KI-04**. |

## 4. Evidence integrity *(PLANNED — no evidence code exists yet)*

- EC-EVD-1: Every evidence record identifies its **student** and **tenant**.
- EC-EVD-2: Every evidence record records its **source** (type) and a **supporting reference** (URL, file, assessment id…).
- EC-EVD-3: Evidence review history is traceable: who reviewed, when, decision, rationale — append-only.
- EC-EVD-4: Competency verification requires valid supporting evidence **and** the required review.
- EC-EVD-5: Evidence records have a *review status* (e.g. draft, submitted, under review, accepted, rejected, revoked). This is **not** the competency state.

## 5. Competency states *(PLANNED)*

A student's competency in a skill is in exactly one of:

`Claimed` → `Observed` → `Evidence-linked` → `Verified` → `Expired`

(Transitions between states, including permitted downgrades and re-verification, are defined in an ADR before implementation — see [ADR-0007](decisions/ADR-0007-evidence-status-vs-competency-state.md).)

- EC-CMP-1: **Competency state ≠ evidence review status.** They are separate columns/concepts and must never be merged or used interchangeably in code, schema, API or UI.
- EC-CMP-2: State transitions are computed/validated in the service layer and covered by state-machine tests.

## 6. Verification *(PLANNED)*

- EC-VER-1: **No skill becomes `Verified` solely because a technology name appears in a repository, README, résumé or self-claim.**
- EC-VER-2: Evidence **confidence** (how strongly an item supports a claim) and **verification status** (whether a qualified reviewer/assessment confirmed it) are separate fields.
- EC-VER-3: Evidence **expiry** is respected: expired evidence stops supporting a `Verified` competency, which moves to `Expired`.
- EC-VER-4: Deterministic logic decides states and gaps. AI/ML may only *suggest*; suggestions are tagged with provenance and never mutate verification state.

## 7. API contracts

- EC-API-1: Every endpoint has explicit Pydantic request and response schemas.
- EC-API-2: Authentication and permission requirements are documented in [API_CONTRACT.md](API_CONTRACT.md) *in the same phase* the endpoint is added.
- EC-API-3: Breaking changes are versioned (`/api/v2`) or migrated with a documented deprecation path.
- EC-API-4: Errors use RFC 7807 `application/problem+json` with a stable `error_code`. Unexpected errors must not surface as unhandled 500s for foreseeable input (e.g. FK/unique violations) — **KI-05** violates this today.
- EC-API-5: "Implemented" endpoints in docs must match the live `/openapi.json`.

## 8. Database changes

- EC-DB-1: All schema changes go through Alembic migrations. No `create_all()`.
- EC-DB-2: Merged migrations are never edited. Corrections are new migrations.
- EC-DB-3: Destructive migrations (drop/rename/type-narrowing) need written justification and a backup/rollback strategy recorded in the phase report.
- EC-DB-4: Critical integrity rules are enforced by constraints (NOT NULL, FK, UNIQUE, CHECK), not only application code.
- EC-DB-5: Every migration is tested on a fresh database (`upgrade head`) and, where meaningful, `downgrade`. `alembic heads` returns exactly one head.
- EC-DB-6: Migrations run as the **owner role**; the application runs as the **runtime role** (see EC-TEN-3).

## 9. Testing

- EC-TST-1: Every major feature ships with automated tests in the same phase.
- EC-TST-2: Tenant-sensitive functionality requires isolation tests that run **as the runtime role**.
- EC-TST-3: Regression tests protect existing behaviour; the full suite must pass before a phase is reported complete.
- EC-TST-4: **No feature is declared complete without recorded test results** (exact command, counts, date, commit).
- EC-TST-5: Tests that write to PostgreSQL run only against an isolated throwaway database — never the developer's local demo database. See [TESTING_STRATEGY.md](TESTING_STRATEGY.md).

## 10. Documentation

- EC-DOC-1: Documentation is updated in the **same phase** as the implementation.
- EC-DOC-2: Planned and implemented capabilities are visibly separated (status labels, "PLANNED" sections).
- EC-DOC-3: [PROJECT_HISTORY.md](PROJECT_HISTORY.md) is append-only. Errors are corrected by appending a correction record, not by editing the past.
- EC-DOC-4: Every phase produces a completion report in `docs/PHASES/` using [the template](TEMPLATES/PHASE_COMPLETION_TEMPLATE.md).
- EC-DOC-5: Docs never contain secret values (only variable *names*).

## 11. Process

- EC-PRC-1: Work only within the approved phase scope. No silent start of another phase.
- EC-PRC-2: A phase is `DONE` only when its acceptance criteria are verified. Failures are reported honestly.
- EC-PRC-3: After a phase, stop and wait for human review.
