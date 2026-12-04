"""005 T021: marking a request Accepted or Gave up by hand, Keep waiting, and Undo (FR-006, FR-007,
FR-009; US3 AS2-AS4; SC-008). Real PostgreSQL, synthetic data. Nothing is sent."""

from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.integration.connections.test_record_request import (
    NOW,
    TODAY,
    a_contact,
    a_job,
    record,
    requests,
)

from hiretitan.connections.application.notices import list_notices
from hiretitan.connections.application.requests import (
    RequestError,
    keep_waiting,
    set_status,
    undo,
)
from hiretitan.connections_wiring import SqlNoticeStore


async def a_request(session: AsyncSession) -> UUID:
    job_id = await a_job(session)
    priya = await a_contact(session, job_id)
    return (await record(session, job_id, contact_id=priya, sent_on=TODAY - timedelta(days=3))).id


async def test_US3_AS3_a_hand_marked_accepted_asks_for_the_message_like_an_email_one(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id = await a_request(session)
        store = SqlNoticeStore(session)
        view = await set_status(store, request_id, "accepted", NOW)
        await session.commit()
        assert (view.status, view.accepted_on) == ("accepted", TODAY)
        [notice] = await list_notices(store, TODAY)
        assert notice.kind == "accepted"


async def test_US3_AS4_gave_up_closes_the_request_on_today(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id = await a_request(session)
        await set_status(SqlNoticeStore(session), request_id, "gave_up", NOW)
        await session.commit()
        [row] = await requests(session)
        assert (row.status, row.closed_on) == ("gave_up", TODAY)


async def test_FR007_a_final_status_cannot_change(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id = await a_request(session)
        store = SqlNoticeStore(session)
        await set_status(store, request_id, "gave_up", NOW)
        with pytest.raises(RequestError) as refused:
            await set_status(store, request_id, "accepted", NOW)
        assert refused.value.reason == "not_allowed"


async def test_US3_AS2_keep_waiting_moves_the_reminder_a_week_on(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id = await a_request(session)
        await keep_waiting(SqlNoticeStore(session), request_id, TODAY)
        await session.commit()
        [row] = await requests(session)
        assert row.remind_on == TODAY + timedelta(days=7)


async def test_FR015_keep_waiting_is_only_for_a_pending_request(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id = await a_request(session)
        store = SqlNoticeStore(session)
        await set_status(store, request_id, "accepted", NOW)
        with pytest.raises(RequestError) as refused:
            await keep_waiting(store, request_id, TODAY)
        assert refused.value.reason == "not_allowed"


async def test_SC008_undo_restores_the_status_before_the_change(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id = await a_request(session)
        store = SqlNoticeStore(session)
        await set_status(store, request_id, "accepted", NOW)
        await set_status(store, request_id, "gave_up", NOW)
        view = await undo(store, request_id, NOW + timedelta(days=6))
        await session.commit()
        assert (view.status, view.accepted_on, view.closed_on) == ("accepted", TODAY, None)


async def test_FR006_undo_is_refused_after_seven_days_and_when_there_is_nothing(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        request_id = await a_request(session)
        store = SqlNoticeStore(session)
        with pytest.raises(RequestError) as nothing:
            await undo(store, request_id, NOW)
        assert nothing.value.reason == "nothing_to_undo"
        await set_status(store, request_id, "gave_up", NOW)
        with pytest.raises(RequestError) as late:
            await undo(store, request_id, NOW + timedelta(days=8))
        assert late.value.reason == "undo_expired"


async def test_FR006_a_messaged_request_is_undone_from_its_message(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    """Messaged came from a recorded message; its Undo is that record's, so the message and the
    request go back together."""
    async with sessions() as session:
        request_id = await a_request(session)
        store = SqlNoticeStore(session)
        await set_status(store, request_id, "accepted", NOW)
        [row] = await requests(session)
        row.status, row.messaged_on = "messaged", date(2026, 12, 1)
        await session.flush()
        with pytest.raises(RequestError) as refused:
            await undo(store, request_id, NOW)
        assert refused.value.reason == "nothing_to_undo"
