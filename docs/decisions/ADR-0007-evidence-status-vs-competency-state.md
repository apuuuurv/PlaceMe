# ADR-0007 — Evidence review status is separate from competency state

- **Status:** Accepted *(principle approved; schema and transitions **not yet designed or implemented**)*
- **Provenance:** Approved in Phase 00 — stated in the project owner's engineering contracts (EC-EVD-5, EC-CMP-1). The teammate's blueprint models only an evidence lifecycle (`draft → submitted → under_review → verified/rejected/revoked`) plus a rolled-up `student_skill_profiles`, and does not use these competency state names.
- **Date:** 2026-12-05
- **Related phases:** 02

## Context
Conflating "was this *document* reviewed?" with "does the *student* hold this skill?" leads to wrong verification claims (e.g. an accepted evidence item automatically making a skill Verified, or expired evidence leaving a skill Verified).

## Decision
Two independent concepts:
- **Evidence review status** — a property of an evidence record (workflow: draft, submitted, under review, accepted/rejected, revoked …; exact set to be defined in Phase 02).
- **Competency state** — a property of (student, skill): **Claimed → Observed → Evidence-linked → Verified → Expired**.

Competency becomes **Verified** only through valid supporting evidence **and** the required review. Evidence **confidence** and **verification status** are separate. Technology names in repositories only ever yield Observed-level signals.

## Alternatives considered
Single combined status; competency derived on the fly from evidence status (may still be used for computation, but state must be explicit and auditable).

## Reasons
Explainability, auditability, correct expiry behaviour.

## Consequences and trade-offs
- More tables/columns and transition logic (state-machine tests required — EC-CMP-2).
- A follow-up ADR must define transition rules (including downgrade, revocation and expiry) **before** Phase 02 implementation.
- Supersedes nothing; the teammate's `student_skill_profiles` design (`DATABASE_SCHEMA.md`) will be reconciled in that follow-up.
