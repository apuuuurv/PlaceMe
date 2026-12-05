# Phase NN — <Title> — Completion Report

> **How to use:** Copy this file to `docs/PHASES/PHASE_NN_<SHORT_NAME>.md` and complete every section. Delete guidance text in *italics*. A phase may be marked **DONE** only if every acceptance criterion in §5 is verified. If anything fails, say so; do not claim completion. Then **stop and wait for human review**.

## Mandatory workflow (also in `CLAUDE.md`)

**Before implementation:** check branch and working-tree status; read `PROJECT_CONTEXT.md`, `IMPLEMENTATION_STATUS.md`, `PHASE_PLAN.md`, previous phase report; inspect related source and tests; establish acceptance criteria; identify dependencies and migration risks.

**During:** work only within approved scope; reuse existing architecture; no unrelated refactoring; preserve existing APIs unless a documented change is required; write tests alongside code; update contracts when behaviour changes; record decisions as ADRs.

**After:** run tests, lint, type checks, build; test migrations; do integration/security checks as applicable; inspect `git diff`; update every affected doc; append the record to `PROJECT_HISTORY.md`; update `IMPLEMENTATION_STATUS.md` and `PROJECT_CONTEXT.md`; complete this report; stop for review.

---

## 1. Phase ID and title
*e.g. Phase 01 — Foundation & security hardening*

## 2. Objective
*One paragraph.*

## 3. Baseline Git commit
*Output of `git rev-parse --short HEAD` and branch at start; working-tree state at start.*

## 4. Scope
*In scope / explicitly out of scope.*

## 5. Acceptance criteria
| # | Criterion (measurable) | Result (PASS / FAIL / NOT RUN) | Evidence |
|---|---|---|---|

## 6. Implementation summary
*What was built and why. Reference ADRs.*

## 7. Files added, modified or deleted
| File | Change | Purpose |
|---|---|---|

## 8. Database changes and migration IDs
*Migration revision IDs, tables/columns/constraints/policies/roles, grants, data migrations. State "none" if none.*

## 9. API contract changes
*Endpoints added/changed/removed, schemas, auth/role requirements, error codes, breaking-change handling. Confirm `API_CONTRACT.md §0` matches live `/openapi.json`.*

## 10. Architecture decisions and pivots
*ADR links; any scope change or pivot, with reason.*

## 11. Automated tests and exact results
| Command | Date | Commit | Result (counts) |
|---|---|---|---|
*Include lint, format, type check, unit, integration, tenant-isolation (as runtime role), migration, frontend, build. Never paste results you did not obtain.*

## 12. Manual verification
*Steps performed and observed outcomes.*

## 13. Security review
*Authn/authz changes, tenant isolation, secrets handling, new attack surface, checks against `ENGINEERING_CONTRACTS.md`.*

## 14. Known issues
*Link new/changed KI-IDs in `IMPLEMENTATION_STATUS.md`.*

## 15. Deferred work
*What was not done and where it is tracked.*

## 16. Rollback and migration notes
*How to roll back; backup requirements; destructive-change justification; environment/config changes developers must apply.*

## 17. Updated implementation status
*Rows changed in `IMPLEMENTATION_STATUS.md` (before → after) with evidence.*

## 18. Next-phase dependencies
*What the next phase needs; open questions requiring human decisions.*

## 19. Completion status and verification date
*DONE / PARTIAL / FAILED · date · verified by · commit(s) · "Stopped for human review".*

## Documentation checklist
- [ ] `PROJECT_HISTORY.md` — new record **appended** (not rewritten)
- [ ] `IMPLEMENTATION_STATUS.md` updated
- [ ] `PROJECT_CONTEXT.md` updated
- [ ] `API_CONTRACT.md`, `DATABASE_SCHEMA.md`, `ARCHITECTURE.md` §0 updated
- [ ] `DECISIONS.md` / ADRs added or updated
- [ ] `TESTING_STRATEGY.md` updated (RUN vs RECOMMENDED)
- [ ] Links and referenced paths checked; `git diff --check` clean
