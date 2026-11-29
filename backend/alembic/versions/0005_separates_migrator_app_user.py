"""Separate migrator (owner) from app_user (runtime, no BYPASSRLS)

Revision ID: 0005_separates_migrator_app_user
Revises: 0004_rls_app_user_stage_runs
Create Date: 2026-11-29

On fresh volumes: roles come from init/01_*.sql; this revision
reassigns ownership if connected as bootstrap superuser, then
re-asserts app_user grants.

If already connected as migrator (roles pre-created), skips CREATE ROLE
and only ensures GRANTs / default privileges.
"""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "0005_separates_migrator_app_user"
down_revision: Union[str, None] = "0004_rls_app_user_stage_runs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_APP_TABLES = (
    "users",
    "ideas",
    "stage_runs",
    "approvals",
    "llm_calls",
    "audit_logs",
    "alembic_version",
)

_CHECKPOINT_TABLES = (
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
)


def _is_superuser() -> bool:
    row = op.get_bind().execute(
        text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
    ).scalar()
    return bool(row)


def upgrade() -> None:
    if _is_superuser():
        op.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'migrator') THEN
                    CREATE ROLE migrator WITH LOGIN PASSWORD 'migrator_secret'
                        NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
                ELSE
                    ALTER ROLE migrator WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
                        NOINHERIT BYPASSRLS;
                END IF;

                IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_user') THEN
                    CREATE ROLE app_user WITH LOGIN PASSWORD 'app_user_secret'
                        NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
                ELSE
                    ALTER ROLE app_user WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
                        NOINHERIT NOBYPASSRLS;
                END IF;
            END
            $$;
            """
        )
        op.execute("GRANT USAGE, CREATE ON SCHEMA public TO migrator")
        op.execute("GRANT USAGE ON SCHEMA public TO app_user")

        for table in _APP_TABLES:
            op.execute(
                f"""
                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1 FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public' AND c.relname = '{table}'
                    ) THEN
                        EXECUTE 'ALTER TABLE public.{table} OWNER TO migrator';
                    END IF;
                END
                $$;
                """
            )

        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_class WHERE relname = 'audit_log_seq') THEN
                    ALTER SEQUENCE public.audit_log_seq OWNER TO migrator;
                END IF;
            END
            $$;
            """
        )

        for fn in (
            "prevent_audit_modification()",
            "prevent_audit_truncate()",
            "compute_audit_hash()",
            "verify_audit_chain()",
        ):
            op.execute(
                f"""
                DO $$
                BEGIN
                    EXECUTE 'ALTER FUNCTION public.{fn} OWNER TO migrator';
                EXCEPTION WHEN undefined_function THEN
                    NULL;
                END
                $$;
                """
            )

        for table in _CHECKPOINT_TABLES:
            op.execute(
                f"""
                DO $$
                BEGIN
                    IF EXISTS (
                        SELECT 1 FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public' AND c.relname = '{table}'
                    ) THEN
                        EXECUTE 'ALTER TABLE public.{table} OWNER TO migrator';
                    END IF;
                END
                $$;
                """
            )

    # Grants — migrator or superuser can GRANT on owned tables
    for table in _CHECKPOINT_TABLES:
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relname = '{table}'
                ) THEN
                    EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table} TO app_user';
                END IF;
            END
            $$;
            """
        )

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON users, ideas, stage_runs, approvals TO app_user")
    op.execute("GRANT SELECT, INSERT ON audit_logs TO app_user")
    op.execute("GRANT SELECT, INSERT, UPDATE ON stage_runs TO app_user")
    # runtime LLM cost logging uses AsyncSessionLocal (app_user)
    op.execute("GRANT SELECT, INSERT ON llm_calls TO app_user")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user")
    op.execute("REVOKE TRUNCATE ON audit_logs FROM app_user")
    op.execute("REVOKE UPDATE, DELETE ON audit_logs FROM app_user")

    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user
        """
    )
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA public
            GRANT USAGE, SELECT ON SEQUENCES TO app_user
        """
    )


def downgrade() -> None:
    pass
