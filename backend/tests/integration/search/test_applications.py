"""004 T010: a confirmation becomes an applied job (FR-013..FR-016, FR-019, SC-005; US1 AS1, AS2,
AS5, AS6; edge cases two jobs, hidden, deleted, read twice). Synthetic data only."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from climb.search.application.applications import (
    ApplicationInput,
    ChangedSinceError,
    record_application,
    resolve_application,
    undo_application,
)
from climb.search.infra.applications_store import SqlApplicationStore
from climb.search.infra.models import (
    CompanyRow,
    JobRow,
    JobSourceRow,
    PossibleDuplicateRow,
    RelevanceDecisionRow,
)
from climb.search.infra.repos import JobsRepo

NOW = datetime(2026, 11, 28, 9, tzinfo=UTC)
APPLIED = date(2026, 11, 27)
LINK = "https://www.linkedin.com/jobs/view/4123456789/"


def confirmation(**over: object) -> ApplicationInput:
    fields: dict[str, object] = {
        "company": "Acme",
        "title": "Software Engineer",
        "place": "India (Remote)",
        "applied_on": APPLIED,
        "applied_via": "linkedin",
        "link": LINK,
        "ats_vendor": "linkedin",
        "requisition_id": "4123456789",
    }
    fields.update(over)
    return ApplicationInput(**fields)  # type: ignore[arg-type]


async def add_job(
    session: AsyncSession, title: str, *, state: str = "explore", url: str | None = None
) -> UUID:
    job = await JobsRepo(session).add(
        company_name="Acme",
        title=title,
        first_seen_at=NOW,
        last_seen_at=NOW,
        description="d",
        state=state,
        canonical_url=url,
        applied_on=date(2026, 11, 1) if state == "applied" else None,
    )
    await session.commit()
    return job.id


async def job(session: AsyncSession, job_id: UUID) -> JobRow:
    row = await session.get(JobRow, job_id, populate_existing=True)
    assert row is not None
    return row


async def test_US1_AS1_no_match_creates_an_applied_job(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        outcome = await record_application(SqlApplicationStore(session), confirmation(), NOW)
        await session.commit()
        assert outcome.change == "created"
        assert outcome.job_id is not None
        row = await job(session, outcome.job_id)
        assert (row.state, row.applied_on, row.applied_via) == ("applied", APPLIED, "linkedin")
        assert (row.title, row.location_text, row.listed) == (
            "Software Engineer",
            "India (Remote)",
            True,
        )
        kinds = await session.scalars(
            select(JobSourceRow.kind).where(JobSourceRow.job_id == outcome.job_id)
        )
        assert list(kinds) == ["email_confirmation"]
        # FR-019: no rule or AI decision; FR-015: no company added
        decisions = await session.scalar(select(func.count()).select_from(RelevanceDecisionRow))
        assert decisions == 0
        assert await session.scalar(select(func.count()).select_from(CompanyRow)) == 0


async def test_US1_AS2_an_explore_job_moves_to_applied_without_a_second_job(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        known = await add_job(session, "Software Engineer")
        outcome = await record_application(
            SqlApplicationStore(session), confirmation(link=None, requisition_id=None), NOW
        )
        await session.commit()
        assert (outcome.change, outcome.job_id) == ("moved", known)
        assert outcome.before["state"] == "explore"
        assert (await job(session, known)).applied_via == "linkedin"
        assert await session.scalar(select(func.count()).select_from(JobRow)) == 1


async def test_SC005_the_link_matches_whatever_the_title(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        known = await add_job(session, "SWE II (Platform)", url=LINK.rstrip("/"))
        outcome = await record_application(SqlApplicationStore(session), confirmation(), NOW)
        await session.commit()
        assert (outcome.change, outcome.job_id) == ("moved", known)
        assert await session.scalar(select(func.count()).select_from(JobRow)) == 1


async def test_US1_AS5_an_applied_job_keeps_its_earlier_date(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        known = await add_job(session, "Software Engineer", state="applied")
        outcome = await record_application(
            SqlApplicationStore(session), confirmation(link=None, pay_text="₹20L"), NOW
        )
        await session.commit()
        row = await job(session, known)
        assert outcome.change == "matched"
        assert row.applied_on == date(2026, 11, 1)
        assert row.pay_text == "₹20L"  # FR-018: filled when the job had none


async def test_EC_two_jobs_could_match_so_the_person_chooses(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        first = await add_job(session, "Software Engineer")
        second = await add_job(session, "Software Engineer.")
        store = SqlApplicationStore(session)
        outcome = await record_application(store, confirmation(link=None), NOW)
        assert outcome.change == "left_for_person"
        assert {i for i, _title in outcome.candidates} == {first, second}

        chosen = await resolve_application(store, confirmation(link=None), second, NOW)
        await session.commit()
        assert (chosen.change, chosen.job_id) == ("moved", second)
        assert (await job(session, first)).state == "explore"


async def test_FR013_a_weaker_match_is_a_new_job_offered_as_a_duplicate(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        await add_job(session, "Senior Software Engineering")
        outcome = await record_application(
            SqlApplicationStore(session),
            confirmation(link=None, title="Senior Software Engineer"),
            NOW,
        )
        await session.commit()
        assert outcome.change == "created"
        assert await session.scalar(select(func.count()).select_from(PossibleDuplicateRow)) == 1


@pytest.mark.parametrize("state", ["skipped", "deleted", "inquired"])
async def test_EC_hidden_deleted_or_inquired_jobs_become_applied(
    sessions: async_sessionmaker[AsyncSession], state: str
) -> None:
    async with sessions() as session:
        known = await add_job(session, "Other title", state="explore", url=LINK.rstrip("/"))
        row = await job(session, known)
        row.state = state
        row.inquired_on = APPLIED if state == "inquired" else None
        await session.commit()
        outcome = await record_application(SqlApplicationStore(session), confirmation(), NOW)
        await session.commit()
        assert (outcome.change, (await job(session, known)).state) == ("moved", "applied")
        assert (await job(session, known)).inquired_on is None


async def test_FR016_undo_puts_the_job_back_or_removes_it(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        store = SqlApplicationStore(session)
        known = await add_job(session, "Software Engineer")
        moved = await record_application(store, confirmation(link=None), NOW)
        created = await record_application(
            store, confirmation(company="Initech", title="Data Engineer", link=None), NOW
        )
        await session.commit()

        await undo_application(store, moved, confirmation(link=None))
        await undo_application(store, created, confirmation(link=None))
        await session.commit()
        assert (await job(session, known)).state == "explore"
        assert await session.get(JobRow, created.job_id) is None


async def test_FR016_undo_is_refused_when_the_job_changed_since(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        store = SqlApplicationStore(session)
        outcome = await record_application(store, confirmation(link=None), NOW)
        assert outcome.job_id is not None
        row = await job(session, outcome.job_id)
        row.applied_on = date(2026, 11, 20)  # the person corrected the date
        await session.commit()
        with pytest.raises(ChangedSinceError):
            await undo_application(store, outcome, confirmation(link=None))


async def test_FR019_a_job_with_a_channel_can_be_deleted(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    from climb.search.infra.job_ops import delete_job

    async with sessions() as session:
        outcome = await record_application(SqlApplicationStore(session), confirmation(), NOW)
        await session.commit()
        assert outcome.job_id is not None
        await delete_job(session, outcome.job_id)
        await session.commit()  # the via check would fail here if the channel stayed
        row = await job(session, outcome.job_id)
        assert (row.state, row.applied_on, row.applied_via) == ("deleted", None, None)


async def test_FR013_merging_keeps_the_stronger_date_with_its_channel(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    from climb.search.infra.job_ops import merge_pair

    async with sessions() as session:
        kept = await add_job(session, "Senior Software Engineering")
        await record_application(
            SqlApplicationStore(session),
            confirmation(link=None, title="Senior Software Engineer"),
            NOW,
        )
        await session.commit()
        pair = (await session.scalars(select(PossibleDuplicateRow))).one()
        assert pair.job_a_id == kept
        await merge_pair(session, pair.id, NOW)
        await session.commit()
        row = await job(session, kept)
        assert (row.state, row.applied_on, row.applied_via) == ("applied", APPLIED, "linkedin")
        loser = await job(session, pair.job_b_id)
        assert (loser.state, loser.applied_via) == ("deleted", None)


async def test_FR016_undo_keeps_a_created_job_the_person_worked_on(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    from climb.drafts.infra.models import OutreachDraftRow

    async with sessions() as session:
        store = SqlApplicationStore(session)
        outcome = await record_application(store, confirmation(link=None), NOW)
        assert outcome.job_id is not None
        session.add(
            OutreachDraftRow(
                job_id=outcome.job_id,
                kind="email",
                recipient_name="Priya Rao",
                recipient_kind="recruiter",
                recipient_key="priya rao",
                status="ready",
                text="Hi Priya",
            )
        )
        await session.commit()
        with pytest.raises(ChangedSinceError):
            await undo_application(store, outcome, confirmation(link=None))
        assert await session.get(JobRow, outcome.job_id) is not None


async def test_FR016_the_default_resume_alone_does_not_stop_undo(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    """The newest resume is attached to a job the moment it is applied (migration 0033). That
    automatic link is not work the person added, so Undo still removes a job created from a
    confirmation; a contact the person typed in is work, and keeps it."""
    from tests.fakes.resume_files import add_resume_file

    async with sessions() as session:
        store = SqlApplicationStore(session)
        await add_resume_file(session)
        outcome = await record_application(store, confirmation(link=None), NOW)
        await session.commit()
        assert outcome.job_id is not None
        has_resume = await session.scalar(
            text("SELECT resume_name FROM app.job_pipeline_details WHERE job_id = :j"),
            {"j": outcome.job_id},
        )
        assert has_resume == "Backend_2025.pdf"  # the default resume really was attached

        await undo_application(store, outcome, confirmation(link=None))
        await session.commit()
        assert await session.get(JobRow, outcome.job_id) is None

        kept = await record_application(
            store, confirmation(company="Initech", title="Data Engineer", link=None), NOW
        )
        await session.execute(
            text(
                "UPDATE app.job_pipeline_details SET contact_name = 'Priya Rao' WHERE job_id = :j"
            ),
            {"j": kept.job_id},
        )
        await session.commit()
        with pytest.raises(ChangedSinceError):
            await undo_application(
                store, kept, confirmation(company="Initech", title="Data Engineer", link=None)
            )


async def test_FR016_undo_puts_back_whether_the_job_was_listed(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with sessions() as session:
        store = SqlApplicationStore(session)
        known = await add_job(session, "Software Engineer")
        (await job(session, known)).listed = False
        await session.commit()
        moved = await record_application(store, confirmation(link=None), NOW)
        await session.commit()
        assert (await job(session, known)).listed is True

        await undo_application(store, moved, confirmation(link=None))
        await session.commit()
        row = await job(session, known)
        assert (row.state, row.listed) == ("explore", False)
