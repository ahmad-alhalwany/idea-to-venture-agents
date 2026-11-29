"""
Retrieval eval — hit rate@3 for deliberately near-duplicate ideas.
Uses mock embeddings (deterministic) so CI stays $0 / offline.
"""

from __future__ import annotations

import uuid

import pytest

from app.rag.embeddings import mock_embed


pytestmark = pytest.mark.eval


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


# Fixtures: three clusters of near-duplicates + distractors
RETRIEVAL_FIXTURES = [
    {
        "query": {
            "id": "q-solar",
            "title": "Solar panel cleaning drone",
            "description": "Autonomous drone cleans utility-scale solar farms using water and brushes.",
        },
        "corpus": [
            {
                "id": "solar-dup-1",
                "title": "Solar farm cleaning drone",
                "description": "Autonomous drone cleans utility-scale solar farms using water and brushes.",
            },
            {
                "id": "solar-dup-2",
                "title": "Drone for solar panel cleaning",
                "description": "A drone that cleans solar panels on utility-scale farms with brushes and water.",
            },
            {
                "id": "solar-dup-3",
                "title": "Robotic solar cleaner airborne",
                "description": "Airborne robot cleans large solar farms automatically with water spray.",
            },
            {
                "id": "noise-hr",
                "title": "HR chatbot for onboarding",
                "description": "Internal chatbot answers employee onboarding questions in German.",
            },
            {
                "id": "noise-fleet",
                "title": "Fleet fuel optimizer",
                "description": "ML model reduces diesel consumption for delivery vans.",
            },
        ],
        "relevant_ids": {"solar-dup-1", "solar-dup-2", "solar-dup-3"},
    },
    {
        "query": {
            "id": "q-invoice",
            "title": "Invoice OCR automation",
            "description": "Extract line items from supplier PDFs into SAP using OCR and validation rules.",
        },
        "corpus": [
            {
                "id": "inv-1",
                "title": "Supplier invoice OCR to SAP",
                "description": "Extract line items from supplier PDFs into SAP using OCR and validation rules.",
            },
            {
                "id": "inv-2",
                "title": "PDF invoice capture for ERP",
                "description": "OCR pipeline reads supplier invoice PDFs and posts validated lines into SAP.",
            },
            {
                "id": "inv-3",
                "title": "Accounts payable document AI",
                "description": "AI extracts invoice fields from PDFs for accounts payable in SAP.",
            },
            {
                "id": "noise-cafeteria",
                "title": "Cafeteria menu app",
                "description": "Mobile app shows daily canteen menus across campuses.",
            },
        ],
        "relevant_ids": {"inv-1", "inv-2", "inv-3"},
    },
]


def hit_rate_at_k(fixtures: list[dict], k: int = 3) -> float:
    hits = 0
    for case in fixtures:
        q = case["query"]
        q_emb = mock_embed(f"{q['title']}\n\n{q['description']}")
        scored = []
        for doc in case["corpus"]:
            d_emb = mock_embed(f"{doc['title']}\n\n{doc['description']}")
            scored.append((doc["id"], _cosine(q_emb, d_emb)))
        scored.sort(key=lambda x: x[1], reverse=True)
        top = {doc_id for doc_id, _ in scored[:k]}
        if top & case["relevant_ids"]:
            hits += 1
    return hits / len(fixtures)


def test_retrieval_hit_rate_at_3():
    rate = hit_rate_at_k(RETRIEVAL_FIXTURES, k=3)
    assert rate >= 1.0, f"hit_rate@3={rate} expected 1.0 on duplicate fixtures"


def test_retrieval_schema_fixture_ids_unique():
    for case in RETRIEVAL_FIXTURES:
        ids = [case["query"]["id"]] + [d["id"] for d in case["corpus"]]
        assert len(ids) == len(set(ids))
