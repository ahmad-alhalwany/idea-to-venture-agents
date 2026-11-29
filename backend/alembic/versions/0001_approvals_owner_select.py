"""approvals: owner can SELECT history on own ideas

Revision ID: 0001_approvals_owner
Revises: 0000_initial_schema
Create Date: 2026-11-29

Incremental policy tweak (kept for migration history).
Baseline schema now lives in 0000_initial_schema.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0001_approvals_owner"
down_revision: Union[str, None] = "0000_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_POLICY_SQL = """
CREATE POLICY approvals_select ON approvals FOR SELECT TO app_user
    USING (
        current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
        OR decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        OR EXISTS (
            SELECT 1 FROM ideas i
            WHERE i.id = approvals.idea_id
              AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );
"""

_OLD_POLICY_SQL = """
CREATE POLICY approvals_select ON approvals FOR SELECT TO app_user
    USING (
        current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
        OR decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
    );
"""


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS approvals_select ON approvals")
    op.execute(_POLICY_SQL)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS approvals_select ON approvals")
    op.execute(_OLD_POLICY_SQL)
