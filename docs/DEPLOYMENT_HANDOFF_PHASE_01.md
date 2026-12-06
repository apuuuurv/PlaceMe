# PlaceME — Deployment Handoff, Phase 01 Demo Candidate

> **Purpose:** let a teammate deploy the pushed Phase 01 revision to obtain a demo URL for the Quasar 5.0 submission.
> **This is a controlled hackathon demo candidate, not a production-hardened placement platform.** Nothing here has been deployed yet; no public URL exists. Written 2026-12-06.

## A. Revision information

| Item | Value |
|---|---|
| Branch | `mehul` (pushed to `origin/mehul`; **not** merged into `main`) |
| Commit | the single Phase 01 commit `feat: complete PlaceME Phase 01 security foundation`, directly on top of Phase 00 `af04625`. A file cannot contain the SHA of the commit that adds it — get it with `git fetch origin && git log --oneline -1 origin/mehul` and deploy exactly that SHA |
| Repository state at commit | working tree clean apart from ignored local files (`.env`, caches); no `.env`, backups or credentials committed |
| Database schema | Alembic head `0005_default_acl_member_insert` (single head) |
| Verified before push | backend 132 passed / 0 skipped (disposable PostgreSQL 16), ruff clean; frontend typecheck (`tsc -b`), ESLint 0 errors, Vitest 11 passed, production build OK; Compose dev + prod overlay validate. GitHub CI **not run** (UNVERIFIED) |

**Included:** cookie-based login/refresh/logout, `/auth/me`, college and role switching (users can hold several roles per college), role picker, student endpoints (`/students`, `/students/me`, `/students/{id}`), PostgreSQL RLS with a restricted runtime role, append-only (against the runtime role) audit log, in-process login throttling, health endpoints, role dashboards.
**Not included:** evidence, competency, skill-gap, learning paths, assessments, placement workflows, AI features — the role dashboards are **placeholders**. Self-registration is disabled; accounts come only from the demo seed.

## B. Environment variables

Compose reads a `.env` file next to `docker-compose.yml` **for interpolation only**; no container uses `env_file`, and each service receives only the variables listed for it in `docker-compose.yml`. Start from `.env.example` (all `CHANGE_ME_*` values are deliberately invalid and refused by the code). Generate every secret with `python3 -c "import secrets; print(secrets.token_hex(32))"`, keep `.env` at mode `600`, and never commit or paste it.

| Variable | Purpose | Required | Received by |
|---|---|---|---|
| `POSTGRES_DB` | database name (e.g. `placeme`) | yes | postgres |
| `POSTGRES_USER` | PostgreSQL administrator (superuser) — provisioning/administration only | yes | postgres |
| `POSTGRES_PASSWORD` | administrator password (new random value) | yes | postgres |
| `POSTGRES_APP_PASSWORD` | password for runtime role `placeme_app` (≥ 32 chars, differs from migrator) | yes | `provision_roles.sh` only |
| `POSTGRES_MIGRATOR_PASSWORD` | password for `placeme_migrator` (≥ 32 chars) | yes | `provision_roles.sh` only |
| `DATABASE_URL` | **runtime** connection: `postgresql+asyncpg://placeme_app:<POSTGRES_APP_PASSWORD>@postgres:5432/<POSTGRES_DB>` | yes | backend only |
| `MIGRATION_DATABASE_URL` | **migration** connection: `postgresql+asyncpg://placeme_migrator:<POSTGRES_MIGRATOR_PASSWORD>@postgres:5432/<POSTGRES_DB>` | yes | migrate only (never the API) |
| `MIGRATION_DB_ROLE` | role the migrator assumes; keep `placeme_owner` | default ok | migrate |
| `JWT_SECRET` | access-token signing key (64 hex chars; ≥ 32 required; placeholders refused) | yes | backend |
| `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS` | token settings (`HS256`, `15`, `7`) | defaults ok | backend |
| `COOKIE_SECURE` | **`true` when the site is served over HTTPS** (required for the demo URL); `false` only for plain-HTTP local use | yes (set `true`) | backend |
| `CORS_ORIGINS` | allowed browser origins; set to the public HTTPS origin, e.g. `https://<your-demo-host>` (the SPA calls the API same-origin through nginx, so CORS is normally not exercised) | yes | backend |
| `ALLOW_PUBLIC_REGISTRATION` | keep `false` | default ok | backend |
| `APP_NAME`, `APP_ENV`, `LOG_LEVEL` | the prod overlay forces `APP_ENV=production` for backend and migrate | defaults ok | backend, migrate |
| `DEMO_SEED_PASSWORD` | password given to **all** demo accounts by the seed (≥ 12 chars, upper + lower + digit, not a placeholder). Share with demo users privately | yes, for seeding | migrate (seed run only) |
| `VITE_API_BASE_URL` | frontend API base; **baked in at build time**. The prod image build passes no build args, so the code default `/api/v1` is used — correct for this setup; nothing to set | no | — |
| `VITE_ENABLE_SELF_REGISTRATION`, `VITE_PROXY_TARGET` | dev-server only; irrelevant to the prod image | no | — |
| `POSTGRES_HOST`, `POSTGRES_PORT` | documentation/tooling defaults; not used by the prod services | no | — |

## C. Deployment instructions (Docker Compose production overlay)

The repository's production configuration is `docker-compose.yml` + `docker-compose.prod.yml` on **one Docker host**. What it provides: PostgreSQL with **no published port** (reachable only on the internal Compose network `placeme_net`), the backend from its `prod` image (uvicorn, non-root user, no published port), the frontend as an nginx `prod` image publishing **`80:80` (plain HTTP)** and proxying `/api/` and `/health/` to `backend:8000`, and the one-shot `migrate` service (profile `tools`) as the only holder of `MIGRATION_DATABASE_URL`.

**What it does not provide — the teammate / hosting environment must supply:**
1. **HTTPS.** There is no TLS in the repository. Put a TLS-terminating reverse proxy or the provider's load balancer in front of host port 80 and serve the demo URL over `https://`; then set `COOKIE_SECURE=true`. Do not expose port 80 publicly without TLS for the demo.
2. A Docker host with Docker Engine + Compose v2 (the overlay uses `!reset`/`!override`, which need a recent Compose v2) and `bash` (for `scripts/db/provision_roles.sh`).
3. Firewall: allow only 80/443 inbound. Never publish 5432.
4. Backups of the `postgres_data` volume, if the demo data matters.

Other topologies (separate managed services, PaaS without Compose) are **not covered or tested**. If frontend and API end up on different origins, `CORS_ORIGINS` must list the frontend origin, and because the session cookies are `SameSite=Lax` the two must share a registrable domain (two subdomains of a public-suffix host such as a PaaS default domain count as cross-site and **login will not work**). Keep the single-origin nginx proxy if at all possible.

```bash
# 0. Get the exact revision
git clone https://github.com/apuuuurv/PlaceMe.git placeme && cd placeme
git checkout mehul && git log --oneline -1          # must match the Phase 01 SHA you were given
P="-f docker-compose.yml -f docker-compose.prod.yml"

# 1. Secrets: create .env from the template and replace EVERY CHANGE_ME_* value (see §B)
cp .env.example .env && chmod 600 .env && $EDITOR .env
#    set COOKIE_SECURE=true and CORS_ORIGINS=https://<your-demo-host>
docker compose $P config --quiet                    # must succeed

# 2. Database only, then provision the three roles (idempotent; never prints passwords)
docker compose $P up -d postgres
PSQL_DOCKER_CONTAINER=placeme-postgres ./scripts/db/provision_roles.sh

# 3. One-shot migration as placeme_migrator -> SET ROLE placeme_owner (exits when done)
docker compose $P --profile tools run --rm migrate
docker compose $P --profile tools run --rm migrate alembic current   # expect 0005_default_acl_member_insert (head)

# 4. Demo accounts. The seed refuses APP_ENV=production (the overlay's value), so this
#    demo-only run overrides APP_ENV for the one-shot container. Enter DEMO_SEED_PASSWORD
#    interactively so it is not stored in shell history or shown on the command line.
read -rs DEMO_SEED_PASSWORD && export DEMO_SEED_PASSWORD
docker compose $P --profile tools run --rm -e APP_ENV=demo -e DEMO_SEED_PASSWORD migrate \
  python -m app.scripts.seed_demo
unset DEMO_SEED_PASSWORD

# 5. Start the API and the web front end
docker compose $P up -d --build backend frontend
docker compose $P ps                                 # all healthy; only frontend shows 0.0.0.0:80->80
```

Notes:
- Step 4 with the prod overlay is **UNVERIFIED** (the same seed command was verified with the dev configuration; the prod-overlay path was not executed, to avoid recreating the local dev containers). The seed is synthetic demo data only; `APP_ENV=demo` affects nothing else in this run.
- Never run `docker compose down -v` on the demo host unless you intend to destroy the database.
- Re-running the seed is safe (it skips existing accounts); `--reset-passwords` resets only the demo accounts to the current `DEMO_SEED_PASSWORD`.
- Updating to a later revision: `git pull`, `docker compose $P --profile tools run --rm migrate`, `docker compose $P up -d --build backend frontend`.

## D. Post-deployment smoke tests

Replace `$URL` with the HTTPS demo origin.

| # | Check | Expected |
|---|---|---|
| 1 | Open `$URL` in a browser | sign-in page loads over HTTPS with a valid certificate |
| 2 | `curl -s $URL/health/live` and `$URL/health/ready` | 200; ready reports database `ok` |
| 3 | `curl -s $URL/api/v1/tenants` | 200, lists `northbridge-tech` and `southgate-univ` (slug + name) — proves the frontend origin reaches the API |
| 4 | Sign in as `student@northbridge.demo` (college Northbridge) with the demo password | lands on `/student`; reload keeps the session; browser dev tools show the access/refresh cookies flagged `Secure` + `HttpOnly` (the `placeme_csrf` cookie is `Secure` but intentionally script-readable — double-submit CSRF) |
| 5 | Sign out, then reload | back to sign-in; `/api/v1/auth/me` → 401 |
| 6 | Sign in as `multirole@northbridge.demo` without choosing a role | role picker (`/select-role`) offers T&P Admin and Assessor; choosing one opens that workspace; the role switcher changes it |
| 7 | Student routes | as the student, `GET /api/v1/students/me` → 200 (own profile); as a non-student, the student workspace is refused (`/unauthorized`) |
| 8 | Cross-tenant | `student@southgate.demo` sees only Southgate data |
| 9 | Wrong password 3× | 401 each time, generic message (no account enumeration) |
| 10 | Database not exposed | from outside the host: `nc -vz <host> 5432` fails; `docker compose $P ps` shows no published port for postgres/backend |
| 11 | No placeholder credentials | `grep -c CHANGE_ME .env` → 0; the published old demo password `PlaceMeDemo!2026` is rejected (401) |
| 12 | `$URL/docs` | not reachable from outside (nginx only proxies `/api/` and `/health/`; SPA fallback page is fine) |

Demo accounts (all share `DEMO_SEED_PASSWORD`): `student@northbridge.demo`, `tnp@northbridge.demo`, `recruiter@northbridge.demo`, `assessor@northbridge.demo`, `admin@northbridge.demo` (university admin), `multirole@northbridge.demo` (T&P Admin + Assessor), `student@southgate.demo`.

## E. Known limitations (state these honestly if asked)

- **Demo candidate only.** Role workspaces are placeholders; no evidence/competency/skill-gap/placement/AI features exist yet (KI-07, KI-08).
- **KI-24 / KI-32 (conditional, P1):** RLS is not a boundary against arbitrary SQL as the shared runtime role `placeme_app`. *If* an attacker could run such SQL or compromise the API process, forged context would let them mint a refresh session for any user and take over that account (including a T&P Admin), and create users/student enrolments in other tenants. No SQL-injection surface was found in the inspected code. Fix (definer-only session creation) is tracked, not implemented.
- **KI-28 (conditional, P2):** under the same precondition, all user emails and Argon2id password hashes could be enumerated. Normal API/frontend responses never return hashes.
- **KI-30 / KI-13:** login throttling is in-process and keyed on the direct peer address. Behind nginx every visitor appears as the same peer, so **30 failed logins within 15 minutes from all visitors combined will block sign-in for everyone** (429) until the window expires — or restart the API (`docker compose $P restart backend`, which also resets the counters). No security headers (CSP/HSTS) are set by the application.
- **KI-27:** the audit log is append-only against the runtime role only; the database owner/superuser can alter it.
- **KI-18 / KI-22:** no refresh-token reuse detection; no onboarding — accounts come only from the demo seed.
- **KI-15:** no TLS, secret manager, image scanning or `.dockerignore` in the repository; the production overlay has not been run end to end.
- **CI:** GitHub Actions have not run for this revision (UNVERIFIED).
- **Sessions:** all refresh sessions on the original development database were revoked on 2026-12-06; existing local demo users must sign in again (a new deployment starts with an empty session table anyway).
