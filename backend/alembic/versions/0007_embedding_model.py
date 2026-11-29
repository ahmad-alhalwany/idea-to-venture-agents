"""Track embedding_model on ideas + kb_chunks (nomic vs mock).

Revision ID: 0007_embedding_model
Revises: 0006_rag_pgvector
Create Date: 2026-11-29
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0007_embedding_model"
down_revision: Union[str, None] = "0006_rag_pgvector"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE ideas
        ADD COLUMN IF NOT EXISTS embedding_model VARCHAR(64)
        """
    )
    op.execute(
        """
        ALTER TABLE kb_chunks
        ADD COLUMN IF NOT EXISTS embedding_model VARCHAR(64)
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE kb_chunks DROP COLUMN IF EXISTS embedding_model")
    op.execute("ALTER TABLE ideas DROP COLUMN IF EXISTS embedding_model")
