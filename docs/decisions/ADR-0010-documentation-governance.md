# ADR-0010 — Documentation governance

- **Status:** Accepted
- **Provenance:** Approved in Phase 00 (project owner's instruction)
- **Date:** 2026-12-05
- **Related phases:** 00 and every later phase

## Context
At audit time the architecture, API and schema docs described a system many times larger than the code, used role names absent from the code, and `PROJECT_HISTORY.md` declared "Phase 2 Complete" while key deliverables (audit log, runtime RLS) were missing. Three phase-numbering schemes coexisted (legacy Phase 0–2, M0–M8, new Phase 00–08).

## Decision
1. **Source-of-truth hierarchy** (code/migrations → tests → API/schema → ADRs → docs → roadmap) — see [ENGINEERING_CONTRACTS.md §1](../ENGINEERING_CONTRACTS.md).
2. Single **status-label** vocabulary (DONE, PARTIAL, SCAFFOLDED, MOCKED, PLANNED, NOT IMPLEMENTED, UNVERIFIED).
3. `PROJECT_HISTORY.md` is **append-only**; errors are fixed by appended *correction records*, not edits.
4. Legacy design documents are **kept**, annotated with a status banner and an "implemented reality" section; planned content stays in clearly labelled planned-design sections.
5. Each phase ends with a report in `docs/PHASES/` from the template, updates to `IMPLEMENTATION_STATUS.md` and `PROJECT_CONTEXT.md`, and a human-review stop.
6. `CLAUDE.md` binds coding agents to this workflow.

## Alternatives considered
Rewriting all docs to match the code (loses design intent and history); leaving docs untouched (misleading).

## Reasons
Honest, traceable, agent-safe documentation.

## Consequences and trade-offs
- More documentation upkeep per phase (accepted as part of "done").
- Legacy docs are intentionally mixed (implemented + planned); readers must use the banners and §0 sections.
- Legacy history contains non-portable absolute links (KI-17) that are left in place.
