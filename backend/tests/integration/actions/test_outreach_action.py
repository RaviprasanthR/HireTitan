"""004 T023: Mikasa's record_sent_draft (FR-020, FR-022) is the draft page's use case and has an
Undo. Real PostgreSQL, synthetic data. Nothing is sent."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.actions.outreach import SentDraftArgs, record_sent_draft, undo_record
from hiretitan.actions.registry import build_catalogue
from hiretitan.actions.spec import ActionContext, ActionError, Applied, ChangeView
from hiretitan.drafts.infra.models import OutreachDraftRow
from hiretitan.search.infra.models import JobRow
from hiretitan.search.infra.repos import JobsRepo

NOW = datetime(2026, 11, 28, 9, tzinfo=UTC)


async def draft_for_job(session: AsyncSession, kind: str) -> OutreachDraftRow:
    job = await JobsRepo(session).add(
        company_name="Acme",
        title="Backend Engineer",
        first_seen_at=NOW,
        last_seen_at=NOW,
        description="d",
        state="explore",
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
    return draft


def test_004_the_action_is_small_and_mirrors_the_page() -> None:
    spec = build_catalogue().get("record_sent_draft")
    assert spec is not None
    assert spec.kind == "small"
    assert spec.mirrors == ("POST /drafts/{draft_id}/sent",)


async def test_FR022_an_email_needs_its_purpose_then_is_recorded_and_undone(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        draft = await draft_for_job(session, "email")
        ctx = ActionContext(session=session, now=NOW)

        asked = await record_sent_draft(ctx, SentDraftArgs(draft=f"draft:{draft.id}"))
        assert isinstance(asked, ActionError)
        assert asked.reason == "purpose_needed"

        done = await record_sent_draft(
            ctx, SentDraftArgs(draft=f"draft:{draft.id}", purpose="application")
        )
        assert isinstance(done, Applied)
        assert done.after["state"] == "applied"
        await session.commit()

        view = ChangeView(
            done.target_kind, done.target_id, done.before, done.after, done.created_rows
        )
        await undo_record(ctx, view)
        await session.commit()
        job = await session.get(JobRow, draft.job_id, populate_existing=True)
        assert job is not None
        assert (job.state, job.applied_via) == ("explore", None)
