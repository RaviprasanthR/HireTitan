"""005 T006: recording a connection request for a job (FR-001..FR-006; US1 AS1-AS4, AS6).
Real PostgreSQL, synthetic data. Nothing is sent."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.connections.application.requests import (
    RecordedRequest,
    RequestError,
    record_request,
)
from hiretitan.connections.infra.models import ConnectionRequestRow
from hiretitan.connections_wiring import SqlRequestStore
from hiretitan.drafts.application.sent import NewContact, record_sent
from hiretitan.drafts.infra.models import OutreachDraftRow
from hiretitan.drafts_wiring import SqlSentStore
from hiretitan.search.domain.contacts import ContactFields
from hiretitan.search.infra.models import ContactRow, JobRow
from hiretitan.search.infra.repos import CompaniesRepo, ContactsRepo, JobsRepo

NOW = datetime(2026, 12, 1, 9, tzinfo=UTC)
TODAY = NOW.date()


async def a_job(session: AsyncSession, state: str = "explore", *, listed: bool = True) -> UUID:
    company_id = None
    if listed:
        company = await CompaniesRepo(session).add(
            name="Acme", origin="user", resolution="verified"
        )
        company_id = company.id
    row = await JobsRepo(session).add(
        company_name="Acme",
        company_id=company_id,
        title="Backend Engineer",
        first_seen_at=NOW,
        last_seen_at=NOW,
        description="d",
        state=state,
        applied_on=date(2026, 11, 1) if state == "applied" else None,
    )
    await session.commit()
    return row.id


async def a_contact(session: AsyncSession, job_id: UUID, name: str = "Priya Rao") -> UUID:
    job = await session.get_one(JobRow, job_id)
    assert job.company_id is not None
    row = await ContactsRepo(session).add(
        job.company_id, ContactFields(name, role="Engineering Manager"), source="typed"
    )
    await session.commit()
    return row.id


async def record(session: AsyncSession, job_id: UUID, **over: object) -> RecordedRequest:
    fields: dict[str, object] = {
        "contact_id": None,
        "new_contact": None,
        "add_company": False,
        "sent_on": None,
        "today": TODAY,
        "now": NOW,
        "recorded_by": "job_page",
    }
    fields.update(over)
    result = await record_request(
        SqlSentStore(session),
        SqlRequestStore(session),
        job_id,
        **fields,  # type: ignore[arg-type]
    )
    await session.commit()
    return result


async def requests(session: AsyncSession) -> list[ConnectionRequestRow]:
    return list(
        await session.scalars(
            select(ConnectionRequestRow)
            .order_by(ConnectionRequestRow.created_at)
            .execution_options(populate_existing=True)
        )
    )


async def test_US1_AS1_AS4_a_picked_contact_gives_a_pending_request(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        result = await record(session, job_id, contact_id=priya)
        [row] = await requests(session)
        assert row.id == result.id
        assert (row.job_id, row.contact_id, row.contact_name, row.status) == (
            job_id,
            priya,
            "Priya Rao",
            "pending",
        )
        assert (row.sent_on, row.remind_on) == (TODAY, TODAY + timedelta(days=7))
        assert row.outreach_record_id == result.record_id
        assert result.job_state == "inquired"
        job = await session.get_one(JobRow, job_id, populate_existing=True)
        assert (job.state, job.inquired_via) == ("inquired", "connection_request")


async def test_US1_AS3_an_earlier_date_starts_the_wait(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await record(session, job_id, contact_id=priya, sent_on=date(2026, 11, 23))
        [row] = await requests(session)
        assert (row.sent_on, row.remind_on) == (date(2026, 11, 23), date(2026, 11, 30))


async def test_US1_AS2_a_new_person_becomes_a_contact_after_asking_about_the_company(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session, listed=False)
        new = NewContact("Arjun Mehta", "Recruiter", "https://www.linkedin.com/in/arjun-m")
        with pytest.raises(RequestError) as caught:
            await record(session, job_id, new_contact=new)
        assert caught.value.reason == "company_not_listed"
        await session.rollback()
        assert await requests(session) == []

        await record(session, job_id, new_contact=new, add_company=True)
        [row] = await requests(session)
        contact = await session.get_one(ContactRow, row.contact_id)
        assert (contact.name, contact.role) == ("Arjun Mehta", "Recruiter")
        assert row.contact_name == "Arjun Mehta"


async def test_FR005_a_same_name_contact_is_offered_instead(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        with pytest.raises(RequestError) as caught:
            await record(session, job_id, new_contact=NewContact("priya rao"))
        assert (caught.value.reason, caught.value.ref) == ("same_name_contact", priya)
        assert await session.scalar(select(func.count()).select_from(ContactRow)) == 1


async def test_FR003_a_second_open_request_is_refused_and_allowed_after_gave_up(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        first = await record(session, job_id, contact_id=priya)
        with pytest.raises(RequestError) as caught:
            await record(session, job_id, contact_id=priya)
        assert (caught.value.reason, caught.value.ref) == ("already_recorded", first.id)
        await session.rollback()

        row = await session.get_one(ConnectionRequestRow, first.id)
        row.status, row.closed_on = "gave_up", TODAY
        await session.commit()
        await record(session, job_id, contact_id=priya)
        assert len(await requests(session)) == 2


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({}, "contact_or_new_contact"),
        ({"contact_id": UUID(int=1), "new_contact": NewContact("A")}, "contact_or_new_contact"),
        ({"contact_id": UUID(int=1), "sent_on": TODAY + timedelta(days=1)}, "date_in_future"),
    ],
)
async def test_FR001_refusals(
    sessions: async_sessionmaker[AsyncSession], over: dict[str, object], reason: str
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        with pytest.raises(RequestError) as caught:
            await record(session, job_id, **over)
        assert caught.value.reason == reason


async def test_US1_AS6_a_marked_connection_note_makes_the_same_request_once(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        notes = []
        for _ in range(2):
            draft = OutreachDraftRow(
                job_id=job_id,
                kind="connection_request",
                recipient_name="Priya Rao",
                recipient_kind="hiring_manager",
                recipient_key=f"priya rao {len(notes)}",
                status="ready",
                text="Hi Priya",
            )
            session.add(draft)
            await session.commit()
            notes.append(draft.id)

        for draft_id in notes:  # marking a second note to the same person adds no request
            await record_sent(
                SqlSentStore(session),
                draft_id,
                purpose=None,
                contact_id=priya,
                sent_on=None,
                today=TODAY,
                now=NOW,
                recorded_by="draft_page",
            )
            await session.commit()
        [row] = await requests(session)
        assert (row.contact_id, row.status, row.contact_name) == (priya, "pending", "Priya Rao")
