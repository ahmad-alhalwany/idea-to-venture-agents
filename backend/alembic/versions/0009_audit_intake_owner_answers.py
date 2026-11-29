"""Allow audit event_type intake_owner_answers.

Revision ID: 0009_audit_intake_owner_answers
Revises: 0008_pipeline_security_definer
Create Date: 2026-11-29

Why:
  Owner clarification answers must leave an immutable audit trail (IDs only).
  The original CHECK on audit_logs.event_type did not include this event.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0009_audit_intake_owner_answers"
down_revision: Union[str, None] = "0008_pipeline_security_definer"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ALLOWED = (
    "idea_submitted",
    "stage_started",
    "stage_completed",
    "stage_failed",
    "approval_requested",
    "approval_decided",
    "idea_rejected",
    "idea_venture_ready",
    "user_login",
    "permission_denied",
    "intake_owner_answers",
)

_ALLOWED_DOWN = _ALLOWED[:-1]


def upgrade() -> None:
    values = ", ".join(f"'{v}'" for v in _ALLOWED)
    op.execute("ALTER TABLE audit_logs DROP CONSTRAINT IF EXISTS audit_logs_event_type_check")
    op.execute(
        f"ALTER TABLE audit_logs ADD CONSTRAINT audit_logs_event_type_check "
        f"CHECK (event_type IN ({values}))"
    )


def downgrade() -> None:
    values = ", ".join(f"'{v}'" for v in _ALLOWED_DOWN)
    op.execute("ALTER TABLE audit_logs DROP CONSTRAINT IF EXISTS audit_logs_event_type_check")
    op.execute(
        f"ALTER TABLE audit_logs ADD CONSTRAINT audit_logs_event_type_check "
        f"CHECK (event_type IN ({values}))"
    )
