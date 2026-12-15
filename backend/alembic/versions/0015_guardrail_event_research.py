"""Guardrail events: language, tau, variant, mode — still no raw text

Revision ID: 0015_guardrail_event_research
Revises: 0014_audit_verify_definer
Create Date: 2026-12-15
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0015_guardrail_event_research"
down_revision: Union[str, None] = "0014_audit_verify_definer"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE guardrail_events
            ADD COLUMN IF NOT EXISTS language VARCHAR(10) NOT NULL DEFAULT 'en',
            ADD COLUMN IF NOT EXISTS tau NUMERIC(8, 5) NULL,
            ADD COLUMN IF NOT EXISTS model_variant VARCHAR(64) NULL,
            ADD COLUMN IF NOT EXISTS mode VARCHAR(16) NOT NULL DEFAULT 'remote'
        """
    )
    op.execute(
        """
        ALTER TABLE guardrail_events
            ADD CONSTRAINT guardrail_events_language_check
            CHECK (language IN ('en', 'de', 'ar', 'mixed'))
            NOT VALID
        """
    )
    op.execute(
        "ALTER TABLE guardrail_events VALIDATE CONSTRAINT guardrail_events_language_check"
    )
    op.execute(
        """
        ALTER TABLE guardrail_events
            ADD CONSTRAINT guardrail_events_mode_check
            CHECK (mode IN ('mock', 'remote'))
            NOT VALID
        """
    )
    op.execute(
        "ALTER TABLE guardrail_events VALIDATE CONSTRAINT guardrail_events_mode_check"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE guardrail_events DROP CONSTRAINT IF EXISTS guardrail_events_mode_check"
    )
    op.execute(
        "ALTER TABLE guardrail_events DROP CONSTRAINT IF EXISTS guardrail_events_language_check"
    )
    op.execute("ALTER TABLE guardrail_events DROP COLUMN IF EXISTS mode")
    op.execute("ALTER TABLE guardrail_events DROP COLUMN IF EXISTS model_variant")
    op.execute("ALTER TABLE guardrail_events DROP COLUMN IF EXISTS tau")
    op.execute("ALTER TABLE guardrail_events DROP COLUMN IF EXISTS language")
