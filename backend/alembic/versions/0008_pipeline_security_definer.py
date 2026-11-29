"""Pipeline writes via SECURITY DEFINER; revoke ideas UPDATE from app_user.

Revision ID: 0008_pipeline_security_definer
Revises: 0007_embedding_model
Create Date: 2026-11-29

Why:
  ideas has SELECT+INSERT RLS policies only — no UPDATE. After app_user lost
  BYPASSRLS, owner Start Intake failed updating langgraph_thread_id
  (0 rows matched). Giving owners UPDATE would let them skip gates.
  SECURITY DEFINER functions (owned by migrator) enforce who may bind a
  thread / advance stage / set embeddings.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0008_pipeline_security_definer"
down_revision: Union[str, None] = "0007_embedding_model"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── bind LangGraph thread (owner of idea OR reviewer/admin) ──
    op.execute(
        """
        CREATE OR REPLACE FUNCTION pipeline_bind_thread(
            p_idea_id   uuid,
            p_thread_id text,
            p_actor_id  uuid,
            p_actor_role text
        ) RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public
        AS $$
        DECLARE
            v_owner uuid;
        BEGIN
            SELECT owner_id INTO v_owner FROM ideas WHERE id = p_idea_id;
            IF v_owner IS NULL THEN
                RAISE EXCEPTION 'idea not found';
            END IF;
            IF NOT (
                v_owner = p_actor_id
                OR p_actor_role IN ('reviewer', 'admin')
            ) THEN
                RAISE EXCEPTION 'not allowed to bind thread on this idea';
            END IF;
            UPDATE ideas
            SET langgraph_thread_id = p_thread_id,
                updated_at = now()
            WHERE id = p_idea_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'pipeline_bind_thread matched 0 rows';
            END IF;
        END;
        $$;
        """
    )

    # ── advance / set stage (reviewer/admin only; optimistic from_stage) ──
    op.execute(
        """
        CREATE OR REPLACE FUNCTION pipeline_advance_stage(
            p_idea_id    uuid,
            p_from_stage text,
            p_to_stage   text,
            p_actor_id   uuid,
            p_actor_role text
        ) RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public
        AS $$
        BEGIN
            IF p_actor_role NOT IN ('reviewer', 'admin') THEN
                RAISE EXCEPTION 'only reviewer/admin can advance pipeline stage';
            END IF;
            IF p_to_stage NOT IN (
                'intake', 'evaluation', 'market_analysis', 'business_case',
                'critic', 'venture_ready', 'rejected'
            ) THEN
                RAISE EXCEPTION 'invalid target stage: %', p_to_stage;
            END IF;
            UPDATE ideas
            SET current_stage = p_to_stage,
                updated_at = now()
            WHERE id = p_idea_id
              AND current_stage = p_from_stage;
            IF NOT FOUND THEN
                RAISE EXCEPTION
                    'pipeline_advance_stage matched 0 rows (idea=% from=%)',
                    p_idea_id, p_from_stage;
            END IF;
        END;
        $$;
        """
    )

    # ── store embedding after create (idea owner only) ──
    op.execute(
        """
        CREATE OR REPLACE FUNCTION pipeline_set_embedding(
            p_idea_id   uuid,
            p_embedding vector(768),
            p_model     text,
            p_actor_id  uuid,
            p_actor_role text
        ) RETURNS void
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public
        AS $$
        DECLARE
            v_owner uuid;
        BEGIN
            SELECT owner_id INTO v_owner FROM ideas WHERE id = p_idea_id;
            IF v_owner IS NULL THEN
                RAISE EXCEPTION 'idea not found';
            END IF;
            IF v_owner IS DISTINCT FROM p_actor_id
               AND p_actor_role NOT IN ('admin') THEN
                RAISE EXCEPTION 'not allowed to set embedding on this idea';
            END IF;
            UPDATE ideas
            SET embedding = p_embedding,
                embedding_model = p_model,
                updated_at = now()
            WHERE id = p_idea_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'pipeline_set_embedding matched 0 rows';
            END IF;
        END;
        $$;
        """
    )

    op.execute("ALTER FUNCTION pipeline_bind_thread(uuid, text, uuid, text) OWNER TO migrator")
    op.execute(
        "ALTER FUNCTION pipeline_advance_stage(uuid, text, text, uuid, text) OWNER TO migrator"
    )
    op.execute(
        "ALTER FUNCTION pipeline_set_embedding(uuid, vector, text, uuid, text) OWNER TO migrator"
    )

    op.execute("GRANT EXECUTE ON FUNCTION pipeline_bind_thread(uuid, text, uuid, text) TO app_user")
    op.execute(
        "GRANT EXECUTE ON FUNCTION pipeline_advance_stage(uuid, text, text, uuid, text) TO app_user"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION pipeline_set_embedding(uuid, vector, text, uuid, text) TO app_user"
    )

    # Table privilege: app_user must not UPDATE ideas directly (RLS alone is not enough)
    op.execute("REVOKE UPDATE ON ideas FROM app_user")


def downgrade() -> None:
    op.execute("GRANT UPDATE ON ideas TO app_user")
    op.execute(
        "DROP FUNCTION IF EXISTS pipeline_set_embedding(uuid, vector, text, uuid, text)"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS pipeline_advance_stage(uuid, text, text, uuid, text)"
    )
    op.execute("DROP FUNCTION IF EXISTS pipeline_bind_thread(uuid, text, uuid, text)")
