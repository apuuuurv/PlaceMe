# ADR-0004 — Membership-based tenant and role resolution

- **Status:** Accepted
- **Provenance:** Retrospective (implemented in `identity/dependencies.py` → `get_tenant_context`; tested)
- **Date:** 2026-12-05
- **Related phases:** 01

## Context
Users are global; colleges are tenants; a user may belong to several tenants with different roles.

## Decision
Tenant context for a request = `X-Tenant-ID` header if present, else the session's active tenant. The user's **active `tenant_memberships` row is re-read from the database** on every request; the role used for authorisation comes from that row, never from JWT claims. Only then is `app.current_tenant_id` bound for the transaction.

## Alternatives considered
Trusting `tid`/`role` JWT claims (faster, stale after membership changes); subdomain-based tenant resolution (not discussed).

## Reasons
Membership changes/revocations take effect immediately; a forged or stale header cannot grant access (test: spoofed `X-Tenant-ID` → 403).

## Consequences and trade-offs
- Extra DB query per request.
- **Known defect (KI-04):** the lookup assumes one row per `(tenant, user)`, but the unique constraint is `(tenant, user, role)`. A user with two roles in one tenant would produce a 500. A role-model decision is required in Phase 01.
- `/auth/me` still returns the JWT role claim (KI-19).

## Update — Phase 01 (2026-12-05)

The one-row assumption (KI-04) is removed. Memberships are read as a collection and an explicit, database-verified active role is resolved per request — see [ADR-0012](ADR-0012-multi-role-active-role.md). The active tenant/role now come from the server-side session row, not JWT claims; `/auth/me` reports the database-verified role (KI-19 resolved).
