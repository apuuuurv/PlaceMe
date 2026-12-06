-- PlaceME database role provisioning (Phase 01, ADR-0006).
--
-- Run as the database administrator (the superuser created by the postgres image),
-- BEFORE running Alembic migrations as placeme_migrator. Safe to re-run.
--
-- Passwords are read from environment variables (psql \getenv) and are never echoed:
--   PLACEME_APP_PASSWORD       runtime role (placeme_app)
--   PLACEME_MIGRATOR_PASSWORD  migration role (placeme_migrator)
--
-- Use scripts/db/provision_roles.sh rather than invoking this file directly.

\set ON_ERROR_STOP on
\getenv placeme_app_password PLACEME_APP_PASSWORD
\getenv placeme_migrator_password PLACEME_MIGRATOR_PASSWORD

\if :{?placeme_app_password}
\else
DO $$ BEGIN RAISE EXCEPTION 'PLACEME_APP_PASSWORD is not set'; END $$;
\endif
\if :{?placeme_migrator_password}
\else
DO $$ BEGIN RAISE EXCEPTION 'PLACEME_MIGRATOR_PASSWORD is not set'; END $$;
\endif

BEGIN;

-- 1. Roles ------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'placeme_owner') THEN
        CREATE ROLE placeme_owner NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'placeme_migrator') THEN
        CREATE ROLE placeme_migrator LOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'placeme_app') THEN
        CREATE ROLE placeme_app LOGIN;
    END IF;
END
$$;

-- Attributes are (re)asserted on every run so drift is corrected.
ALTER ROLE placeme_owner NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT;
ALTER ROLE placeme_migrator LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT;
ALTER ROLE placeme_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT;

ALTER ROLE placeme_migrator PASSWORD :'placeme_migrator_password';
ALTER ROLE placeme_app PASSWORD :'placeme_app_password';

-- 2. Memberships --------------------------------------------------------------
-- The migrator may SET ROLE placeme_owner but does not inherit its privileges.
GRANT placeme_owner TO placeme_migrator WITH INHERIT FALSE, SET TRUE;

-- The runtime role must not be a member of any other application role.
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT g.rolname AS granted
        FROM pg_auth_members m
        JOIN pg_roles g ON g.oid = m.roleid
        JOIN pg_roles u ON u.oid = m.member
        WHERE u.rolname = 'placeme_app'
    LOOP
        EXECUTE format('REVOKE %I FROM placeme_app', r.granted);
    END LOOP;
END
$$;

-- 3. Database and schema privileges -------------------------------------------
DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO placeme_app, placeme_migrator', current_database());
END
$$;

GRANT USAGE, CREATE ON SCHEMA public TO placeme_owner;
GRANT USAGE ON SCHEMA public TO placeme_app;
REVOKE CREATE ON SCHEMA public FROM placeme_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- 4. Transfer ownership of existing application objects to placeme_owner -------
-- Only objects in schema public owned by the administrator running this script
-- (e.g. tables created by earlier migrations run as the superuser) are moved.
DO $$
DECLARE
    obj record;
BEGIN
    FOR obj IN
        SELECT c.relname, c.relkind
        FROM pg_class c
        WHERE c.relnamespace = 'public'::regnamespace
          AND c.relkind IN ('r', 'p', 'S', 'v', 'm')
          AND pg_get_userbyid(c.relowner) = current_user
    LOOP
        IF obj.relkind = 'S' THEN
            EXECUTE format('ALTER SEQUENCE public.%I OWNER TO placeme_owner', obj.relname);
        ELSIF obj.relkind = 'v' THEN
            EXECUTE format('ALTER VIEW public.%I OWNER TO placeme_owner', obj.relname);
        ELSIF obj.relkind = 'm' THEN
            EXECUTE format('ALTER MATERIALIZED VIEW public.%I OWNER TO placeme_owner', obj.relname);
        ELSE
            EXECUTE format('ALTER TABLE public.%I OWNER TO placeme_owner', obj.relname);
        END IF;
    END LOOP;

    FOR obj IN
        SELECT p.oid::regprocedure AS signature
        FROM pg_proc p
        WHERE p.pronamespace = 'public'::regnamespace
          AND pg_get_userbyid(p.proowner) = current_user
    LOOP
        EXECUTE format('ALTER ROUTINE %s OWNER TO placeme_owner', obj.signature);
    END LOOP;
END
$$;

COMMIT;

-- 5. Report (attributes only; no secrets) --------------------------------------
SELECT rolname, rolsuper, rolbypassrls, rolcanlogin, rolinherit, rolcreaterole, rolcreatedb
FROM pg_roles
WHERE rolname IN ('placeme_owner', 'placeme_migrator', 'placeme_app')
ORDER BY rolname;
