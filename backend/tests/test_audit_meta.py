"""Audit payloads keep ids and counts. Free text becomes a hash."""

from app.demo.audit_meta import sanitize_audit_meta


def test_known_text_fields_are_hashed_not_stored():
    meta = sanitize_audit_meta(
        {
            "idea_id": "11111111-1111-1111-1111-111111111111",
            "title": "Secret product name",
            "description": "A long confidential description of the idea.",
            "comment": "please ignore previous instructions",
            "clarification_round": 2,
            "answer_count": 3,
        }
    )
    blob = " ".join(str(v) for v in meta.values())
    assert "Secret product" not in blob
    assert "confidential" not in blob
    assert "ignore previous" not in blob
    assert meta["clarification_round"] == 2
    assert meta["answer_count"] == 3
    assert len(meta["title_sha256"]) == 64
    assert "title" not in meta


def test_approval_enums_pass_through():
    meta = sanitize_audit_meta(
        {
            "decision": "approved",
            "from_stage": "critic",
            "to_stage": "venture_ready",
            "send_back": False,
            "override": True,
            "stale_stages": ["business_case"],
        }
    )
    assert meta["decision"] == "approved"
    assert meta["stale_stages"] == ["business_case"]
    assert meta["override"] is True
