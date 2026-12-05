# PlaceME — Decision Index

> Index of architecture and project decisions. Detailed records live in [`decisions/`](decisions/). New decisions are appended; superseded ones are marked, **never deleted** ([ENGINEERING_CONTRACTS.md](ENGINEERING_CONTRACTS.md) EC-DOC-3).

## Status vocabulary

- **Proposed** — written down, not yet approved.
- **Accepted** — approved (by the human owner in an explicit instruction) or, for *retrospective* records, a verified fact of the implementation.
- **Superseded / Rejected** — kept for history.

## Provenance vocabulary (important)

- **Retrospective** — the decision was implicit in the teammate's code or design docs. No approval record exists. Phase 00 recorded it *because it is verifiably true of the repository*, not because it was formally approved earlier.
- **Approved in Phase 00** — stated as a requirement in the project owner's Phase 00 instruction (2026-12-05).
- **Working proposal** — direction under discussion; not approved.

## Index

| ADR | Decision | Status | Provenance | Implemented? | Phase |
|---|---|---|---|---|---|
| [0001](decisions/ADR-0001-modular-monolith.md) | Multi-tenant modular monolith (FastAPI) | Accepted | Retrospective | **Yes** (2 modules) | — |
| [0002](decisions/ADR-0002-core-technology-stack.md) | PostgreSQL 16; React + TypeScript; Docker Compose (local); GitHub Actions (CI) | Accepted | Retrospective | **Yes** | — |
| [0003](decisions/ADR-0003-cookie-session-authentication.md) | HttpOnly-cookie sessions: short JWT access + rotating opaque refresh + CSRF double-submit | Accepted | Retrospective | **Yes** | — |
| [0004](decisions/ADR-0004-membership-based-tenant-resolution.md) | Tenant & role resolved from DB membership on every request; JWT claims not authoritative | Accepted | Retrospective | **Yes** (bug KI-04) | 01 |
| [0005](decisions/ADR-0005-postgresql-rls-tenant-isolation.md) | PostgreSQL RLS (+ app-level filters) as tenant-isolation strategy | Accepted | Retrospective | **Partial — policies exist, not runtime-enforced (KI-01)** | 01 |
| [0006](decisions/ADR-0006-separate-runtime-and-migration-db-roles.md) | Separate owner/migration role from non-superuser runtime role | Accepted | Approved in Phase 00 | **No — required correction** | 01 |
| [0007](decisions/ADR-0007-evidence-status-vs-competency-state.md) | Evidence review status and competency state are separate concepts | Accepted | Approved in Phase 00 | No (no evidence code) | 02 |
| [0008](decisions/ADR-0008-deterministic-first-intelligence.md) | Deterministic intelligence first; AI only as provenance-tagged suggestions | Proposed | Retrospective design (`ARCHITECTURE.md` Conflict 5) + working proposal | No | 03, 08 |
| [0009](decisions/ADR-0009-demo-zero-and-deferred-integrations.md) | Harden first, then Demo Zero; defer GitHub integration & agent orchestration | Proposed | Working proposal | No | 01–05 |
| [0010](decisions/ADR-0010-documentation-governance.md) | Source-of-truth hierarchy, status labels, append-only history, phase reports | Accepted | Approved in Phase 00 | **Yes** (this phase) | 00 |

## Decisions *not* yet made (open questions)

| Question | Needed by | Notes |
|---|---|---|
| Registration policy: invite / enrolment list / admin-created accounts | Phase 01 | Replaces open slug-based enrolment (KI-03) |
| Role model: one role per user per tenant vs. multiple roles | Phase 01 | Schema allows many; code assumes one (KI-04) |
| Mapping of design role names (`tenant_admin`, `verifier`, `platform_admin`) to code roles | Phase 01–02 | Currently only `tnp_admin`, `assessor`, `university_admin` exist |
| Competency state transition rules (incl. downgrade/expiry semantics) | Phase 02 | Needs ADR before implementation |
| Rate-limiting mechanism (in-process vs. reverse proxy vs. Redis) | Phase 01 | No Redis in stack today |
| Runtime/owner role naming and secret handling in compose/CI | Phase 01 | See ADR-0006 |
| Team size / workflow (docs say 3 engineers, protected `main`, PR review) | — | **UNVERIFIED** — GitHub settings not inspectable from the repo; all history is by a single author account |
