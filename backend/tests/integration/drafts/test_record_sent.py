"""004 T020: recording a draft the person sent themselves (FR-021..FR-023, FR-025; US3 AS2, AS4,
AS5). Real PostgreSQL; synthetic data only. Nothing is ever sent."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.drafts.application.sent import SentError, record_sent, undo_sent
from hiretitan.drafts.infra.models import OutreachDraftRow, OutreachRecordRow
from hiretitan.drafts_wiring import SqlSentStore
from hiretitan.search.infra.models import JobRow
from hiretitan.search.infra.repos import JobsRepo

NOW = datetime(2026, 11, 28, 9, tzinfo=UTC)
TODAY = NOW.date()


async def make(session: AsyncSession, kind: str, *, state: str = "explore") -> tuple[UUID, UUID]:
    job = await JobsRepo(session).add(
        company_name="Acme",
        title="Backend Engineer",
        first_seen_at=NOW,
        last_seen_at=NOW,
        description="d",
        state=state,
        applied_on=date(2026, 11, 1) if state == "applied" else None,
    )
    draft = OutreachDraftRow(
        job_id=job.id,
        kind=kind,
        recipient_name="Priya Rao",
        recipient_kind="recruiter",
        recipient_key="priya rao",
        status="ready",
        text="Hi Priya",
    )
    session.add(draft)
    await session.commit()
    return job.id, draft.id


async def job(session: AsyncSession, job_id: UUID) -> JobRow:
    row = await session.get(JobRow, job_id, populate_existing=True)
    assert row is not None
    return row


async def send(session: AsyncSession, draft_id: UUID, **over: object) -> object:
    fields: dict[str, object] = {
        "purpose": None,
        "contact_id": None,
        "sent_on": None,
        "today": TODAY,
        "now": NOW,
        "recorded_by": "draft_page",
    }
    fields.update(over)
    result = await record_sent(SqlSentStore(session), draft_id, **fields)  # type: ignore[arg-type]
    await session.commit()
    return result


async def test_US3_AS2_an_application_email_marks_the_job_applied_via_email(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id, draft_id = await make(session, "email")
        await send(session, draft_id, purpose="application")
        row = await job(session, job_id)
        draft = await session.get(OutreachDraftRow, draft_id, populate_existing=True)
        assert (row.state, row.applied_on, row.applied_via) == ("applied", TODAY, "email")
        assert draft is not None
        assert draft.sent_on == TODAY


async def test_US3_AS5_a_question_email_is_an_inquiry_and_an_email_needs_a_purpose(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id, draft_id = await make(session, "email")
        with pytest.raises(SentError) as caught:
            await send(session, draft_id)
        assert caught.value.reason == "purpose_needed"

        await send(session, draft_id, purpose="question")
        row = await job(session, job_id)
        assert (row.state, row.inquired_via) == ("inquired", "email")


async def test_US3_AS4_the_date_the_person_gives(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id, draft_id = await make(session, "connection_request")
        await send(session, draft_id, sent_on=TODAY - timedelta(days=1))
        row = await job(session, job_id)
        assert (row.state, row.inquired_on, row.inquired_via) == (
            "inquired",
            TODAY - timedelta(days=1),
            "connection_request",
        )
        with pytest.raises(SentError):
            await send(session, draft_id, sent_on=TODAY + timedelta(days=1))


async def test_FR023_an_applied_job_keeps_its_state_and_the_outreach_is_kept(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id, draft_id = await make(session, "referral_message", state="applied")
        result = await send(session, draft_id)
        row = await job(session, job_id)
        assert (row.state, row.applied_on) == ("applied", date(2026, 11, 1))
        record = await session.get(OutreachRecordRow, result.record_id)  # type: ignore[attr-defined]
        assert record is not None
        assert record.channel == "linkedin_message"


async def test_FR025_undo_puts_the_job_back_and_clears_the_mark(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id, draft_id = await make(session, "email")
        result = await send(session, draft_id, purpose="application")
        await undo_sent(SqlSentStore(session), result.record_id, NOW)  # type: ignore[attr-defined]
        await session.commit()
        row = await job(session, job_id)
        draft = await session.get(OutreachDraftRow, draft_id, populate_existing=True)
        assert (row.state, row.applied_via) == ("explore", None)
        assert draft is not None
        assert draft.sent_on is None


async def test_FR025_undo_after_7_days_or_after_a_change_is_refused(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        job_id, draft_id = await make(session, "email")
        result = await send(session, draft_id, purpose="application")
        store = SqlSentStore(session)
        with pytest.raises(SentError) as late:
            await undo_sent(store, result.record_id, NOW + timedelta(days=8))  # type: ignore[attr-defined]
        assert late.value.reason == "undo_expired"
        (await job(session, job_id)).applied_on = TODAY - timedelta(days=3)
        await session.commit()
        with pytest.raises(SentError) as changed:
            await undo_sent(store, result.record_id, NOW)  # type: ignore[attr-defined]
        assert changed.value.reason == "changed_since"


async def test_FR021_a_draft_is_recorded_once_until_undone(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        _job_id, draft_id = await make(session, "connection_request")
        first = await send(session, draft_id)
        with pytest.raises(SentError) as caught:
            await send(session, draft_id)  # a double click
        assert caught.value.reason == "already_recorded"
        await session.rollback()

        await undo_sent(SqlSentStore(session), first.record_id, NOW)  # type: ignore[attr-defined]
        await session.commit()
        await send(session, draft_id)  # after an undo it can be recorded again
