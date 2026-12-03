"""005 T007: Undo of a recorded request (FR-006, US1 AS5). Real PostgreSQL, synthetic data."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.integration.connections.test_record_request import (
    NOW,
    a_contact,
    a_job,
    record,
    requests,
)

from hiretitan.drafts.application.sent import NewContact, undo_sent
from hiretitan.drafts_wiring import SqlSentStore
from hiretitan.search.infra.models import ContactRow, JobRow


async def undo(session: AsyncSession, record_id: object) -> None:
    await undo_sent(SqlSentStore(session), record_id, NOW)  # type: ignore[arg-type]
    await session.commit()


async def contacts(session: AsyncSession) -> int:
    return await session.scalar(select(func.count()).select_from(ContactRow)) or 0


async def test_US1_AS5_undo_removes_the_request_and_restores_the_job(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        result = await record(session, job_id, contact_id=priya)
        await undo(session, result.record_id)
        assert await requests(session) == []
        job = await session.get_one(JobRow, job_id, populate_existing=True)
        assert job.state == "explore"
        assert await contacts(session) == 1  # an existing contact stays


async def test_US1_AS5_a_contact_added_only_for_it_is_removed(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        result = await record(session, job_id, new_contact=NewContact("Arjun Mehta"))
        assert await contacts(session) == 1
        await undo(session, result.record_id)
        assert await contacts(session) == 0
        assert await requests(session) == []


async def test_FR006_a_new_contact_used_again_since_is_kept(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        first = await record(session, job_id, new_contact=NewContact("Arjun Mehta"))
        [row] = await requests(session)
        other_job = await a_job(session, listed=False)
        other = await session.get_one(JobRow, other_job)
        other.company_id = (await session.get_one(JobRow, job_id)).company_id
        await session.commit()
        await record(session, other_job, contact_id=row.contact_id)
        await undo(session, first.record_id)
        assert await contacts(session) == 1
        assert len(await requests(session)) == 1
