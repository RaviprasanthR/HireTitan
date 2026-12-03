"""005 T005: recording outreach with no draft (FR-003, FR-004, FR-005). Real PostgreSQL,
synthetic data. Nothing is sent."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.integration.drafts.test_record_sent import job

from hiretitan.drafts.application.sent import (
    NewContact,
    Recorded,
    SentError,
    record_outreach,
    undo_sent,
)
from hiretitan.drafts.infra.models import OutreachRecordRow
from hiretitan.drafts_wiring import SqlSentStore
from hiretitan.search.domain.contacts import ContactFields
from hiretitan.search.infra.models import ContactRow
from hiretitan.search.infra.repos import CompaniesRepo, ContactsRepo, JobsRepo

NOW = datetime(2026, 12, 1, 9, tzinfo=UTC)
TODAY = NOW.date()


async def a_job(session: AsyncSession, state: str = "explore") -> UUID:
    row = await JobsRepo(session).add(
        company_name="Acme",
        title="Backend Engineer",
        first_seen_at=NOW,
        last_seen_at=NOW,
        description="d",
        state=state,
        applied_on=date(2026, 11, 1) if state == "applied" else None,
        inquired_on=date(2026, 11, 1) if state == "inquired" else None,
    )
    await session.commit()
    return row.id


async def record(session: AsyncSession, job_id: UUID, **over: object) -> Recorded:
    fields: dict[str, object] = {
        "channel": "connection_request",
        "purpose": None,
        "contact_id": None,
        "sent_on": None,
        "today": TODAY,
        "now": NOW,
        "recorded_by": "job_page",
    }
    fields.update(over)
    result = await record_outreach(SqlSentStore(session), job_id, **fields)  # type: ignore[arg-type]
    await session.commit()
    return result


async def test_FR003_FR004_a_request_with_no_draft_marks_the_job_inquired(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        result = await record(session, job_id, sent_on=date(2026, 11, 30))
        row = await job(session, job_id)
        assert (row.state, row.inquired_on, row.inquired_via) == (
            "inquired",
            date(2026, 11, 30),
            "connection_request",
        )
        stored = await session.get(OutreachRecordRow, result.record_id)
        assert stored is not None
        assert (stored.draft_id, stored.recorded_by, stored.channel) == (
            None,
            "job_page",
            "connection_request",
        )
        assert result.job_state == "inquired"


@pytest.mark.parametrize("state", ["inquired", "applied"])
async def test_FR004_a_job_already_in_the_pipeline_keeps_its_state(
    sessions: async_sessionmaker[AsyncSession], state: str
) -> None:
    async with sessions() as session:
        job_id = await a_job(session, state)
        result = await record(session, job_id)
        assert (await job(session, job_id)).state == state
        assert result.job_state == state


async def test_FR005_a_new_contact_needs_the_company_listed_and_reuses_a_same_name_one(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        with pytest.raises(SentError) as caught:
            await record(session, job_id, new_contact=NewContact("Priya Rao"))
        assert caught.value.reason == "company_not_listed"
        await session.rollback()
        assert (await job(session, job_id)).state == "explore"  # a refusal changes nothing

        first = await record(session, job_id, new_contact=NewContact("Priya Rao"), add_company=True)
        second_job = await a_job(session)
        second = await record(session, second_job, new_contact=NewContact("priya rao"))
        assert await session.scalar(select(func.count()).select_from(ContactRow)) == 1
        assert first.contact_id is not None
        assert first.contact_id == second.contact_id


async def test_FR003_a_picked_contact_is_linked_and_undo_restores_the_job(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        acme = await CompaniesRepo(session).add(name="Acme", origin="user", resolution="verified")
        priya = await ContactsRepo(session).add(acme.id, ContactFields("Priya Rao"), source="typed")
        job_id = await a_job(session)
        result = await record(session, job_id, contact_id=priya.id)
        assert result.contact_id == priya.id
        await undo_sent(SqlSentStore(session), result.record_id, NOW)
        await session.commit()
        assert (await job(session, job_id)).state == "explore"


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({"sent_on": date(2026, 12, 2)}, "future_date"),
        ({"channel": "carrier_pigeon"}, "invalid_channel"),
        ({"channel": "email"}, "purpose_needed"),
        ({"contact_id": UUID(int=1), "new_contact": NewContact("A")}, "contact_or_new_contact"),
    ],
)
async def test_refusals(
    sessions: async_sessionmaker[AsyncSession], over: dict[str, object], reason: str
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        with pytest.raises(SentError) as caught:
            await record(session, job_id, **over)
        assert caught.value.reason == reason


async def test_an_unknown_job_is_refused(sessions: async_sessionmaker[AsyncSession]) -> None:
    async with sessions() as session:
        with pytest.raises(SentError) as caught:
            await record(session, UUID(int=7))
        assert caught.value.reason == "not_found"
