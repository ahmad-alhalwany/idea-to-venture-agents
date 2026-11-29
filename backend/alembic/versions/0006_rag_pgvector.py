"""RAG: ideas.embedding + kb_chunks + HNSW indexes

Revision ID: 0006_rag_pgvector
Revises: 0005_separates_migrator_app_user
Create Date: 2026-11-29
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0006_rag_pgvector"
down_revision: Union[str, None] = "0005_separates_migrator_app_user"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.execute(
        """
        ALTER TABLE ideas
        ADD COLUMN IF NOT EXISTS embedding vector(768)
        """
    )
    # HNSW for cosine distance (<=>)
    op.execute("DROP INDEX IF EXISTS ix_ideas_embedding_hnsw")
    op.execute(
        """
        CREATE INDEX ix_ideas_embedding_hnsw
        ON ideas
        USING hnsw (embedding vector_cosine_ops)
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS kb_chunks (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            source      VARCHAR(255) NOT NULL,
            chunk_index INTEGER NOT NULL DEFAULT 0,
            content     TEXT NOT NULL,
            embedding   vector(768),
            created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (source, chunk_index)
        )
        """
    )
    op.execute("DROP INDEX IF EXISTS ix_kb_chunks_embedding_hnsw")
    op.execute(
        """
        CREATE INDEX ix_kb_chunks_embedding_hnsw
        ON kb_chunks
        USING hnsw (embedding vector_cosine_ops)
        """
    )

    op.execute("ALTER TABLE kb_chunks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE kb_chunks FORCE ROW LEVEL SECURITY")

    # Company knowledge: any authenticated app_user may read; writers = migrator path
    op.execute("DROP POLICY IF EXISTS kb_chunks_select ON kb_chunks")
    op.execute(
        """
        CREATE POLICY kb_chunks_select ON kb_chunks
        FOR SELECT TO app_user
        USING (
            NULLIF(current_setting('app.current_user_id', true), '') IS NOT NULL
        )
        """
    )
    op.execute("DROP POLICY IF EXISTS kb_chunks_insert ON kb_chunks")
    op.execute(
        """
        CREATE POLICY kb_chunks_insert ON kb_chunks
        FOR INSERT TO app_user
        WITH CHECK (
            current_setting('app.current_user_role', true) IN ('admin', 'reviewer')
        )
        """
    )

    op.execute("GRANT SELECT ON kb_chunks TO app_user")
    op.execute("GRANT INSERT, UPDATE, DELETE ON kb_chunks TO app_user")
    op.execute("ALTER TABLE kb_chunks OWNER TO migrator")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON kb_chunks TO app_user")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_kb_chunks_embedding_hnsw")
    op.execute("DROP TABLE IF EXISTS kb_chunks CASCADE")
    op.execute("DROP INDEX IF EXISTS ix_ideas_embedding_hnsw")
    op.execute("ALTER TABLE ideas DROP COLUMN IF EXISTS embedding")
