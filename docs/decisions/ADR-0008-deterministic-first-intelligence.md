# ADR-0008 — Deterministic intelligence first

- **Status:** Proposed
- **Provenance:** Design intent exists in `ARCHITECTURE.md §3 Conflict 5` and §8 (retrospective); adoption as the *first implementation approach* is part of the owner's working direction (not yet approved)
- **Date:** 2026-12-05
- **Related phases:** 03 (deterministic gap/learning), 08 (AI/ML)

## Context
Verified: **no** intelligence code exists (no LLM, embedding, vector, RAG, agent or ML dependency). The product name says "Agentic".

## Decision (proposed)
1. Eligibility, verification, gap computation and scoring are deterministic, reproducible and explainable.
2. Phase 03 uses rule-based role-skill matching and a curated practical-task catalogue; outputs carry the rule/evidence that produced them.
3. Any later AI/ML component is behind a typed protocol, returns **suggestions** tagged with provenance and confidence, degrades honestly (`not_configured`) and can never change verification state or eligibility.

## Alternatives considered
LLM-first JD parsing and recommendations; embeddings from day one.

## Reasons
Explainability and auditability are product pillars; no evaluation data or benchmark exists yet to justify ML complexity.

## Consequences and trade-offs
- Initial matching quality is limited by taxonomy coverage.
- "Agentic" remains a roadmap term until Phase 08; docs must not describe current behaviour as AI.
