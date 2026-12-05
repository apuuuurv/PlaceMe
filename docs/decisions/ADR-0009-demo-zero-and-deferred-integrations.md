# ADR-0009 — Harden first, then Demo Zero; defer GitHub and agent orchestration

- **Status:** Proposed
- **Provenance:** Working proposal from the project owner (Phase 00 instruction §8). **Not approved.**
- **Date:** 2026-12-05
- **Related phases:** 01–05, 08

## Context
The teammate proposed five feature groups: (1) student profile & evidence, (2) secure GitHub integration, (3) skill-gap & learning intelligence, (4) mock-drive & assessment engine, (5) admin & recruiter intelligence. The 2026-12-05 audit found the security foundation incomplete (KI-01…KI-06) and no product features implemented.

## Decision (proposed)
1. Phase 01 hardens the foundation first.
2. Phases 02–04 deliver **Demo Zero**: *Student Profile → Evidence → Target Job Role → Deterministic Skill Matching → Explainable Gaps → Practical Proof Recommendations*.
3. GitHub integration (Phase 05), mock drives/assessments (06), T&P/recruiter intelligence (07) and advanced AI/agents (08) are deferred until Demo Zero is validated.

## Alternatives considered
Follow the teammate's order (profile → GitHub → gaps → assessments → recruiter); build GitHub ingestion first to generate evidence automatically.

## Reasons
Building features on a leaking tenancy boundary multiplies later rework; a narrow end-to-end slice proves the core value earlier; GitHub adds security-sensitive surface (OAuth, encrypted tokens) that is not needed to demonstrate the loop.

## Consequences and trade-offs
- Evidence in Demo Zero is entered/uploaded manually, so it demonstrates less automation.
- Departure from the teammate's ordering is a recorded **scope change** ([PROJECT_HISTORY.md](../PROJECT_HISTORY.md)).
- To be re-validated when Phase 01 completes.
