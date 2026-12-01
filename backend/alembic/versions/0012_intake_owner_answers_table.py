"""Owner clarification answers in their own append-only table

Revision ID: 0012_intake_owner_answers
Revises: 0011_stage_run_stale_sent_back
Create Date: 2026-12-01

Why:
  owner_answers / clarification_round lived inside stage_runs.agent_output,
  which every decide/re-run overwrites — approving Intake silently wiped them,
  so no downstream agent saw the owner's answers or price.
  One row per round, INSERT-only for app_user: nothing can overwrite them.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0012_intake_owner_answers"
down_revision: Union[str, None] = "0011_stage_run_stale_sent_back"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE intake_owner_answers (
            id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            idea_id      UUID NOT NULL REFERENCES ideas(id) ON DELETE CASCADE,
            round        SMALLINT NOT NULL CHECK (round >= 1),
            answers      TEXT NOT NULL,
            answered_by  UUID REFERENCES users(id),
            created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (idea_id, round)
        )
        """
    )
    # Backfill (before RLS): latest merged answers per idea, from the old JSON field
    op.execute(
        """
        INSERT INTO intake_owner_answers (idea_id, round, answers)
        SELECT DISTINCT ON (idea_id)
               idea_id,
               GREATEST(COALESCE((agent_output->>'clarification_round')::int, 1), 1),
               agent_output->>'owner_answers'
        FROM stage_runs
        WHERE stage = 'intake'
          AND COALESCE(agent_output->>'owner_answers', '') <> ''
        ORDER BY idea_id,
                 COALESCE((agent_output->>'clarification_round')::int, 0) DESC,
                 started_at DESC
        """
    )
    op.execute("ALTER TABLE intake_owner_answers ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE intake_owner_answers FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY intake_owner_answers_select ON intake_owner_answers
            FOR SELECT TO app_user
            USING (
                EXISTS (
                    SELECT 1 FROM ideas i
                    WHERE i.id = intake_owner_answers.idea_id
                    AND (
                        i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                        OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                    )
                )
            )
        """
    )
    # Only the idea owner can add answers, as themselves
    op.execute(
        """
        CREATE POLICY intake_owner_answers_insert ON intake_owner_answers
            FOR INSERT TO app_user
            WITH CHECK (
                answered_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                AND EXISTS (
                    SELECT 1 FROM ideas i
                    WHERE i.id = intake_owner_answers.idea_id
                    AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                )
            )
        """
    )
    # Default privileges grant UPDATE/DELETE on new tables — this one is append-only
    op.execute("REVOKE ALL ON intake_owner_answers FROM app_user")
    op.execute("GRANT SELECT, INSERT ON intake_owner_answers TO app_user")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS intake_owner_answers")
