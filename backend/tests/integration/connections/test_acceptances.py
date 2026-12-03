"""005 T015: matching an acceptance email to a Pending request (FR-011, SC-002, SC-003;
US2 AS1-AS3, AS5-AS7). Real PostgreSQL, synthetic data. Nothing is sent."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.integration.connections.test_record_request import (
    NOW,
    a_contact,
    a_job,
    record,
    requests,
)

from hiretitan.connections.application.acceptances import (
    AcceptanceReading,
    AcceptanceResult,
    take_acceptance,
    undo_status,
)
from hiretitan.connections.infra.models import ConnectionAcceptanceRow
from hiretitan.connections_wiring import SqlAcceptanceStore
from hiretitan.search.infra.models import ContactRow

EMAIL_AT = datetime(2026, 12, 3, 8, 30, tzinfo=UTC)


def reading(
    *,
    name: str = "Priya Rao",
    link: str | None = "https://in.linkedin.com/comm/in/priya-rao-7a6b5c?midToken=X&trk=a",
    message_id: str = "m-1",
) -> AcceptanceReading:
    return AcceptanceReading(message_id, None, EMAIL_AT, name, "Engineering Manager", link)


async def take(
    session: AsyncSession, item: AcceptanceReading, now: datetime = NOW
) -> AcceptanceResult:
    done = await take_acceptance(SqlAcceptanceStore(session), item, now)
    await session.commit()
    return done


async def link_contact(session: AsyncSession, contact_id: UUID, url: str) -> None:
    (await session.get_one(ContactRow, contact_id)).linkedin_url = url
    await session.commit()


async def test_US2_AS1_slug_match_accepts_on_the_email_date(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await link_contact(session, priya, "https://www.linkedin.com/in/Priya-Rao-7A6B5C/")
        await record(session, job_id, contact_id=priya)
        done = await take(session, reading())
        [row] = await requests(session)
        assert done.outcome == "matched"
        assert row.status == "accepted"
        assert row.accepted_on == EMAIL_AT.date()
        assert row.acceptance_id == done.acceptance_id
        assert row.previous["status"] == "pending"
        assert row.undo_until == NOW + timedelta(days=7)


async def test_FR011_same_name_matches_a_contact_with_no_link_and_saves_the_link(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await record(session, job_id, contact_id=priya)
        done = await take(session, reading(name="  priya   RAO "))
        [row] = await requests(session)
        assert done.outcome == "matched"
        assert row.status == "accepted"
        contact = await session.get_one(ContactRow, priya, populate_existing=True)
        assert contact.linkedin_url == "https://www.linkedin.com/in/priya-rao-7a6b5c"


async def test_FR011_a_contact_with_a_different_link_is_not_matched_by_name(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await link_contact(session, priya, "https://www.linkedin.com/in/another-priya-1")
        await record(session, job_id, contact_id=priya)
        done = await take(session, reading())
        assert done.outcome == "unmatched"
        assert [r.status for r in await requests(session)] == ["pending"]


async def test_US2_AS7_a_partial_name_is_not_matched(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await record(session, job_id, contact_id=priya)
        done = await take(session, reading(name="Priya R.", link=None))
        assert done.outcome == "unmatched"


async def test_US2_AS3_two_pending_requests_for_one_person_are_ambiguous(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        first = await a_job(session)
        second = await a_job(session, listed=False)
        priya = await a_contact(session, first)
        await link_contact(session, priya, "https://www.linkedin.com/in/priya-rao-7a6b5c")
        one = await record(session, first, contact_id=priya)
        two = await record(session, second, contact_id=priya)
        done = await take(session, reading())
        ids = {r.id for r in await requests(session)}
        assert done.outcome == "ambiguous"
        assert set(done.candidate_ids) == ids == {one.id, two.id}
        assert {r.status for r in await requests(session)} == {"pending"}


async def test_US2_AS5_an_unknown_person_is_unmatched_and_changes_nothing(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await record(session, job_id, contact_id=priya)
        done = await take(session, reading(name="Dana Fernandes", link=None))
        assert done.outcome == "unmatched"
        assert [r.status for r in await requests(session)] == ["pending"]
        stored = await session.scalar(select(ConnectionAcceptanceRow))
        assert stored is not None
        assert stored.outcome == "unmatched"


async def test_SC003_reading_the_same_email_again_changes_nothing(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await record(session, job_id, contact_id=priya)
        await take(session, reading(name="Priya Rao", link=None))
        again = await take(session, reading(name="Priya Rao", link=None), NOW + timedelta(days=1))
        assert again.outcome == "unchanged"
        count = await session.scalar(select(func.count()).select_from(ConnectionAcceptanceRow))
        assert count == 1


async def test_SC002_only_pending_requests_are_matched(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await record(session, job_id, contact_id=priya)
        await take(session, reading(link=None))
        later = await take(session, reading(link=None, message_id="m-2"))
        assert later.outcome == "unmatched"  # the request is already Accepted


async def test_US2_AS6_undo_returns_the_request_to_pending(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await record(session, job_id, contact_id=priya)
        done = await take(session, reading(link=None))
        assert done.request_id is not None
        await undo_status(SqlAcceptanceStore(session), done.request_id, NOW + timedelta(days=1))
        await session.commit()
        [row] = await requests(session)
        assert row.status == "pending"
        assert row.accepted_on is None
        assert row.acceptance_id is None
        assert row.undo_until is None


async def test_R4_undo_is_refused_after_seven_days(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    from hiretitan.connections.application.acceptances import UndoError

    async with sessions() as session:
        job_id = await a_job(session)
        priya = await a_contact(session, job_id)
        await record(session, job_id, contact_id=priya)
        done = await take(session, reading(link=None))
        assert done.request_id is not None
        with pytest.raises(UndoError):
            await undo_status(SqlAcceptanceStore(session), done.request_id, NOW + timedelta(days=8))
