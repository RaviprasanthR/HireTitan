"""005 T018: a LinkedIn message the person sent moves an Accepted request to Messaged (FR-008, R5;
US2 AS4). Real PostgreSQL, synthetic data. Nothing is sent."""

from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.integration.connections.test_record_request import (
    NOW,
    TODAY,
    a_contact,
    a_job,
    record,
    requests,
)

from hiretitan.connections.application.acceptances import change_to
from hiretitan.connections_wiring import SqlAcceptanceStore
from hiretitan.drafts.application.sent import record_outreach, undo_sent
from hiretitan.drafts_wiring import SqlSentStore


async def accepted(session: AsyncSession, job_id: UUID, contact_id: UUID) -> None:
    await record(session, job_id, contact_id=contact_id)
    [row] = await requests(session)
    await change_to(SqlAcceptanceStore(session), row.id, "accepted", date(2026, 11, 28), NOW)
    await session.commit()


async def message(
    session: AsyncSession, job_id: UUID, contact_id: UUID | None, *, sent_on: date = TODAY
) -> UUID:
    done = await record_outreach(
        SqlSentStore(session),
        job_id,
        channel="linkedin_message",
        purpose=None,
        contact_id=contact_id,
        sent_on=sent_on,
        today=TODAY,
        now=NOW,
        recorded_by="job_page",
    )
    await session.commit()
    return done.record_id


async def test_FR008_a_message_to_the_contact_moves_accepted_to_messaged(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await accepted(session, job_id, priya)
        await message(session, job_id, priya, sent_on=date(2026, 11, 30))
        [row] = await requests(session)
        assert (row.status, row.messaged_on) == ("messaged", date(2026, 11, 30))
        assert row.previous["status"] == "accepted"
        assert row.accepted_on == date(2026, 11, 28)  # kept


async def test_US2_AS4_undoing_the_message_returns_the_request_to_accepted(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await accepted(session, job_id, priya)
        record_id = await message(session, job_id, priya)
        await undo_sent(SqlSentStore(session), record_id, NOW + timedelta(hours=1))
        await session.commit()
        [row] = await requests(session)
        assert (row.status, row.messaged_on) == ("accepted", None)
        assert row.previous == {}
        assert row.accepted_on == date(2026, 11, 28)


async def test_FR008_a_pending_request_is_not_moved_by_a_message(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await record(session, job_id, contact_id=priya)
        await message(session, job_id, priya)
        assert [r.status for r in await requests(session)] == ["pending"]


async def test_FR008_a_message_about_another_job_does_not_move_it(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        other = await a_job(session, listed=False)
        priya = await a_contact(session, job_id)
        await accepted(session, job_id, priya)
        await message(session, other, priya)
        assert [r.status for r in await requests(session)] == ["accepted"]


async def test_FR008_a_message_with_no_contact_moves_nothing(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await accepted(session, job_id, priya)
        await message(session, job_id, None)
        assert [r.status for r in await requests(session)] == ["accepted"]


async def test_FR008_a_second_message_after_messaged_changes_nothing(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await accepted(session, job_id, priya)
        await message(session, job_id, priya, sent_on=date(2026, 11, 30))
        await message(session, job_id, priya, sent_on=date(2026, 12, 1))
        [row] = await requests(session)
        assert (row.status, row.messaged_on) == ("messaged", date(2026, 11, 30))
