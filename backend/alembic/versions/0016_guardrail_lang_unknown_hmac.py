"""Allow unknown language and record the text_hash scheme

Revision ID: 0016_guardrail_lang_unknown_hmac
Revises: 0015_guardrail_event_research
Create Date: 2026-12-15
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0016_guardrail_lang_unknown_hmac"
down_revision: Union[str, None] = "0015_guardrail_event_research"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE guardrail_events DROP CONSTRAINT IF EXISTS guardrail_events_language_check"
    )
    op.execute(
        """
        ALTER TABLE guardrail_events
            ADD CONSTRAINT guardrail_events_language_check
            CHECK (language IN ('en', 'de', 'ar', 'mixed', 'unknown'))
            NOT VALID
        """
    )
    op.execute(
        "ALTER TABLE guardrail_events VALIDATE CONSTRAINT guardrail_events_language_check"
    )
    op.execute(
        "ALTER TABLE guardrail_events ALTER COLUMN language SET DEFAULT 'unknown'"
    )
    # Existing rows keep plain SHA-256. New inserts from the app set hmac-sha256.
    op.execute(
        """
        ALTER TABLE guardrail_events
            ADD COLUMN IF NOT EXISTS text_hash_scheme VARCHAR(16) NOT NULL DEFAULT 'sha256'
        """
    )
    op.execute(
        """
        ALTER TABLE guardrail_events
            ALTER COLUMN text_hash_scheme SET DEFAULT 'hmac-sha256'
        """
    )
    op.execute(
        """
        ALTER TABLE guardrail_events
            ADD CONSTRAINT guardrail_events_hash_scheme_check
            CHECK (text_hash_scheme IN ('sha256', 'hmac-sha256'))
            NOT VALID
        """
    )
    op.execute(
        "ALTER TABLE guardrail_events VALIDATE CONSTRAINT guardrail_events_hash_scheme_check"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE guardrail_events DROP CONSTRAINT IF EXISTS guardrail_events_hash_scheme_check"
    )
    op.execute("ALTER TABLE guardrail_events DROP COLUMN IF EXISTS text_hash_scheme")
    op.execute(
        "ALTER TABLE guardrail_events DROP CONSTRAINT IF EXISTS guardrail_events_language_check"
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
    op.execute("ALTER TABLE guardrail_events ALTER COLUMN language SET DEFAULT 'en'")
