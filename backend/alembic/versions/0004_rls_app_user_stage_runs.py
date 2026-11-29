"""Allow app_user to write stage_runs under RLS (SET LOCAL ROLE)

Revision ID: 0004_rls_app_user_stage_runs
Revises: 0003_concurrent_approvals
Create Date: 2026-11-29
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0004_rls_app_user_stage_runs"
down_revision: Union[str, None] = "0003_concurrent_approvals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # get_db_session now SET LOCAL ROLE app_user — need write grants + policies
    op.execute("GRANT SELECT, INSERT, UPDATE ON stage_runs TO app_user")

    op.execute("DROP POLICY IF EXISTS stage_runs_insert_app ON stage_runs")
    op.execute(
        """
        CREATE POLICY stage_runs_insert_app ON stage_runs
        FOR INSERT TO app_user
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = stage_runs.idea_id
                  AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                  )
            )
        )
        """
    )

    op.execute("DROP POLICY IF EXISTS stage_runs_update_app ON stage_runs")
    op.execute(
        """
        CREATE POLICY stage_runs_update_app ON stage_runs
        FOR UPDATE TO app_user
        USING (
            EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = stage_runs.idea_id
                  AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                  )
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = stage_runs.idea_id
                  AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                  )
            )
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS stage_runs_update_app ON stage_runs")
    op.execute("DROP POLICY IF EXISTS stage_runs_insert_app ON stage_runs")
    op.execute("REVOKE INSERT, UPDATE ON stage_runs FROM app_user")
    # leave SELECT grant as in original bootstrap
