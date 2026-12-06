# ADR-0013 — Public self-registration disabled by default

- **Status:** Accepted
- **Provenance:** Approved in Phase 01 ("controlled demonstration baseline"); implemented in Phase 01
- **Date:** 2026-12-05
- **Related phases:** 01; a proper onboarding/invitation flow is deferred to a student-onboarding phase

## Context
`POST /auth/register` let anyone create a student membership and profile in any college by slug, and `GET /tenants` listed every college with its UUID (KI-03, KI-12). Student identity must be trustworthy for evidence and placement decisions.

## Decision
- Backend setting `ALLOW_PUBLIC_REGISTRATION` (default **false**). When false, `register` creates nothing, records `auth.registration.rejected` (reason + validated slug only; no email) and returns **403 `AUTH_REGISTRATION_DISABLED`**.
- The enabled path is retained for backward compatibility and tests only; enabling it re-opens unrestricted enrolment and must be confined to isolated databases.
- `GET /tenants` returns only `{slug, name}` (no internal UUIDs).
- Frontend flag `VITE_ENABLE_SELF_REGISTRATION` (default false) hides the sign-up link and replaces `/register` with an explanatory page. The backend flag is authoritative.
- Accounts are provisioned by the seed script (dev) — no invitation portal exists yet.

## Alternatives considered
Invitation tokens or enrolment lists now (deferred by the owner to onboarding work); deleting the endpoint (breaks existing tests/clients).

## Consequences and trade-offs
- There is currently **no in-product way to create accounts** other than the dev seed script; staff onboarding must be built before real use.
- Rejected attempts are written to `audit_logs`; without rate limiting (deferred) this is a potential write-amplification vector.


## Update — Phase 01 remediation (2026-12-06)

Rejected registrations are **no longer written to `audit_logs`**; they are logged as the structured application event `auth.registration.rejected` (reason + validated slug, request ID; no email or password). This removes the write-amplification vector noted above (300 rejected requests had produced 300 rows). The HTTP behaviour is unchanged (403 `AUTH_REGISTRATION_DISABLED`). Test: `test_rejected_registrations_do_not_grow_audit_log`. Evidence: [PHASES/PHASE_01_REMEDIATION.md](../PHASES/PHASE_01_REMEDIATION.md).
