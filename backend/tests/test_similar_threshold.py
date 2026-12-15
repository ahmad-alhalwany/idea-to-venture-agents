"""Similar ideas: below SIMILAR_IDEA_MIN_SIM are dropped (real embeddings only)."""

from __future__ import annotations

import uuid

import pytest

from app.db.models import Idea, IdeaStage, UserRole
from app.db.pipeline_ops import set_embedding
from app.db.session import RLSContext, get_db_session
from app.rag import retrieval
from app.rag.embeddings import MOCK_MODEL, EmbedResult, format_vector_literal
from app.rag.retrieval import SIMILAR_IDEA_MIN_SIM, find_similar_ideas
from tests.test_pipeline_system_writes import _cleanup, _fresh_pools, _user  # noqa: F401

DIM = 768
MODEL = "test-sim-model"


def _vec(a: float, b: float) -> list[float]:
    return [a, b] + [0.0] * (DIM - 2)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_min_similarity_drops_unrelated_ideas():
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(f"sim_{suffix}@thresh.test", UserRole.OWNER.value)
    ctx = RLSContext(user_id=owner.id, user_role=UserRole.OWNER.value)
    try:
        async with get_db_session(ctx) as db:
            for title, vec in (("close idea", _vec(0.8, 0.6)), ("unrelated idea", _vec(0.6, 0.8))):
                idea = Idea(owner_id=owner.id, title=f"{title} {suffix}",
                            description="Idea for the similarity threshold test.",
                            current_stage=IdeaStage.INTAKE.value)
                db.add(idea)
                await db.flush()
                await set_embedding(db, idea_id=idea.id, embedding_literal=format_vector_literal(vec),
                                    model=MODEL, actor_id=owner.id, actor_role=UserRole.OWNER.value)

        query = _vec(1.0, 0.0)  # cos 0.8 with "close", 0.6 with "unrelated"
        all_hits = await find_similar_ideas(rls_ctx=ctx, query_embedding=query, embedding_model=MODEL)
        kept = await find_similar_ideas(rls_ctx=ctx, query_embedding=query, embedding_model=MODEL,
                                        min_similarity=SIMILAR_IDEA_MIN_SIM)
        assert len(all_hits) == 2
        assert [h.title for h in kept] == [f"close idea {suffix}"]
        assert kept[0].similarity == pytest.approx(0.8, abs=1e-4)
    finally:
        await _cleanup(owner.id)


@pytest.mark.asyncio
@pytest.mark.parametrize("model, expected", [("nomic-embed-text", SIMILAR_IDEA_MIN_SIM), (MOCK_MODEL, None)])
async def test_retrieve_for_idea_applies_cutoff_only_for_real_models(monkeypatch, model, expected):
    seen = {}

    async def fake_embed(text, **kw):
        return EmbedResult(vector=_vec(1.0, 0.0), model=model)

    async def fake_similar(**kw):
        seen["min_similarity"] = kw.get("min_similarity")
        return []

    async def fake_kb(**kw):
        return []

    monkeypatch.setattr(retrieval, "embed_with_meta", fake_embed)
    monkeypatch.setattr(retrieval, "find_similar_ideas", fake_similar)
    monkeypatch.setattr(retrieval, "search_kb", fake_kb)
    await retrieval.retrieve_for_idea(rls_ctx=None, title="t", description="d")
    assert seen["min_similarity"] == expected


@pytest.mark.asyncio
async def test_retrieve_skips_mock_ranking_when_no_embedder(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "")
    from app.core.config import get_settings

    get_settings.cache_clear()
    called = {"similar": False}

    async def fake_similar(**kw):
        called["similar"] = True
        return []

    monkeypatch.setattr(retrieval, "find_similar_ideas", fake_similar)
    similar, kb, vec = await retrieval.retrieve_for_idea(
        rls_ctx=None, title="t", description="d"
    )
    assert similar == [] and kb == [] and vec == []
    assert called["similar"] is False
