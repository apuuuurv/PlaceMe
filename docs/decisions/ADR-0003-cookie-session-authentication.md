# ADR-0003 — Cookie-based session authentication

- **Status:** Accepted
- **Provenance:** Retrospective (design in `ARCHITECTURE.md` Conflict 2; implementation verified)
- **Date:** 2026-12-05
- **Related phases:** 01 (hardening)

## Context
SPAs often keep tokens in `localStorage`, exposing them to XSS. The blueprint prohibits browser-storage tokens.

## Decision
- Access token: short-lived JWT (HS256, 15 min default) in HttpOnly cookie `placeme_access`.
- Refresh: opaque random token in HttpOnly cookie `placeme_refresh` (path `/api/v1/auth`), stored **SHA-256 hashed** in `refresh_sessions`, rotated on refresh; server-side revocation checked on every request.
- CSRF: double-submit — readable `placeme_csrf` cookie echoed in `X-CSRF-Token` on mutating requests.
- Passwords: Argon2id via `pwdlib`.

Implemented in `core/security.py`, `identity/service.py`, `identity/dependencies.py`.

## Alternatives considered
`localStorage` bearer tokens (rejected in blueprint); server-side opaque sessions only; third-party IdP (not discussed).

## Reasons
XSS resistance; instant revocation through the session row.

## Consequences and trade-offs
- One DB read for the session + user per request (acceptable at current scale).
- `SameSite=Lax` and CSRF header are the CSRF defences; login/register/refresh are not CSRF-protected (low risk, documented).
- Gaps: no rate limiting/lockout (KI-13), no refresh-reuse detection (KI-18), no password reset/email verification, `COOKIE_SECURE` defaults to false.
- The frontend lacks automatic refresh-on-401 (KI-14).

## Update — Phase 01 (2026-12-05)

Cookies and CSRF unchanged. Refresh-token lookup now goes through the `auth_lookup_refresh_session` SECURITY DEFINER function because `refresh_sessions` is RLS-protected (ADR-0011). The frontend `apiRequest` now refreshes once and retries a request that failed with 401 (auth endpoints excluded). Still open: rate limiting/lockout (KI-13), refresh-reuse detection (KI-18), password reset, email verification.
