"""One decision per stage_run (UNIQUE + deciding status)

Revision ID: 0003_concurrent_approvals
Revises: 0002_approvals_sod
Create Date: 2026-11-29
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0003_concurrent_approvals"
down_revision: Union[str, None] = "0002_approvals_sod"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Allow transitional 'deciding' status while a reviewer holds the claim
    op.execute("ALTER TABLE stage_runs DROP CONSTRAINT IF EXISTS stage_runs_status_check")
    op.execute(
        """
        ALTER TABLE stage_runs
        ADD CONSTRAINT stage_runs_status_check
        CHECK (status IN (
            'running','deciding','done','approved','rejected','edited','failed'
        ))
        """
    )
    # Hard guarantee: at most one approval row per stage_run
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_approvals_stage_run_id
        ON approvals (stage_run_id)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_approvals_stage_run_id")
    op.execute("ALTER TABLE stage_runs DROP CONSTRAINT IF EXISTS stage_runs_status_check")
    op.execute(
        """
        ALTER TABLE stage_runs
        ADD CONSTRAINT stage_runs_status_check
        CHECK (status IN (
            'running','done','approved','rejected','edited','failed'
        ))
        """
    )
