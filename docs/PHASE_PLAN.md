# PlaceME — Phase Plan

> ## ⚠ WORKING PLAN — NOT APPROVED, NOT IMPLEMENTED
> This is an **editable proposal** created in Phase 00 (2026-12-05). **Phase 00 is committed; Phase 01 was approved and implemented, its security remediation is complete (second independent review: approvable with required fixes — fixes done), and it is committed on `mehul` as a hackathon demo candidate.** No later phase is approved or started. Scope, order and acceptance criteria will be revisited at the start of each phase and recorded in an ADR / [PROJECT_HISTORY.md](PROJECT_HISTORY.md) when changed. Nothing here may be cited as a capability of the product.

## Naming and legacy labels

Earlier documents use two other labelling schemes. They are **kept for history** but are not the plan of record:

| Legacy label | Where | Meaning | Rough mapping |
|---|---|---|---|
| `Phase 0 / 1 / 2` | `PROJECT_HISTORY.md` (teammate) | Blueprint → scaffold → auth + tenancy | All completed *before* Phase 00; "Phase 2 Complete" was **over-stated** (see correction C-01) |
| `M0 … M8` | `ARCHITECTURE.md §10` | Teammate's milestone list | M0 ≈ done; M1 ≈ partly done (no `audit_logs`, RLS not runtime-enforced); M2–M8 not started |

**From Phase 00 onward, `Phase NN` in this file is the only phase scheme.** The teammate's five proposed feature groups (student profile & evidence; GitHub; skill-gap & learning; mock drives & assessments; admin & recruiter intelligence) are redistributed across Phases 02–07 below.

## Direction (working proposal)

1. Harden the existing security foundation (Phase 01).
2. Build a focused **Demo Zero** vertical: *Student Profile → Evidence → Target Job Role → Deterministic Skill Matching → Explainable Gaps → Practical Proof Recommendations* (Phases 02–04).
3. Defer GitHub, ML, RAG, agents and full placement workflows until Demo Zero is validated.

## Phase summary

| Phase | Title | Status |
|---|---|---|
| 00 | Project governance & documentation | **DONE** — commit `af04625`, pushed to `origin/mehul` |
| 01 | Foundation & security hardening | **Remediation complete** — committed on `mehul` (demo candidate; not merged into `main`) ([report](PHASES/PHASE_01_FOUNDATION.md), [remediation](PHASES/PHASE_01_REMEDIATION.md)) |
| 02 | Student profile, competency & evidence management | PLANNED |
| 03 | Deterministic role intelligence, gap analysis & learning paths | PLANNED |
| 04 | End-to-end Demo Zero integration & validation | PLANNED |
| 05 | GitHub integration | PLANNED (deferred) |
| 06 | Mock drives & assessment engine | PLANNED (deferred) |
| 07 | T&P & recruiter intelligence | PLANNED (deferred) |
| 08 | Advanced AI/ML & bounded agent orchestration | PLANNED (deferred) |

---

## Phase 00 — Project governance & documentation

- **Objective:** Make the repo independently understandable, historically traceable and safe for multi-agent development.
- **Scope:** Documentation system, contracts, ADRs, history baseline, `CLAUDE.md`, reconciliation of legacy docs. **No application code, Docker, migration or database changes.**
- **Dependencies:** Comprehensive audit (done 2026-12-05).
- **Acceptance criteria:** All §4 documents exist; legacy docs annotated; links/paths valid; `git diff --check` clean; only docs + `CLAUDE.md` + `README.md` changed; no application tests claimed.
- **Deferred:** Everything product-related.
- **Record:** [PHASES/PHASE_00_BASELINE.md](PHASES/PHASE_00_BASELINE.md).

## Phase 01 — Foundation & security hardening

> **Outcome (2026-12-05):** delivered items 1–6, 8 and 9 below, plus a frontend role picker; item 7 delivered only partially (timing equalisation); item 10 partially (app containers no longer receive the whole `.env`). Deferred: rate limiting, security headers, refresh-reuse detection, password reset, email verification, build-context `.dockerignore`, `vite` direct dependency, onboarding/invitations. Approved registration policy = **disabled by default** (ADR-0013); approved role model = **multiple roles per tenant with explicit active role** (ADR-0012). Git workflow: single long-lived branch `mehul`, one commit per phase. Full record: [PHASES/PHASE_01_FOUNDATION.md](PHASES/PHASE_01_FOUNDATION.md).

> **Remediation (2026-12-06):** after an independent adversarial review, the Phase 01 scope was completed with: rotated admin password and `JWT_SECRET`, loopback-only ports, per-service environments, migrator credential moved to a one-shot `migrate` service, migration `0005` (effective function default ACL; student-only runtime membership inserts), pool check-in reset of RLS context, owner-engine role persistence, registration rejections logged instead of audited, request-ID validation, an in-process login limiter (item 7 now partial: no security headers, no distributed limiter) and stricter tests. Corrected claims: RLS does not defend against arbitrary SQL as the runtime role; audit logs are append-only against the runtime role, not immutable. Record: [PHASES/PHASE_01_REMEDIATION.md](PHASES/PHASE_01_REMEDIATION.md). Phase 02 is **not** started.

- **Objective:** Make the existing foundation trustworthy before building on it.
- **Candidate scope** (to be confirmed at kickoff):
  1. **Separate DB roles** — owner/migration role vs. non-superuser, non-`BYPASSRLS` **runtime login role**; compose/CI/test config updated; default privileges for future tables (KI-01, KI-02, KI-21).
  2. **RLS isolation tests run as the runtime role**, including missing-context fail-closed and pooled-connection checks (EC-TEN-3/4/6).
  3. **Gated registration** — decision needed (invite, enrolment list, or admin-created); stop open slug-based enrolment (KI-03, KI-12).
  4. **Membership model** — resolve multiple roles per tenant (single role per user/tenant, or multi-role support) and fix the lookup (KI-04).
  5. **Student create hardening** — validate target user/membership, translate integrity errors to 4xx, remove commit-in-repository (KI-05).
  6. **Audit-log foundation** — `audit_logs` table (append-only), writer service, auth events (KI-06).
  7. **Auth hardening** — login rate limiting/lockout, security headers, enumeration timing (KI-13), optional refresh-reuse detection (KI-18).
  8. **Test hygiene** — isolated test DB fixture, cleanup, safe README commands (KI-10, KI-11).
  9. **Frontend** — 401→refresh→retry in `apiRequest`; fix tenant-switch navigation/error handling (KI-14).
  10. **Housekeeping** — build-context `.dockerignore`, `vite` direct dependency, prod compose `COOKIE_SECURE` (KI-15, KI-16).
- **Dependencies:** Human approval; decision on registration policy and role model (ADRs).
- **Acceptance criteria (measurable):**
  - `SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = <runtime role>` returns `f, f`; the running app's `current_user` is that role.
  - A test connected as the runtime role sees **0** tenant-B rows with tenant-A context, **0** rows with no context, and cannot write cross-tenant rows.
  - Registration into a tenant without authorisation returns 4xx; the demo flows still work.
  - A user with two roles in one tenant can authenticate without a 500 (or is rejected cleanly by constraint).
  - Invalid `POST /students` input returns 4xx RFC 7807 errors, never 500.
  - Audit rows are written for login success/failure, logout, tenant switch, registration.
  - All existing 15 + 4 tests still pass, plus new tests; CI uses the runtime role.
- **Deferred:** All product features; password reset; email verification (unless approved).

## Phase 02 — Student profile, competency & evidence management

- **Objective:** Model what a student can *prove*.
- **Scope:** Richer `student_profiles`; skill taxonomy (seeded, deterministic); `evidence_items` with review status; competency records with states **Claimed / Observed / Evidence-linked / Verified / Expired**; assessor review queue (minimal); student evidence UI; audit events for review decisions.
- **Dependencies:** Phase 01 (runtime role, audit log, role model — delivered); ADR-0007 state-transition ADR; decision on a tenant-scoped member directory (staff currently cannot read other users' names); an onboarding path for real students (KI-22) before any non-demo use.
- **Acceptance criteria:** evidence review status and competency state are separate columns/types; no path makes a skill `Verified` without reviewed evidence; evidence expiry moves competency to `Expired`; tenant-isolation tests (runtime role) for every new table; state-machine unit tests; API + schema docs updated.
- **Deferred:** GitHub ingestion, automated verification, assessments.

## Phase 03 — Deterministic role intelligence, gap analysis & learning paths

- **Objective:** Explainable, reproducible gaps and practical next steps.
- **Scope:** `job_roles` + weighted required skills (manual and/or rule-based JD keyword extraction, human-confirmed); deterministic gap computation from competency states; explanation payload per gap; curated catalogue of practical proof tasks; ordered learning/proof path.
- **Dependencies:** Phase 02.
- **Acceptance criteria:** identical inputs ⇒ identical gap output (golden tests); every gap lists contributing evidence/competency and rule applied; recommendations come from the catalogue with provenance tag; no AI claims.
- **Deferred:** Embeddings, LLM-assisted parsing, semantic matching.

## Phase 04 — End-to-end Demo Zero integration & validation

- **Objective:** One coherent, demonstrable vertical slice.
- **Scope:** Seeded demo dataset; student journey UI; assessor review; T&P read-only view of cohort readiness (minimal); E2E tests; performance/usability notes.
- **Dependencies:** Phases 01–03.
- **Acceptance criteria:** scripted E2E scenario passes from a clean DB (migrate → seed → journey); measured results recorded (not asserted); known limitations documented.
- **Deferred:** GitHub, drives, assessments, recruiter workflows.

## Phase 05 — GitHub integration *(deferred)*

- **Objective:** Read-only, student-authorised repository evidence.
- **Scope:** `GitHubProvider` abstraction; GitHub App/OAuth with repo allowlist; encrypted token storage; non-executing metadata sync; revocation.
- **Dependencies:** Phase 02 (evidence model); encryption-key management ADR.
- **Acceptance criteria:** tokens never returned/logged; revocation tested; **no code execution**; repository signals produce *Observed* evidence only — never `Verified` by themselves (EC-VER-1).
- **Deferred:** ML-based code analysis.

## Phase 06 — Mock drives & assessment engine *(deferred)*

- **Scope:** `organizations`, `placement_drives`, versioned immutable eligibility rules, evaluations snapshots; assessments (question bank, attempts, deterministic scoring) feeding competency evidence.
- **Dependencies:** Phases 02–04.
- **Acceptance criteria:** rule immutability, eligibility determinism, scoring/timing tests.

## Phase 07 — T&P & recruiter intelligence *(deferred)*

- **Scope:** Consent records, consent-gated recruiter discovery/shortlists, T&P analytics, fairness aggregates with k-anonymity, reports.
- **Dependencies:** Phases 04, 06; audit log; consent model ADR.
- **Acceptance criteria:** recruiters see only consented students; k-anonymity suppression tested; every access audited.

## Phase 08 — Advanced AI/ML & bounded agent orchestration *(deferred)*

- **Scope:** Adapters behind protocols for JD parsing, semantic matching, recommendation; RAG/embeddings if justified by data; bounded, auditable agents whose outputs are *suggestions* with provenance.
- **Dependencies:** Phase 04 validated; evaluation datasets and benchmarks; ADR on AI boundaries (see ARCHITECTURE Conflict 5).
- **Acceptance criteria:** measured improvement over deterministic baseline on a defined evaluation set; AI output can never alter verification state or eligibility.
