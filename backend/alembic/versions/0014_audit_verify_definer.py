"""verify_audit_chain runs as table owner so RLS does not hide links

Revision ID: 0014_audit_verify_definer
Revises: 0013_public_demo
Create Date: 2026-12-15
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0014_audit_verify_definer"
down_revision: Union[str, None] = "0013_public_demo"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Owners may SELECT only their idea's audit rows. An invoker function then
    # walks a partial chain and reports a false break. Definer (migrator, table
    # owner) sees every row. The endpoint still returns only ok / sequence.
    # asyncpg cannot prepare multiple commands in one statement.
    # The function may be owned by the Docker bootstrap role. Migrator still
    # reads the full chain via its own session when it cannot reassign ownership.
    op.execute(
        """
        DO $$
        BEGIN
            EXECUTE 'ALTER FUNCTION public.verify_audit_chain() OWNER TO migrator';
        EXCEPTION
            WHEN insufficient_privilege THEN
                RAISE NOTICE 'verify_audit_chain owner unchanged';
        END $$;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            EXECUTE 'ALTER FUNCTION public.verify_audit_chain() SECURITY DEFINER';
            EXECUTE 'ALTER FUNCTION public.verify_audit_chain() SET search_path = public';
        EXCEPTION
            WHEN insufficient_privilege THEN
                RAISE NOTICE 'verify_audit_chain security mode unchanged';
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("ALTER FUNCTION public.verify_audit_chain() SECURITY INVOKER")
    op.execute("ALTER FUNCTION public.verify_audit_chain() RESET search_path")
