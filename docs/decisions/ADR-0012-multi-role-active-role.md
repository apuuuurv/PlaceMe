# ADR-0012 — Multiple roles per tenant with an explicit, database-verified active role

- **Status:** Accepted
- **Provenance:** Approved in Phase 01 (owner's instruction: support several roles per institution; never auto-pick among several roles); implemented in Phase 01. Supersedes the one-row assumption noted in [ADR-0004](ADR-0004-membership-based-tenant-resolution.md).
- **Date:** 2026-12-05
- **Related phases:** 01

## Context
`UNIQUE(tenant_id, user_id, role)` always allowed several roles per user per tenant, but the lookup used `scalar_one_or_none()`, so a second role produced a 500 (KI-04).

## Decision
1. Memberships are read as a **collection** (one row per role).
2. The session row (`refresh_sessions.active_role`, new column) stores the *requested* active role for the session's active tenant. The JWT `role` claim mirrors it but is **never** used for authorisation.
3. On every tenant-scoped request `get_tenant_context` re-reads the user's active memberships for the tenant:
   - requested role held → use it;
   - no requested role and exactly one role → use it;
   - no requested role and several roles → **409 `AUTH_ROLE_SELECTION_REQUIRED`** with `available_roles`;
   - requested role no longer held → **403 `AUTH_ROLE_FORBIDDEN`** (revocation is immediate).
4. Login accepts an optional `role`; `POST /auth/switch-tenant` accepts `{tenant_id, role?}` and is also used to change role within the same tenant. Optional request headers `X-Tenant-ID` / `X-Active-Role` act as selectors only.
5. `/auth/me` returns `active_role` only if it is still a valid membership, plus `available_roles` and `role_selection_required`. `refresh` keeps a still-valid role, or auto-selects only when exactly one remains.
6. Frontend: `/select-role` picker; sidebar college and role switchers; navigation to the new role's workspace after a switch; errors shown.

## Alternatives considered
- One role per user per tenant (add a unique constraint) — rejected by the owner.
- Union of all roles' permissions — violates least privilege and makes audit attribution ambiguous.
- Auto-select the "highest" role — rejected (must not arbitrarily choose a powerful role).

## Consequences and trade-offs
- Legacy sessions (no `active_role`) keep working for single-role users; multi-role users must select a role.
- Every audit event carries the acting role in metadata where relevant.
