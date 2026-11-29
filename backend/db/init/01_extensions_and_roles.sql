-- ============================================================
-- Idea-to-Venture — Extensions & Database Roles ONLY
-- يُنفَّذ تلقائياً عند أول تشغيل للـ container (empty volume)
-- Schema/RLS/triggers → Alembic (not this folder)
-- ============================================================
-- Roles:
--   migrator  → owns tables; Alembic only (DATABASE_URL_MIGRATIONS)
--   app_user  → app runtime (DATABASE_URL); NOSUPERUSER / NOBYPASSRLS
-- Bootstrap POSTGRES_USER (e.g. appuser) remains for initdb only —
-- the application must NOT use it.
-- ============================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "vector";

-- migrator: table owner / DDL
-- BYPASSRLS فقط هنا: FORCE RLS يمنع حتى المالك بدونها؛ التطبيق لا يستخدم هذا الدور
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'migrator') THEN
        CREATE ROLE migrator WITH LOGIN PASSWORD 'migrator_secret'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
    ELSE
        ALTER ROLE migrator WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
    END IF;
END
$$;

-- app_user: application connection (never table owner)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_user') THEN
        CREATE ROLE app_user WITH LOGIN PASSWORD 'app_user_secret'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    ELSE
        ALTER ROLE app_user WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;

-- agent_role / readonly_role (optional narrower roles)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_role') THEN
        CREATE ROLE agent_role WITH LOGIN PASSWORD 'agent_role_secret'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'readonly_role') THEN
        CREATE ROLE readonly_role WITH LOGIN PASSWORD 'readonly_secret'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;

GRANT USAGE, CREATE ON SCHEMA public TO migrator;
GRANT USAGE ON SCHEMA public TO app_user, agent_role, readonly_role;

-- Future objects created by migrator: app_user gets DML, not ownership
ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO app_user;
