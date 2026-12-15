"""Public demo: guests, example ideas, evidence, guardrail_events

Revision ID: 0013_public_demo
Revises: 0012_intake_owner_answers
Create Date: 2026-12-14
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0013_public_demo"
down_revision: Union[str, None] = "0012_intake_owner_answers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN IF NOT EXISTS is_guest BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ NULL
        """
    )
    op.execute(
        """
        ALTER TABLE ideas
            ADD COLUMN IF NOT EXISTS is_example BOOLEAN NOT NULL DEFAULT false
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_ideas_is_example ON ideas (is_example)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_users_is_guest ON users (is_guest)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_users_expires_at ON users (expires_at)")

    # Example ideas readable by any authenticated app_user
    op.execute("DROP POLICY IF EXISTS ideas_select ON ideas")
    op.execute(
        """
        CREATE POLICY ideas_select ON ideas FOR SELECT TO app_user
        USING (
            owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
            OR is_example = true
        )
        """
    )

    op.execute("DROP POLICY IF EXISTS stage_runs_select ON stage_runs")
    op.execute(
        """
        CREATE POLICY stage_runs_select ON stage_runs FOR SELECT TO app_user
        USING (
            EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = stage_runs.idea_id
                AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                    OR i.is_example = true
                )
            )
        )
        """
    )

    op.execute("DROP POLICY IF EXISTS approvals_select ON approvals")
    op.execute(
        """
        CREATE POLICY approvals_select ON approvals FOR SELECT TO app_user
        USING (
            current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
            OR decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            OR EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = approvals.idea_id
                  AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR i.is_example = true
                  )
            )
        )
        """
    )

    # Guest SoD relax: guest may insert approval on own non-example idea
    op.execute("DROP POLICY IF EXISTS approvals_insert ON approvals")
    op.execute(
        """
        CREATE POLICY approvals_insert ON approvals FOR INSERT TO app_user
        WITH CHECK (
            (
                current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                AND decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                AND NOT EXISTS (
                    SELECT 1 FROM ideas i
                    WHERE i.id = approvals.idea_id
                      AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                )
            )
            OR (
                COALESCE(current_setting('app.is_guest', true), 'false') = 'true'
                AND decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                AND EXISTS (
                    SELECT 1 FROM ideas i
                    WHERE i.id = approvals.idea_id
                      AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                      AND COALESCE(i.is_example, false) = false
                )
            )
        )
        """
    )

    # Audit: idea owner (incl. guest) or admin may SELECT rows for their idea_id
    op.execute("DROP POLICY IF EXISTS audit_select ON audit_logs")
    op.execute(
        """
        CREATE POLICY audit_select ON audit_logs FOR SELECT TO app_user
        USING (
            current_setting('app.current_user_role', true) = 'admin'
            OR EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = audit_logs.idea_id
                  AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR i.is_example = true
                  )
            )
        )
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS evidence_claims (
            id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            idea_id       UUID NOT NULL REFERENCES ideas(id) ON DELETE CASCADE,
            stage         VARCHAR(50) NOT NULL,
            claim         TEXT NOT NULL,
            source_url    TEXT NULL,
            retrieved_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            confidence    NUMERIC(4, 3) NOT NULL DEFAULT 0.5,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_evidence_claims_idea ON evidence_claims (idea_id)"
    )
    op.execute("ALTER TABLE evidence_claims ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE evidence_claims FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS evidence_claims_select ON evidence_claims")
    op.execute(
        """
        CREATE POLICY evidence_claims_select ON evidence_claims FOR SELECT TO app_user
        USING (
            EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = evidence_claims.idea_id
                AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                    OR i.is_example = true
                )
            )
        )
        """
    )
    op.execute("DROP POLICY IF EXISTS evidence_claims_insert ON evidence_claims")
    op.execute(
        """
        CREATE POLICY evidence_claims_insert ON evidence_claims FOR INSERT TO app_user
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = evidence_claims.idea_id
                AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                )
            )
        )
        """
    )
    op.execute(
        "GRANT SELECT, INSERT ON evidence_claims TO app_user"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS guardrail_events (
            id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            idea_id       UUID NULL REFERENCES ideas(id) ON DELETE SET NULL,
            stage_run_id  UUID NULL,
            checkpoint    VARCHAR(50) NOT NULL,
            decision      VARCHAR(20) NOT NULL,
            categories    JSONB NOT NULL DEFAULT '[]'::jsonb,
            score         NUMERIC(6, 4) NULL,
            latency_ms    INTEGER NOT NULL DEFAULT 0,
            text_hash     VARCHAR(64) NOT NULL,
            false_positive BOOLEAN NOT NULL DEFAULT false,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_guardrail_events_idea ON guardrail_events (idea_id)"
    )
    op.execute("ALTER TABLE guardrail_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE guardrail_events FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS guardrail_events_select ON guardrail_events")
    op.execute(
        """
        CREATE POLICY guardrail_events_select ON guardrail_events FOR SELECT TO app_user
        USING (
            idea_id IS NULL
            OR EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = guardrail_events.idea_id
                AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                    OR i.is_example = true
                )
            )
        )
        """
    )
    op.execute("DROP POLICY IF EXISTS guardrail_events_insert ON guardrail_events")
    op.execute(
        """
        CREATE POLICY guardrail_events_insert ON guardrail_events FOR INSERT TO app_user
        WITH CHECK (true)
        """
    )
    op.execute("DROP POLICY IF EXISTS guardrail_events_update ON guardrail_events")
    op.execute(
        """
        CREATE POLICY guardrail_events_update ON guardrail_events FOR UPDATE TO app_user
        USING (
            EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = guardrail_events.idea_id
                AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        )
        """
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON guardrail_events TO app_user"
    )

    # llm_calls readable via stage_run → idea (example or owner)
    op.execute("DROP POLICY IF EXISTS llm_calls_select ON llm_calls")
    op.execute(
        """
        CREATE POLICY llm_calls_select ON llm_calls FOR SELECT TO app_user
        USING (
            stage_run_id IS NULL
            OR EXISTS (
                SELECT 1 FROM stage_runs sr
                JOIN ideas i ON i.id = sr.idea_id
                WHERE sr.id = llm_calls.stage_run_id
                AND (
                    i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                    OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
                    OR i.is_example = true
                )
            )
        )
        """
    )
    op.execute("GRANT SELECT ON llm_calls TO app_user")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS llm_calls_select ON llm_calls")
    op.execute("DROP POLICY IF EXISTS guardrail_events_update ON guardrail_events")
    op.execute("DROP POLICY IF EXISTS guardrail_events_insert ON guardrail_events")
    op.execute("DROP POLICY IF EXISTS guardrail_events_select ON guardrail_events")
    op.execute("DROP TABLE IF EXISTS guardrail_events")
    op.execute("DROP POLICY IF EXISTS evidence_claims_insert ON evidence_claims")
    op.execute("DROP POLICY IF EXISTS evidence_claims_select ON evidence_claims")
    op.execute("DROP TABLE IF EXISTS evidence_claims")

    op.execute("DROP POLICY IF EXISTS audit_select ON audit_logs")
    op.execute(
        """
        CREATE POLICY audit_select ON audit_logs FOR SELECT TO app_user
        USING (current_setting('app.current_user_role', true) = 'admin')
        """
    )
    op.execute("DROP POLICY IF EXISTS approvals_insert ON approvals")
    op.execute(
        """
        CREATE POLICY approvals_insert ON approvals FOR INSERT TO app_user
        WITH CHECK (
            current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
            AND decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            AND NOT EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = approvals.idea_id
                  AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        )
        """
    )
    op.execute("DROP POLICY IF EXISTS approvals_select ON approvals")
    op.execute(
        """
        CREATE POLICY approvals_select ON approvals FOR SELECT TO app_user
        USING (
            current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
            OR decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            OR EXISTS (
                SELECT 1 FROM ideas i
                WHERE i.id = approvals.idea_id
                  AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
        )
        """
    )
    op.execute("DROP POLICY IF EXISTS stage_runs_select ON stage_runs")
    op.execute(
        """
        CREATE POLICY stage_runs_select ON stage_runs FOR SELECT TO app_user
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
        """
    )
    op.execute("DROP POLICY IF EXISTS ideas_select ON ideas")
    op.execute(
        """
        CREATE POLICY ideas_select ON ideas FOR SELECT TO app_user
        USING (
            owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            OR current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
        )
        """
    )
    op.execute("ALTER TABLE ideas DROP COLUMN IF EXISTS is_example")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS expires_at")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS is_guest")
