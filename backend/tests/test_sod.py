"""Unit tests for separation-of-duties helper (no DB)."""

import uuid

import pytest
from fastapi import HTTPException

from app.core.deps import assert_not_idea_owner
from app.db.models import Idea, User


def _user(role: str) -> User:
    u = User()
    u.id = uuid.uuid4()
    u.role = role
    return u


def _idea(owner_id) -> Idea:
    idea = Idea()
    idea.id = uuid.uuid4()
    idea.owner_id = owner_id
    return idea


def test_owner_cannot_decide_even_if_reviewer_role():
    owner = _user("reviewer")
    idea = _idea(owner.id)
    with pytest.raises(HTTPException) as exc:
        assert_not_idea_owner(idea, owner)
    assert exc.value.status_code == 403
    assert "Separation of duties" in exc.value.detail


def test_independent_reviewer_ok():
    owner = _user("owner")
    reviewer = _user("reviewer")
    idea = _idea(owner.id)
    assert_not_idea_owner(idea, reviewer)  # no raise


def test_admin_who_owns_idea_also_blocked():
    admin = _user("admin")
    idea = _idea(admin.id)
    with pytest.raises(HTTPException) as exc:
        assert_not_idea_owner(idea, admin)
    assert exc.value.status_code == 403
