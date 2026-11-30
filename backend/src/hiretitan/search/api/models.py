"""Response shapes shared by the search endpoints: the job card and its decision and sources."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hiretitan.search.domain.resume_choice import ResumeChoice
from hiretitan.search.domain.role import short_role
from hiretitan.search.domain.source_tag import source_tag
from hiretitan.search.infra.interviews_repo import InterviewsRepo
from hiretitan.search.infra.models import (
    AlertSightingRow,
    JobRow,
    JobSourceRow,
    RelevanceDecisionRow,
)


class SourceOut(BaseModel):
    kind: str
    url: str
    # an email alert source says which site sent it and when (feature 002c, FR-019)
    site: str | None = None
    alert_date: datetime | None = None


STALE_AFTER = timedelta(days=30)  # FR-020


class DecisionOut(BaseModel):
    outcome: str
    decided_by: str
    reason: str


class InterviewSummaryOut(BaseModel):
    """The latest round of a pipeline job, for the Status column (feature 002e)."""

    state: str
    round: int


class ResumeChoiceOut(BaseModel):
    """The resume used for a pipeline job (feature 002f): ``chosen`` (a stored file), ``removed``
    (the file is gone and its name stays as a note), or ``none``."""

    state: Literal["chosen", "removed", "none"] = "none"
    resume_file_id: UUID | None = None
    name: str | None = None
    added_on: date | None = None


def resume_out(choice: ResumeChoice) -> ResumeChoiceOut:
    return ResumeChoiceOut(
        state=choice.state,
        resume_file_id=choice.resume_file_id,
        name=choice.name,
        added_on=choice.added_on,
    )


class JobCardOut(BaseModel):
    id: UUID
    title: str
    role: str  # short role: the AI's when it gave one, else the title cut down by rules
    company_name: str
    company_id: UUID | None = None  # None for a job pasted without a company on the list
    location_text: str | None
    work_mode: str | None
    posted_at: datetime | None
    first_seen_at: datetime
    state: str
    restored: bool
    sources: list[SourceOut]
    may_have_closed: bool = False  # an alert job whose posting date is over 30 days back (FR-020)
    decision: DecisionOut | None
    listed: bool
    applied_on: date | None
    inquired_on: date | None
    applied_via: str | None = None  # how the person applied (004 FR-017)
    inquired_via: str | None = None
    source_tag: str = "search"  # one colour-coded tag per row (004 FR-017a)
    interview: InterviewSummaryOut | None = None  # filled for the pipeline list only
    # the pipeline list, a job's page, a mark and a possible duplicate (feature 002f)
    resume: ResumeChoiceOut = Field(default_factory=ResumeChoiceOut)


class JobCardPage(BaseModel):
    items: list[JobCardOut]
    next_cursor: str | None = None


async def job_cards(session: AsyncSession, rows: Sequence[JobRow]) -> list[JobCardOut]:
    """Cards for the rows, with their sources and current decision in two queries."""
    ids = [row.id for row in rows]
    sources: dict[UUID, list[SourceOut]] = {}
    decisions: dict[UUID, DecisionOut] = {}
    if ids:
        found = await session.scalars(
            select(JobSourceRow).where(JobSourceRow.job_id.in_(ids)).order_by(JobSourceRow.seen_at)
        )
        latest_sighting: dict[UUID, AlertSightingRow] = {}
        for sighting in await session.scalars(
            select(AlertSightingRow)
            .where(AlertSightingRow.job_id.in_(ids))
            .order_by(AlertSightingRow.alert_date)
        ):
            latest_sighting[sighting.job_id] = sighting  # the newest alert wins
        for source in found:
            seen = latest_sighting.get(source.job_id) if source.kind == "email_alert" else None
            sources.setdefault(source.job_id, []).append(
                SourceOut(
                    kind=source.kind,
                    url=source.url,
                    site=seen.site if seen else None,
                    alert_date=seen.alert_date if seen else None,
                )
            )
        current = await session.scalars(
            select(RelevanceDecisionRow).where(
                RelevanceDecisionRow.job_id.in_(ids), RelevanceDecisionRow.is_current
            )
        )
        for decision in current:
            decisions[decision.job_id] = DecisionOut(
                outcome=decision.outcome, decided_by=decision.decided_by, reason=decision.reason
            )
    return [
        JobCardOut(
            id=row.id,
            title=row.title,
            role=row.role_short or short_role(row.title),
            company_name=row.company_name,
            company_id=row.company_id,
            location_text=row.location_text,
            work_mode=row.work_mode,
            posted_at=row.posted_at,
            first_seen_at=row.first_seen_at,
            state=row.state,
            restored=row.restored,
            sources=sources.get(row.id, []),
            may_have_closed=_may_have_closed(row, sources.get(row.id, [])),
            decision=decisions.get(row.id),
            listed=row.listed,
            applied_on=row.applied_on,
            inquired_on=row.inquired_on,
            applied_via=row.applied_via,
            inquired_via=row.inquired_via,
            source_tag=source_tag(
                row.applied_via,
                row.inquired_via,
                [source.kind for source in sources.get(row.id, [])],
            ),
        )
        for row in rows
    ]


async def with_resumes(session: AsyncSession, cards: Sequence[JobCardOut]) -> None:
    """Show each pipeline job's resume (feature 002f): one query for the whole set of cards."""
    found = await InterviewsRepo(session).resume_choices([card.id for card in cards])
    for card in cards:
        if card.id in found:
            card.resume = resume_out(found[card.id])


def _may_have_closed(row: JobRow, sources: Sequence[SourceOut]) -> bool:
    """An alert job whose posting date, as the alert gave it, is over 30 days old (FR-020)."""
    return (
        row.posted_at is not None
        and any(source.kind == "email_alert" for source in sources)
        and datetime.now(UTC) - row.posted_at > STALE_AFTER
    )
