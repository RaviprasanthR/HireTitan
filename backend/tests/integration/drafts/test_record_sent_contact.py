"""004 T024: LinkedIn outreach and who it went to (FR-024; US4 AS1-AS3; EC same-name contact).
Real PostgreSQL, synthetic data. Nothing is sent."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.integration.drafts.test_record_sent import make

from hiretitan.drafts.application.sent import NewContact, Recorded, SentError, record_sent
from hiretitan.drafts.infra.models import OutreachRecordRow
from hiretitan.drafts_wiring import SqlSentStore
from hiretitan.search.domain.contacts import ContactFields
from hiretitan.search.infra.models import CompanyRow, ContactRow, JobRow
from hiretitan.search.infra.repos import CompaniesRepo, ContactsRepo

NOW = datetime(2026, 11, 28, 9, tzinfo=UTC)


async def send(session: AsyncSession, draft_id: UUID, **over: object) -> Recorded:
    fields: dict[str, object] = {
        "purpose": None,
        "contact_id": None,
        "sent_on": None,
        "today": NOW.date(),
        "now": NOW,
        "recorded_by": "mikasa",
    }
    fields.update(over)
    result = await record_sent(SqlSentStore(session), draft_id, **fields)  # type: ignore[arg-type]
    await session.commit()
    return result


async def test_US4_AS2_a_picked_contact_is_linked(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        acme = await CompaniesRepo(session).add(name="Acme", origin="user", resolution="verified")
        priya = await ContactsRepo(session).add(acme.id, ContactFields("Priya Rao"), source="typed")
        _job_id, draft_id = await make(session, "connection_request")
        result = await send(session, draft_id, contact_id=priya.id)
        record = await session.get(OutreachRecordRow, result.record_id)
        assert record is not None
        assert (record.channel, record.contact_id) == ("connection_request", priya.id)


async def test_US4_AS3_a_new_contact_needs_the_company_on_the_list_first(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id, draft_id = await make(session, "referral_message")
        new = NewContact("Arjun Mehta", "Engineering Manager", "https://www.linkedin.com/in/arjun")
        with pytest.raises(SentError) as caught:
            await send(session, draft_id, new_contact=new)
        assert caught.value.reason == "company_not_listed"
        await session.rollback()

        result = await send(session, draft_id, new_contact=new, add_company=True)
        contact = await session.scalar(select(ContactRow))
        job = await session.get(JobRow, job_id, populate_existing=True)
        record = await session.get(OutreachRecordRow, result.record_id)
        assert contact is not None
        assert (contact.name, contact.role, contact.source) == (
            "Arjun Mehta",
            "Engineering Manager",
            "mikasa",
        )
        assert job is not None
        assert job.company_id == contact.company_id
        assert record is not None
        assert record.contact_id == contact.id


async def test_EC_a_same_name_contact_is_reused(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        acme = await CompaniesRepo(session).add(name="Acme", origin="user", resolution="verified")
        await ContactsRepo(session).add(acme.id, ContactFields("Priya Rao"), source="typed")
        _job_id, draft_id = await make(session, "connection_request")
        await send(session, draft_id, new_contact=NewContact("priya rao"))
        assert await session.scalar(select(func.count()).select_from(ContactRow)) == 1
        assert await session.scalar(select(func.count()).select_from(CompanyRow)) == 1


async def test_FR024_a_refused_record_adds_no_company_or_contact(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        _job_id, draft_id = await make(session, "email")
        with pytest.raises(SentError) as caught:  # an email needs its purpose
            await record_sent(
                SqlSentStore(session),
                draft_id,
                purpose=None,
                contact_id=None,
                sent_on=None,
                today=NOW.date(),
                now=NOW,
                recorded_by="mikasa",
                new_contact=NewContact("Arjun Mehta"),
                add_company=True,
            )
        assert caught.value.reason == "purpose_needed"
        await session.commit()  # what a caller that commits after a refusal would do
        assert await session.scalar(select(func.count()).select_from(ContactRow)) == 0
        assert await session.scalar(select(func.count()).select_from(CompanyRow)) == 0
