"""
Send-back feedback is read from the stored approval, so the target stage
re-run gets it even when the browser doesn't pass ?feedback= (page reload).
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.core.security import create_access_token
from app.db.models import Approval, Idea, IdeaStage, StageRun, StageRunStatus, UserRole
from app.db.session import MigrationsSessionLocal, RLSContext, get_db_session
from app.routers.runs import _pending_send_back_feedback, business_stream
from tests.test_intake_owner_answers_persist import _cleanup
from tests.test_pipeline_system_writes import _fresh_pools, _user  # noqa: F401

pytestmark = pytest.mark.integration

FEEDBACK = "Sent back from Critic → business_case.\n\nReviewer notes:\nUse the owner's EUR 49 price."


class _RecordingGraph:
    def __init__(self):
        self.initial_state = None

    async def ainvoke(self, state, config):
        self.initial_state = state
        return {"business_case": {"recommendation": "hold"}}

    async def aget_state(self, config):
        return SimpleNamespace(next=())


async def _idea_sent_back_to_business_case(owner_id, reviewer_id) -> uuid.UUID:
    async with MigrationsSessionLocal() as session:
        async with session.begin():
            idea = Idea(owner_id=owner_id, title="Send-back feedback idea",
                        description="Idea used to test stored send-back feedback.",
                        current_stage=IdeaStage.BUSINESS_CASE.value)
            session.add(idea)
            await session.flush()
            critic = StageRun(idea_id=idea.id, stage=IdeaStage.CRITIC.value, run_number=1,
                              status=StageRunStatus.SENT_BACK.value)
            session.add(critic)
            await session.flush()
            session.add(Approval(stage_run_id=critic.id, idea_id=idea.id, decided_by=reviewer_id,
                                 decision="send_back", comment="Use the owner's EUR 49 price.",
                                 edit_payload={"action": "send_back", "send_back_to": "business_case",
                                               "feedback": FEEDBACK}))
            return idea.id


@pytest.mark.asyncio
async def test_business_stream_loads_stored_feedback_without_query_param():
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(f"own_{suffix}@sendback.test", UserRole.OWNER.value)
    reviewer = await _user(f"rev_{suffix}@sendback.test", UserRole.REVIEWER.value)
    rev_ctx = RLSContext(user_id=reviewer.id, user_role=UserRole.REVIEWER.value)
    try:
        idea_id = await _idea_sent_back_to_business_case(owner.id, reviewer.id)
        graph = _RecordingGraph()
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(business_case_graph=graph)))
        token = create_access_token({"sub": str(reviewer.id), "role": reviewer.role})

        resp = await business_stream(idea_id, request, token=token, feedback=None)
        events = [chunk async for chunk in resp.body_iterator]

        assert graph.initial_state is not None, events
        assert graph.initial_state["reviewer_feedback"] == FEEDBACK
        # The run that used it consumed it: a later re-run starts clean
        async with get_db_session(rev_ctx) as db:
            assert await _pending_send_back_feedback(db, idea_id, IdeaStage.BUSINESS_CASE.value) is None
    finally:
        await _cleanup(owner.id, reviewer.id)


@pytest.mark.asyncio
async def test_failed_run_does_not_consume_feedback():
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(f"own_{suffix}@sendback.test", UserRole.OWNER.value)
    reviewer = await _user(f"rev_{suffix}@sendback.test", UserRole.REVIEWER.value)
    rev_ctx = RLSContext(user_id=reviewer.id, user_role=UserRole.REVIEWER.value)
    try:
        idea_id = await _idea_sent_back_to_business_case(owner.id, reviewer.id)
        async with MigrationsSessionLocal() as session:
            async with session.begin():
                session.add(StageRun(idea_id=idea_id, stage=IdeaStage.BUSINESS_CASE.value, run_number=1,
                                     status=StageRunStatus.FAILED.value))
        async with get_db_session(rev_ctx) as db:
            assert await _pending_send_back_feedback(db, idea_id, IdeaStage.BUSINESS_CASE.value) == FEEDBACK
            # other stages are not affected
            assert await _pending_send_back_feedback(db, idea_id, IdeaStage.MARKET_ANALYSIS.value) is None
    finally:
        await _cleanup(owner.id, reviewer.id)
