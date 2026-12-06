# ADR-0015 — Interim in-process login throttling; anonymous rejections logged, not audited

- **Status:** Accepted (interim; to be superseded before production)
- **Provenance:** Phase 01 remediation instruction (findings R-08 and R-09B of the independent review), 2026-12-06
- **Date:** 2026-12-06
- **Related phases:** 01 (remediation); production preparation

## Context
The independent review showed that anonymous callers could grow `audit_logs` without limit: 300 rejected registration requests created 300 rows, and failed logins were audited without any throttling (KI-13, KI-25). Redis or another shared store is out of scope for Phase 01.

## Decision
1. **Login throttling, in process.** `/auth/login` counts *failed credential checks* in two fixed-window counters — per client IP and per SHA-256 of the normalised email — held in `app.state` (`core/rate_limit.py`). When either counter has reached its limit the request is rejected **before** any database access with `429 AUTH_RATE_LIMITED` and `Retry-After`. Defaults: window 900 s, 30 failures per IP, 10 per email, at most 10 000 tracked keys per counter (expired windows evicted first, then the oldest). Settings: `LOGIN_RATE_LIMIT_*`.
2. **Enumeration safety.** Unknown and known emails are counted identically and return the same 401/429 shapes; successful logins are not counted.
3. **Anonymous, state-free rejections go to the application log.** Public registration while disabled is logged as `auth.registration.rejected` (structured JSON with request ID; reason and validated slug only), not written to `audit_logs`. Throttled logins are logged as `auth.login.rate_limited`. Security events that change state or involve an authenticated actor remain audited.

## Alternatives considered
- Redis/shared-store limiter (correct for multiple workers; new infrastructure — deferred).
- Reverse-proxy limiting (nginx) — no proxy in the dev stack; deferred to production preparation.
- Keep auditing rejections but sample/aggregate them (more code, still a DB write per request).

## Consequences and trade-offs
- **Not a production-grade limiter:** each Uvicorn worker/instance counts separately and a restart clears counters; production needs a shared store or proxy-level limiting (KI-30).
- The IP key is the direct peer address. Behind the Vite dev proxy or any reverse proxy all clients share one key until trusted forwarded headers are configured — the per-IP limit then acts as a global failure budget.
- Per-email limits allow an attacker to temporarily lock a known account out of password login (bounded by the window). Accepted for now.
- Key eviction at the memory bound lets an attacker spraying many distinct emails push out older email counters; the per-IP counter still applies.
- Rejected registrations are no longer queryable in the database; they are in container logs only.
