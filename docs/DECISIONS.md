# PlaceME — Decision Index

> Index of architecture and project decisions. Detailed records live in [`decisions/`](decisions/). New decisions are appended; superseded ones are marked, **never deleted** ([ENGINEERING_CONTRACTS.md](ENGINEERING_CONTRACTS.md) EC-DOC-3). Updated: Phase 01 (2026-12-05).

## Status vocabulary

- **Proposed** — written down, not yet approved.
- **Accepted** — approved (by the human owner in an explicit instruction) or, for *retrospective* records, a verified fact of the implementation.
- **Superseded / Rejected** — kept for history.

## Provenance vocabulary (important)

- **Retrospective** — the decision was implicit in the teammate's code or design docs. No approval record exists. Phase 00 recorded it *because it is verifiably true of the repository*, not because it was formally approved earlier.
- **Approved in Phase NN** — stated as a requirement in the project owner's instruction for that phase.
- **Working proposal** — direction under discussion; not approved.

## Index

| ADR | Decision | Status | Provenance | Implemented? | Phase |
|---|---|---|---|---|---|
| [0001](decisions/ADR-0001-modular-monolith.md) | Multi-tenant modular monolith (FastAPI) | Accepted | Retrospective | **Yes** (3 modules: identity, students, audit) | — |
| [0002](decisions/ADR-0002-core-technology-stack.md) | PostgreSQL 16; React + TypeScript; Docker Compose (local); GitHub Actions (CI) | Accepted | Retrospective | **Yes** | — |
| [0003](decisions/ADR-0003-cookie-session-authentication.md) | HttpOnly-cookie sessions: short JWT access + rotating opaque refresh + CSRF double-submit | Accepted | Retrospective (updated Phase 01) | **Yes** | — |
| [0004](decisions/ADR-0004-membership-based-tenant-resolution.md) | Tenant & role resolved from DB membership on every request; JWT claims not authoritative | Accepted | Retrospective (updated Phase 01) | **Yes** — one-row defect fixed by 0012 | 01 |
| [0005](decisions/ADR-0005-postgresql-rls-tenant-isolation.md) | PostgreSQL RLS (+ app-level filters) as tenant-isolation strategy | Accepted | Retrospective (updated Phase 01) | **Yes — runtime-enforced since Phase 01** | 01 |
| [0006](decisions/ADR-0006-separate-runtime-and-migration-db-roles.md) | Separate owner / migrator / non-superuser runtime roles | Accepted | Approved in Phase 00 | **Yes (Phase 01)** | 01 |
| [0007](decisions/ADR-0007-evidence-status-vs-competency-state.md) | Evidence review status and competency state are separate concepts | Accepted | Approved in Phase 00 | No (no evidence code) | 02 |
| [0008](decisions/ADR-0008-deterministic-first-intelligence.md) | Deterministic intelligence first; AI only as provenance-tagged suggestions | Proposed | Retrospective design + working proposal | No | 03, 08 |
| [0009](decisions/ADR-0009-demo-zero-and-deferred-integrations.md) | Harden first, then Demo Zero; defer GitHub integration & agent orchestration | Proposed | Working proposal | Phase 01 (hardening) done; rest not started | 01–05 |
| [0010](decisions/ADR-0010-documentation-governance.md) | Source-of-truth hierarchy, status labels, append-only history, phase reports | Accepted | Approved in Phase 00 | **Yes** | 00 |
| [0011](decisions/ADR-0011-table-classification-and-preauth-lookups.md) | Per-table access classification; SECURITY DEFINER pre-auth lookups; no implicit RLS context in repositories | Accepted | Approved in Phase 01 | **Yes** | 01 |
| [0012](decisions/ADR-0012-multi-role-active-role.md) | Multiple roles per tenant; explicit, DB-verified active role; 409 role selection | Accepted | Approved in Phase 01 | **Yes** | 01 |
| [0013](decisions/ADR-0013-registration-disabled-by-default.md) | Public self-registration disabled by default (`ALLOW_PUBLIC_REGISTRATION=false`); public tenant list without UUIDs | Accepted | Approved in Phase 01 | **Yes** | 01 |
| [0014](decisions/ADR-0014-audit-log-foundation.md) | `audit_logs` append-only against the runtime role (INSERT-only grant, FORCE RLS, append-only triggers, sanitised metadata); not immutable against owner/superuser — claim corrected in the Phase 01 remediation | Accepted (updated 2026-12-06) | Approved in Phase 01 | **Yes** | 01 |
| [0015](decisions/ADR-0015-interim-login-throttling-and-anonymous-event-logging.md) | Interim in-process login throttling (per IP + per email, failures only); anonymous state-free rejections logged instead of audited | Accepted (interim) | Phase 01 remediation | **Yes** | 01 |

## Git workflow decision (Phase 01, approved by the owner)

`main` is the stable branch; **`mehul` is the single long-lived development branch**. Every phase is developed on `mehul` and receives its own commit; no per-phase branches; no force-push; no rewriting teammate history; nothing is merged into `main` without explicit approval; phases are committed/pushed only after human review. (Recorded in `CLAUDE.md`; no separate ADR because it is process, not architecture.)

## Decisions *not* yet made (open questions)

| Question | Needed by | Notes |
|---|---|---|
| Staff/student onboarding: invitations, enrolment lists or admin-created accounts | Before real users | Registration is disabled; only the dev seed creates accounts (ADR-0013) |
| Mapping of design role names (`tenant_admin`, `verifier`, `platform_admin`) to code roles | Phase 02 | Code roles: `student`, `tnp_admin`, `recruiter`, `assessor`, `university_admin` |
| Competency state transition rules (incl. downgrade/expiry semantics) | Phase 02 | Needs ADR before implementation (ADR-0007) |
| Tenant-scoped member directory (staff reading other users' names) | Phase 02 | `users` is self-visible only (ADR-0011) |
| Production rate-limiting mechanism (shared store vs reverse proxy); trusted proxy headers for client IP | Before production | Interim in-process limiter in place (ADR-0015); KI-13, KI-30 |
| Refresh-token reuse detection | Before production | KI-18 |
| Account deletion / anonymisation vs audit FK RESTRICT | Before production | ADR-0014 |
| Tamper-evident audit storage (WORM sink or hash chaining with external anchoring) | Before production | `audit_logs` is append-only only against the runtime role (KI-27) |
| Separate credential-verification path so the runtime role never receives password hashes | Before production | Residual T9 risk (KI-28): arbitrary SQL as `placeme_app` can enumerate all emails + hashes (second review) |
| `SECURITY DEFINER` refresh-session creation/rotation/revocation; revoke direct runtime `INSERT` (and broad `UPDATE`) on `refresh_sessions`; review runtime `INSERT` on `users`/`student_profiles` | Before production | KI-32 / KI-24: forged-context SQL can mint a session for any user (account takeover) — ADR-0005 final update |
| Team size / branch protection on GitHub | — | UNVERIFIED (not inspectable from the repository) |
