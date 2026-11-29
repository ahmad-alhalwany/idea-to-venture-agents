DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'migrator') THEN
        CREATE ROLE migrator WITH LOGIN PASSWORD 'migrator_secret'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
    ELSE
        ALTER ROLE migrator WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_user') THEN
        CREATE ROLE app_user WITH LOGIN PASSWORD 'app_user_secret'
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    ELSE
        ALTER ROLE app_user WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
END
$$;

GRANT USAGE, CREATE ON SCHEMA public TO migrator;
GRANT USAGE ON SCHEMA public TO app_user;

ALTER TABLE IF EXISTS users OWNER TO migrator;
ALTER TABLE IF EXISTS ideas OWNER TO migrator;
ALTER TABLE IF EXISTS stage_runs OWNER TO migrator;
ALTER TABLE IF EXISTS approvals OWNER TO migrator;
ALTER TABLE IF EXISTS llm_calls OWNER TO migrator;
ALTER TABLE IF EXISTS audit_logs OWNER TO migrator;
ALTER TABLE IF EXISTS alembic_version OWNER TO migrator;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_class WHERE relname = 'audit_log_seq') THEN
        ALTER SEQUENCE audit_log_seq OWNER TO migrator;
    END IF;
END
$$;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname = 'checkpoints'
    ) THEN
        ALTER TABLE checkpoints OWNER TO migrator;
        ALTER TABLE checkpoint_blobs OWNER TO migrator;
        ALTER TABLE checkpoint_writes OWNER TO migrator;
        ALTER TABLE checkpoint_migrations OWNER TO migrator;
    END IF;
END
$$;

SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname IN ('app_user','migrator');
