# ADR-0001 — Multi-tenant modular monolith

- **Status:** Accepted
- **Provenance:** Retrospective (recorded 2026-12-05 from verified implementation and `ARCHITECTURE.md §2`; no earlier approval record exists)
- **Date:** 2026-12-05
- **Related phases:** all

## Context
The teammate's blueprint (`docs/ARCHITECTURE.md §2`) and code organise the backend as a single FastAPI process with domain modules under `backend/app/modules/` (`identity`, `students` implemented), each following `router → service → repository → models`, sharing one PostgreSQL database.

## Decision
Keep a single deployable backend (modular monolith) with strict module boundaries and layered module internals. Multi-tenancy is by shared schema with a `tenant_id` column.

## Alternatives considered
*(not recorded historically — listed here for completeness, not as history)* microservices; database-per-tenant; schema-per-tenant. The blueprint explicitly states "No premature microservices".

## Reasons
Small team, single database transactions, simplest operations, easier RLS enforcement with one schema.

## Consequences and trade-offs
- Cross-module calls must go through service interfaces (stated in the blueprint; **not yet enforced by tooling**; only two modules exist, `students.service` imports `identity.dependencies`).
- Shared-schema tenancy makes RLS + runtime role correctness critical (ADR-0005, ADR-0006).
- Background work will need a pattern later (blueprint proposes FastAPI `BackgroundTasks`, **not implemented**).
