"""005 T021: telling Mikasa a request was accepted or given up (FR-009, SC-008, contracts/actions.md
``set_connection_status``). The real catalogue on real Postgres, the scripted fake LLM."""

from __future__ import annotations

import json
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.integration.connections.test_record_request import record
from tests.workflow.assistant.test_record_connection_action import NOW, PROMPTS, NoClaims, world

from hiretitan.actions.jobs import JobArgs, get_job
from hiretitan.actions.registry import build_catalogue
from hiretitan.actions.spec import ActionContext, ReadResult
from hiretitan.assistant.application.changes import undo_change
from hiretitan.assistant.application.turn import TurnDeps, begin, run_turn
from hiretitan.assistant.infra.models import ChangeRow
from hiretitan.assistant.infra.repos import ConversationsRepo
from hiretitan.assistant.infra.turn_store import SqlTurnStore
from hiretitan.assistant_wiring import CatalogAdapter, undo_units
from hiretitan.connections.infra.models import ConnectionRequestRow
from hiretitan.platform.llm.fake import FakeLlm
from hiretitan.platform.llm.port import TextDelta, ToolCall
from hiretitan.platform.llm.prompts import PromptRegistry


def test_the_action_is_registered() -> None:
    spec = build_catalogue().get("set_connection_status")
    assert spec is not None
    assert (spec.kind, spec.mirrors) == ("small", ("POST /connections/{request_id}/status",))


async def tell(sessions: async_sessionmaker[AsyncSession], *calls: ToolCall) -> FakeLlm:
    llm = FakeLlm()
    for call in calls:
        llm.add_turn(call)
    llm.add_turn(TextDelta("Done."))
    deps = TurnDeps(
        llm=llm,
        catalog=CatalogAdapter(build_catalogue(), sessions),
        store=SqlTurnStore(sessions),
        claims=NoClaims(),
        prompt=PromptRegistry(PROMPTS).load("mikasa_chat"),
        now=lambda: NOW,
    )
    async with sessions() as session:
        conv = (await ConversationsRepo(session).create(now=NOW)).id
        await session.commit()
    message = await begin(deps, conv, "Priya accepted my request for the backend job")
    _ = [event async for event in run_turn(deps, conv, page="/jobs", message_id=message)]
    return llm


async def test_FR009_mikasa_marks_a_request_accepted_and_undo_puts_it_back(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    job_id, priya = await world(sessions)
    async with sessions() as session:
        await record(session, job_id, contact_id=priya, now=NOW, today=NOW.date())
        read = await get_job(ActionContext(session=session, now=NOW), JobArgs(job=f"job:{job_id}"))
        assert isinstance(read, ReadResult)
        connection_ref = read.items[0]["connections"][0]["connection"]
        assert connection_ref.startswith("connection:")

    args = {"connection": connection_ref, "status": "accepted"}
    await tell(sessions, ToolCall("c1", "set_connection_status", json.dumps(args)))

    async with sessions() as session:
        [request] = (await session.scalars(select(ConnectionRequestRow))).all()
        assert (request.status, request.accepted_on) == ("accepted", NOW.date())
        change = (
            await session.scalars(
                select(ChangeRow).where(ChangeRow.action == "set_connection_status")
            )
        ).one()

    await undo_change(
        undo_units(build_catalogue(), sessions, lambda: NOW), change.id, NOW + timedelta(hours=1)
    )
    async with sessions() as session:
        request = await session.get_one(ConnectionRequestRow, request.id, populate_existing=True)
        assert (request.status, request.accepted_on) == ("pending", None)


async def test_FR007_mikasa_is_refused_a_change_the_state_machine_forbids(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    job_id, priya = await world(sessions)
    async with sessions() as session:
        done = await record(session, job_id, contact_id=priya, now=NOW, today=NOW.date())
        row = (await session.scalars(select(ConnectionRequestRow))).one()
        row.status, row.closed_on = "gave_up", NOW.date()
        await session.commit()

    args = {"connection": f"connection:{UUID(str(row.id))}", "status": "accepted"}
    llm = await tell(sessions, ToolCall("c1", "set_connection_status", json.dumps(args)))
    assert "not_allowed" in " ".join(m.text for m in llm.converse_calls[-1].messages)
    assert done.id == row.id
