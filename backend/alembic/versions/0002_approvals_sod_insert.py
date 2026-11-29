"""approvals INSERT: separation of duties (not own idea)

Revision ID: 0002_approvals_sod
Revises: 0001_approvals_owner
Create Date: 2026-11-29

Even reviewer/admin cannot INSERT an approval row for an idea they own.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0002_approvals_sod"
down_revision: Union[str, None] = "0001_approvals_owner"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW = """
CREATE POLICY approvals_insert ON approvals FOR INSERT TO app_user
    WITH CHECK (
        current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
        AND decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        AND NOT EXISTS (
            SELECT 1 FROM ideas i
            WHERE i.id = approvals.idea_id
              AND i.owner_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );
"""

_OLD = """
CREATE POLICY approvals_insert ON approvals FOR INSERT TO app_user
    WITH CHECK (
        current_setting('app.current_user_role', true) IN ('reviewer', 'admin')
        AND decided_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
    );
"""


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS approvals_insert ON approvals")
    op.execute(_NEW)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS approvals_insert ON approvals")
    op.execute(_OLD)
