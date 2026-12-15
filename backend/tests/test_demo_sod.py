"""Demo SoD relax for guests on own non-example ideas."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.deps import assert_not_idea_owner


def test_guest_may_decide_on_own_idea():
    uid = uuid.uuid4()
    idea = SimpleNamespace(owner_id=uid, is_example=False)
    user = SimpleNamespace(id=uid, is_guest=True, role="owner")
    assert_not_idea_owner(idea, user)  # no raise


def test_guest_cannot_decide_on_example():
    uid = uuid.uuid4()
    idea = SimpleNamespace(owner_id=uid, is_example=True)
    user = SimpleNamespace(id=uid, is_guest=True, role="owner")
    with pytest.raises(HTTPException) as exc:
        assert_not_idea_owner(idea, user)
    assert exc.value.status_code == 403


def test_owner_non_guest_still_blocked():
    uid = uuid.uuid4()
    idea = SimpleNamespace(owner_id=uid, is_example=False)
    user = SimpleNamespace(id=uid, is_guest=False, role="owner")
    with pytest.raises(HTTPException) as exc:
        assert_not_idea_owner(idea, user)
    assert "Separation of duties" in exc.value.detail
