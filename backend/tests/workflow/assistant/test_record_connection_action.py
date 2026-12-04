"""005 T009: telling Mikasa about a connection request (FR-001, US1, SC-001). The real catalogue on
real Postgres, the scripted fake LLM. Nothing is sent; contact details never reach the model."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
from hiretitan.search.domain.contacts import ContactFields
from hiretitan.search.infra.models import JobRow
from hiretitan.search.infra.repos import CompaniesRepo, ContactsRepo, JobsRepo

NOW = datetime(2026, 12, 1, 9, tzinfo=UTC)
PROMPTS = Path(__file__).resolve().parents[3] / "src" / "hiretitan" / "prompts"


class NoClaims:
    async def unbacked(self, text: str, context: str) -> list[str]:
        return []


async def world(sessions: async_sessionmaker[AsyncSession]) -> tuple[UUID, UUID]:
    async with sessions() as session:
        acme = await CompaniesRepo(session).add(name="Acme", origin="user", resolution="verified")
        job = await JobsRepo(session).add(
            company_name="Acme",
            company_id=acme.id,
            title="Backend Engineer",
            first_seen_at=NOW,
            last_seen_at=NOW,
            description="d",
            state="explore",
        )
        priya = await ContactsRepo(session).add(
            acme.id, ContactFields("Priya Sharma", role="Engineering Manager"), source="typed"
        )
        await session.commit()
        return job.id, priya.id


def test_the_actions_are_registered() -> None:
    catalogue = build_catalogue()
    spec = catalogue.get("record_connection_request")
    assert spec is not None
    assert (spec.kind, spec.mirrors) == ("small", ("POST /jobs/{job_id}/connections",))


async def test_US1_tell_mikasa_records_a_pending_request_with_undo(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    job_id, priya = await world(sessions)
    args = {"job": f"job:{job_id}", "contact": f"contact:{priya}", "sent_on": "2026-11-30"}
    llm = FakeLlm()
    llm.add_turn(ToolCall("c1", "get_job", json.dumps({"job": f"job:{job_id}"})))
    llm.add_turn(ToolCall("c2", "record_connection_request", json.dumps(args)))
    llm.add_turn(TextDelta("Recorded your connection request."))
    catalogue = build_catalogue()
    deps = TurnDeps(
        llm=llm,
        catalog=CatalogAdapter(catalogue, sessions),
        store=SqlTurnStore(sessions),
        claims=NoClaims(),
        prompt=PromptRegistry(PROMPTS).load("mikasa_chat"),
        now=lambda: NOW,
    )
    async with sessions() as session:
        conv = (await ConversationsRepo(session).create(now=NOW)).id
        await session.commit()

    message = await begin(
        deps, conv, "I sent a connection request to Priya at Acme on Monday for the backend job"
    )
    _ = [event async for event in run_turn(deps, conv, page="/jobs", message_id=message)]

    async with sessions() as session:
        [request] = (await session.scalars(select(ConnectionRequestRow))).all()
        assert (request.contact_id, request.status, str(request.sent_on)) == (
            priya,
            "pending",
            "2026-11-30",
        )
        job = await session.get_one(JobRow, job_id)
        assert job.state == "inquired"
        change = (await session.scalars(select(ChangeRow))).one()
    # the job read showed the request without the contact's name (002b FR-022)
    sent_to_model = " ".join(m.text for m in llm.converse_calls[-1].messages)
    assert "Priya Sharma" not in sent_to_model

    async with sessions() as session:  # job_details gains the job's requests (actions.md)
        read = await get_job(ActionContext(session=session, now=NOW), JobArgs(job=f"job:{job_id}"))
        assert isinstance(read, ReadResult)
        [request_ref] = [c["connection"] for c in read.items[0]["connections"]]
        assert read.items[0]["connections"] == [
            {
                "connection": request_ref,
                "contact": f"contact:{priya}",
                "status": "pending",
                "sent_on": "2026-11-30",
                "accepted_on": None,
                "messaged_on": None,
                "closed_on": None,
            }
        ]

    await undo_change(undo_units(catalogue, sessions, lambda: NOW), change.id, NOW)
    async with sessions() as session:
        assert (await session.scalars(select(ConnectionRequestRow))).all() == []
        job = await session.get_one(JobRow, job_id, populate_existing=True)
        assert job.state == "explore"
