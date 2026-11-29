"""Add finish_reason to llm_calls.

Revision ID: 0010_llm_calls_finish_reason
Revises: 0009_audit_intake_owner_answers
Create Date: 2026-11-29

Why:
  Distinguish truncated completions (finish_reason=length) from schema
  mismatches when debugging Market / structured-output failures.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_llm_calls_finish_reason"
down_revision: Union[str, None] = "0009_audit_intake_owner_answers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "llm_calls",
        sa.Column("finish_reason", sa.String(length=50), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("llm_calls", "finish_reason")
