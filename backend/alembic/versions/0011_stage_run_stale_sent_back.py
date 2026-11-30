"""Allow stage_runs status: sent_back + stale

Revision ID: 0011_stage_run_stale_sent_back
Revises: 0010_llm_calls_finish_reason
Create Date: 2026-11-30

Why:
  Critic send-back sets status=sent_back on the critic StageRun.
  Downstream StageRuns become status=stale until the pipeline re-runs them.
  Also extend approvals.decision CHECK for send_back if present.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0011_stage_run_stale_sent_back"
down_revision: Union[str, None] = "0010_llm_calls_finish_reason"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE stage_runs DROP CONSTRAINT IF EXISTS stage_runs_status_check")
    op.execute(
        """
        ALTER TABLE stage_runs
        ADD CONSTRAINT stage_runs_status_check
        CHECK (status IN (
            'running','deciding','done','approved','rejected','edited',
            'failed','sent_back','stale'
        ))
        """
    )
    # approvals.decision — send_back (idempotent if already open)
    op.execute("ALTER TABLE approvals DROP CONSTRAINT IF EXISTS approvals_decision_check")
    op.execute(
        """
        ALTER TABLE approvals
        ADD CONSTRAINT approvals_decision_check
        CHECK (decision IN ('approved','rejected','edited','send_back'))
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE approvals DROP CONSTRAINT IF EXISTS approvals_decision_check")
    op.execute(
        """
        ALTER TABLE approvals
        ADD CONSTRAINT approvals_decision_check
        CHECK (decision IN ('approved','rejected','edited'))
        """
    )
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
