"""005 T022: Home reminders for requests that wait too long (FR-015, FR-016, SC-004; US3 AS1, AS5;
EC a job moved to Rejected or Closed). Real PostgreSQL, synthetic data, the clock moved by hand."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.integration.connections.test_record_request import (
    NOW,
    TODAY,
    a_contact,
    a_job,
    record,
)

from hiretitan.connections.application.notices import answer_notice, list_notices
from hiretitan.connections.application.requests import keep_waiting, set_status
from hiretitan.connections_wiring import SqlNoticeStore
from hiretitan.search.infra.models import JobRow

SENT = TODAY  # day 0


def day(n: int) -> date:
    return SENT + timedelta(days=n)


def at(n: int) -> datetime:
    return NOW + timedelta(days=n)


async def a_request(session: AsyncSession, state: str = "explore") -> tuple[UUID, UUID]:
    job_id = await a_job(session, state)
    priya = await a_contact(session, job_id)
    done = await record(session, job_id, contact_id=priya, sent_on=SENT)
    return done.id, job_id


async def kinds(session: AsyncSession, on: date) -> list[str]:
    return [n.kind for n in await list_notices(SqlNoticeStore(session), on)]


async def test_SC004_waiting_shows_after_more_than_seven_days_only(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        await a_request(session)
        assert await kinds(session, day(7)) == []
        assert await kinds(session, day(8)) == ["waiting"]


async def test_US3_AS2_keep_waiting_hides_it_for_another_seven_days(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id, _ = await a_request(session)
        await keep_waiting(SqlNoticeStore(session), request_id, day(8))
        await session.commit()
        assert await kinds(session, day(14)) == []
        assert await kinds(session, day(15)) == ["waiting"]


async def test_US3_AS5_an_accepted_request_with_no_message_asks_once_more_after_a_week(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id, _ = await a_request(session)
        store = SqlNoticeStore(session)
        await set_status(store, request_id, "accepted", at(0))  # accepted on day 0
        await answer_notice(store, request_id, "accepted", at(0))  # "Not now"
        await session.commit()
        assert await kinds(session, day(7)) == []
        assert await kinds(session, day(8)) == ["accepted_stale"]
        await answer_notice(store, request_id, "accepted_stale", at(8))
        await session.commit()
        assert await kinds(session, day(15)) == []


async def test_FR016_a_stale_request_shows_one_notice_not_two(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id, _ = await a_request(session)
        store = SqlNoticeStore(session)
        await set_status(store, request_id, "accepted", at(0))
        await session.commit()
        assert await kinds(session, day(8)) == ["accepted_stale"]
        await answer_notice(store, request_id, "accepted_stale", at(8))
        await session.commit()
        assert await kinds(session, day(9)) == []


async def test_EC_a_job_out_of_the_pipeline_still_reminds(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        _, job_id = await a_request(session)
        # shortcut: jobs have no Rejected or Closed state yet; skipped is the nearest
        job = await session.get_one(JobRow, job_id)
        job.state, job.inquired_on, job.inquired_via = "skipped", None, None
        await session.commit()
        assert await kinds(session, day(8)) == ["waiting"]


async def test_FR015_a_given_up_request_never_reminds(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id, _ = await a_request(session)
        await set_status(SqlNoticeStore(session), request_id, "gave_up", at(1))
        await session.commit()
        assert await kinds(session, day(30)) == []
