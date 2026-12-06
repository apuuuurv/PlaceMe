# ADR-0014 — Append-only audit log foundation

- **Status:** Accepted
- **Provenance:** Approved in Phase 01; implemented in migration `0004_role_separation_rls_audit` and `backend/app/modules/audit/`
- **Date:** 2026-12-05
- **Related phases:** 01; every later phase emitting security or decision events

## Context
Evidence verification and placement decisions (later phases) must be traceable. No audit mechanism existed (KI-06).

## Decision
- Table `audit_logs(id, tenant_id NULL, actor_user_id NULL, event_type, entity_type, entity_id, request_id, metadata JSONB, created_at)` with FKs (RESTRICT), format/size checks (`event_type` dotted lowercase; metadata a JSON object ≤ 4 KB) and indexes on `(tenant_id, created_at)`, `(actor_user_id, created_at)`, `(event_type, created_at)`.
- **Append-only, three layers:** (1) runtime role has **INSERT only**; (2) FORCE RLS with an INSERT policy that pins `tenant_id` to the transaction's tenant context (or NULL) and `actor_user_id` to the user context (or NULL); the owner may only SELECT; (3) triggers raise on UPDATE/DELETE (row) and TRUNCATE (statement) — this also stops superusers, who bypass RLS (they can still disable triggers; that is an administrative act outside the application).
- Writer `record_event()` inserts in the caller's transaction (before commit, while RLS context exists). Failed-request events use a dedicated commit before raising.
- `sanitize_metadata()` keeps only flat scalars, drops keys matching password/token/secret/jwt/cookie/authorization/credential/hash/otp/api_key, truncates strings to 200 chars and replaces payloads over 2 KB with `{"_truncated": true}`. Callers pass minimal fields; request bodies are never logged.
- Phase 01 events: `auth.login.succeeded`, `auth.login.failed`, `auth.logout`, `auth.context.switched`, `auth.registration.rejected`, `auth.registration.succeeded`, `membership.created`, `student_profile.created`.
- No query API or UI in Phase 01.

## Alternatives considered
Application log files only (not queryable, not tamper-resistant); a separate audit database (operational overhead now).

## Consequences and trade-offs
- `actor_user_id` FK with RESTRICT means users with audit history cannot be hard-deleted (acceptable; account deletion/anonymisation is a future decision).
- Downgrading migration 0004 drops the table and its records — back up first.
- Unauthenticated events (failed login, rejected registration) are unbounded until rate limiting exists.


## Update — Phase 01 remediation (2026-12-06): corrected integrity claim and event scope

- **Corrected claim.** Audit records are **append-only against the normal application runtime role**: `placeme_app` has INSERT only, and the triggers block UPDATE/DELETE/TRUNCATE for it. The statement above that the triggers "also stop superusers" overstated the guarantee: `placeme_owner` (reachable by anyone holding the migrator credential) can disable the triggers, alter or drop RLS policies and drop the table; a PostgreSQL superuser bypasses RLS and can disable triggers or rewrite storage. The log is therefore **not immutable or tamper-proof** against privileged database users. Stronger guarantees (external append-only/WORM storage, hash chaining with external anchoring) are deferred (KI-27).
- **`auth.registration.rejected` is no longer an audit event.** While registration is disabled every request is anonymous and rejected before any state change, and the review showed 300 requests → 300 rows. Rejections are now a structured application-log event (`event: auth.registration.rejected`, `data: {reason, tenant_slug}`, request ID attached; no email/password). Earlier rows stay in the table. If registration is ever enabled, successful registrations remain audited.
- **Failed logins** remain audited but are now bounded by the in-process login limiter; throttled attempts (429) are logged as `auth.login.rate_limited`, not audited.
- **Request IDs** stored in `audit_logs.request_id` are the caller's `X-Request-ID` only when it matches `^[A-Za-z0-9._-]{1,64}$`; otherwise a server-generated UUID.
- Current audit event types: 7. Evidence: [PHASES/PHASE_01_REMEDIATION.md](../PHASES/PHASE_01_REMEDIATION.md).
