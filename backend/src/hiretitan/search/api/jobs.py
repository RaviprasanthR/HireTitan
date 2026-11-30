"""Jobs endpoints (contracts/rest-api.md, "Jobs"): the lists, one job, restore, re-check, delete."""

from __future__ import annotations

import base64
import binascii
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.platform.clock import ClockPort
from hiretitan.platform.runtime.infra.runs_repo import RunsRepo
from hiretitan.platform.untrusted.sanitize import sanitize
from hiretitan.platform.untrusted.screen import screen
from hiretitan.platform.web.problems import ProblemError, problem
from hiretitan.search.api.models import (
    DecisionOut,
    InterviewSummaryOut,
    JobCardOut,
    JobCardPage,
    job_cards,
    with_resumes,
)
from hiretitan.search.application.interviews import InterviewInputError
from hiretitan.search.application.job_rules import check_recheckable, restore_skipped
from hiretitan.search.application.paste import PasteError, PasteInput, paste_job
from hiretitan.search.application.pipeline import (
    JobNotFoundError,
    PipelineDateError,
    PipelineRuleError,
    mark_applied,
    mark_inquired,
    undo_applied,
    undo_inquired,
)
from hiretitan.search.application.resume_choice import ResumeLookup, clear_for_job, record_on_mark
from hiretitan.search.application.search import RunQueue
from hiretitan.search.domain.job_state import IllegalJobTransitionError, JobState
from hiretitan.search.domain.normalize import normalize_job
from hiretitan.search.infra.interviews_repo import InterviewsRepo
from hiretitan.search.infra.job_ops import JobGoneError
from hiretitan.search.infra.job_ops import delete_job as remove_job
from hiretitan.search.infra.link_reader import PASTE, LinkRead
from hiretitan.search.infra.models import JobRow, JobSourceRow
from hiretitan.search.infra.paste_store import SqlPasteStore
from hiretitan.search.infra.pipeline_settings_repo import PipelineSettingsRepo
from hiretitan.search.infra.repos import (
    Cursor,
    DecisionsRepo,
    JobFilters,
    JobsRepo,
)
from hiretitan.search.workflow.recheck import RECHECK_WORKFLOW

DEFAULT_LIMIT = 25
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SearchJobsApiDeps:
    sessions: async_sessionmaker[AsyncSession]
    queue: RunQueue
    clock: ClockPort
    # Checks a stored resume file for the "Resume used" choice (feature 002f).
    resume_lookup: Callable[[AsyncSession], ResumeLookup]
    # What other features hold about a job goes with it when it is deleted (feature 002k). Each
    # runs inside the delete's transaction, so a failure rolls the delete back.
    job_cleanups: Sequence[Callable[[AsyncSession, UUID], Awaitable[None]]] = ()
    # url -> what the pasted-link reader found (004 US5); None: links are never read
    read_link: Callable[[str], Awaitable[LinkRead]] | None = None


DESCRIPTION_MIN = 200
DESCRIPTION_MAX = 30_000


class DescriptionIn(BaseModel):
    description: str = Field(max_length=200_000)


class DecisionHistoryOut(DecisionOut):
    created_at: datetime
    is_current: bool
    prompt_name: str | None
    prompt_version: str | None
    provider: str | None
    model: str | None


class AppliedIn(BaseModel):
    applied_on: date | None = None
    # Absent: the job keeps the resume it has. Present: the job's resume is set to this stored
    # file, or cleared for null (feature 002f, FR-001, FR-003).
    resume_file_id: UUID | None = None


class InquiredIn(BaseModel):
    inquired_on: date | None = None
    resume_file_id: UUID | None = None


class PasteIn(BaseModel):
    # Every field has a default so a missing one is reported by the use case, field by field.
    url: str = ""
    description: str = ""
    title: str | None = None
    company: str | None = None
    location: str | None = Field(default=None, max_length=500)
    link_only: bool = False  # 002m: only the link, title and company; the description later


class FromLinkIn(BaseModel):
    url: str = Field(max_length=2000)


class LinkJobOut(BaseModel):
    title: str | None
    company: str | None
    place: str | None
    description: str
    url: str
    signals: list[dict[str, Any]]


class FromLinkOut(BaseModel):
    status: Literal["read", "paste_needed"]
    job: LinkJobOut | None = None
    reason: str | None = None
    message: str | None = None


class JobDetailOut(JobCardOut):
    description: str
    city: str | None
    country: str | None
    skills_found: list[str]
    years_found: Decimal | None
    pay_text: str | None = None  # salary text as a confirmation gave it (004 FR-018)
    canonical_url: str | None
    injection_flags: list[dict[str, Any]]
    decision_history: list[DecisionHistoryOut]
    first_search_id: UUID | None


class PasteOut(JobDetailOut):
    merged_into: UUID | None


def _encode(cursor: Cursor) -> str:
    value = (
        cursor.sort_value.isoformat()
        if isinstance(cursor.sort_value, datetime)
        else cursor.sort_value
    )
    raw = json.dumps(
        {"v": value, "id": str(cursor.id), "t": isinstance(cursor.sort_value, datetime)}
    )
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode(token: str) -> Cursor:
    try:
        data = json.loads(base64.urlsafe_b64decode(token.encode()))
        value = datetime.fromisoformat(data["v"]) if data["t"] else str(data["v"])
        return Cursor(value, UUID(data["id"]))
    except (ValueError, KeyError, TypeError, binascii.Error) as error:
        raise ProblemError(422, "That page marker is not valid.") from error


def _rule(error: PipelineRuleError) -> ProblemError:
    return ProblemError(409, str(error), reason=error.reason)


def _not_found() -> ProblemError:
    return ProblemError(404, "That job does not exist.")


def create_search_jobs_router(deps: SearchJobsApiDeps) -> APIRouter:
    router = APIRouter(prefix="/jobs", tags=["jobs"])

    async def load(session: AsyncSession, job_id: UUID, *, deleted_ok: bool = False) -> JobRow:
        row = await JobsRepo(session).get(job_id)
        if row is None or (row.state == "deleted" and not deleted_ok):
            raise _not_found()
        return row

    async def record_resume(
        session: AsyncSession, job_id: UUID, body: AppliedIn | InquiredIn | None
    ) -> Any | None:
        """Record the "Resume used" choice of a mark, in the mark's own transaction (002f).

        Returns nothing when it is recorded or the request did not carry one. A refused file
        returns the 422 answer, after rolling the whole mark back."""
        if body is None or "resume_file_id" not in body.model_fields_set:
            return None  # absent: nothing changes, and a one-click mark behaves as before (FR-002)
        try:
            await record_on_mark(
                JobsRepo(session),
                deps.resume_lookup(session),
                InterviewsRepo(session),
                PipelineSettingsRepo(session),
                job_id,
                file_id=body.resume_file_id,
            )
        except InterviewInputError as error:
            await session.rollback()  # nothing is saved: the mark rolls back too
            return problem(
                422,
                str(error),
                errors=[{"field": e.field, "message": e.message} for e in error.errors],
            )
        return None

    async def detail(session: AsyncSession, row: JobRow) -> JobDetailOut:
        cards = await job_cards(session, [row])
        await with_resumes(session, cards)
        (card,) = cards
        history = [
            DecisionHistoryOut(
                outcome=d.outcome,
                decided_by=d.decided_by,
                reason=d.reason,
                created_at=d.created_at,
                is_current=d.is_current,
                prompt_name=d.prompt_name,
                prompt_version=d.prompt_version,
                provider=d.provider,
                model=d.model,
            )
            for d in await DecisionsRepo(session).history(row.id)
        ]
        first_search = await session.scalar(
            select(JobSourceRow.search_run_id)
            .where(JobSourceRow.job_id == row.id, JobSourceRow.search_run_id.is_not(None))
            .order_by(JobSourceRow.seen_at)
            .limit(1)
        )
        return JobDetailOut(
            **card.model_dump(),
            description=row.description,
            city=row.city,
            country=row.country,
            skills_found=list(row.skills_found),
            years_found=row.years_found,
            pay_text=row.pay_text,
            canonical_url=row.canonical_url,
            injection_flags=list(row.injection_flags),
            decision_history=history,
            first_search_id=first_search,
        )

    @router.get("")
    async def list_jobs(
        list: Literal["explore", "pipeline"] = "explore",
        source: str | None = None,
        company_id: UUID | None = None,
        work_mode: str | None = None,
        city: str | None = None,
        sort: Literal["newest", "company"] = "newest",
        limit: int = DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> JobCardPage:
        filters = JobFilters(
            state=list,
            source_kind=source,
            company_id=company_id,
            work_mode=work_mode,
            city=city,
            sort=sort,
        )
        async with deps.sessions() as session:
            page = await JobsRepo(session).page(
                filters, limit=limit, cursor=_decode(cursor) if cursor else None
            )
            cards = await job_cards(session, page.items)
            if list == "pipeline":
                await with_resumes(session, cards)
                latest = await InterviewsRepo(session).summaries([card.id for card in cards])
                for card in cards:
                    if card.id in latest:
                        card.interview = InterviewSummaryOut(
                            state=latest[card.id][0], round=latest[card.id][1]
                        )
            return JobCardPage(
                items=cards,
                next_cursor=_encode(page.next_cursor) if page.next_cursor else None,
            )

    @router.get("/{job_id}")
    async def read_job(job_id: UUID) -> JobDetailOut:
        async with deps.sessions() as session:
            return await detail(session, await load(session, job_id))

    @router.post("/{job_id}/restore")
    async def restore(job_id: UUID) -> JobDetailOut:
        async with deps.sessions() as session:
            await load(session, job_id)
            try:
                await restore_skipped(JobsRepo(session), job_id)
            except PipelineRuleError as error:
                raise _rule(error) from error
            await session.commit()
            return await detail(session, await load(session, job_id))

    @router.post("/{job_id}/recheck", status_code=202)
    async def recheck(job_id: UUID) -> dict[str, UUID]:
        async with deps.sessions() as session:
            row = await load(session, job_id)
            current = await DecisionsRepo(session).current(job_id)
            try:
                check_recheckable(JobState(row.state), current.decided_by if current else None)
            except PipelineRuleError as error:
                raise _rule(error) from error
            run = await RunsRepo(session).create(RECHECK_WORKFLOW, subject_id=job_id)
            await session.commit()
        await deps.queue.enqueue(run.id)
        return {"run_id": run.id}

    @router.post("/from-link", response_model=FromLinkOut)
    async def from_link(body: FromLinkIn) -> Any:
        """Read a pasted link for the person to add (004 FR-027..FR-029). Never a 5xx for a
        page that cannot be read: the answer is then "paste the description"."""
        unread = LinkRead(
            "paste_needed", reason="no_job_found", message=f"I couldn't read that link. {PASTE}"
        )
        if deps.read_link is None:
            return asdict(unread)
        try:
            return asdict(await deps.read_link(body.url))
        except Exception as error:  # the error's text may hold the link, which may hold a token
            log.warning("Could not read a pasted link: %s", type(error).__name__)
            return asdict(unread)

    @router.post("/paste", response_model=PasteOut, status_code=201)
    async def paste(body: PasteIn, response: Response) -> Any:
        async with deps.sessions() as session:
            try:
                result = await paste_job(
                    SqlPasteStore(session),
                    PasteInput(
                        body.url,
                        body.description,
                        body.title,
                        body.company,
                        body.location,
                        link_only=body.link_only,
                    ),
                    now=deps.clock.now(),
                )
            except PasteError as error:
                return problem(
                    422,
                    str(error),
                    errors=[{"field": e.field, "message": e.message} for e in error.errors],
                )
            await session.commit()
            job = await detail(session, await load(session, result.job_id))
        if result.merged_into is not None:
            response.status_code = 200
        return PasteOut(**job.model_dump(), merged_into=result.merged_into)

    @router.post("/{job_id}/applied", response_model=JobDetailOut)
    async def applied(job_id: UUID, body: AppliedIn | None = None) -> Any:
        today = deps.clock.now().date()
        async with deps.sessions() as session:
            await load(session, job_id)  # a deleted job is not found
            try:
                await mark_applied(
                    JobsRepo(session),
                    job_id,
                    today=today,
                    applied_on=body.applied_on if body else None,
                )
            except PipelineDateError as error:
                return problem(
                    422,
                    str(error),
                    errors=[{"field": "applied_on", "message": str(error)}],
                )
            except PipelineRuleError as error:
                raise _rule(error) from error
            except JobNotFoundError as error:
                raise _not_found() from error
            except IllegalJobTransitionError as error:
                raise ProblemError(409, str(error)) from error
            if (refused := await record_resume(session, job_id, body)) is not None:
                return refused
            await session.commit()
            return await detail(session, await load(session, job_id))

    @router.delete("/{job_id}/applied", response_model=JobDetailOut)
    async def undo(job_id: UUID) -> JobDetailOut:
        async with deps.sessions() as session:
            row = await load(session, job_id)
            if row.state != JobState.applied:  # checked before the interview data is cleared
                raise _rule(PipelineRuleError("not_applied", "This job is not marked as applied."))
            await clear_for_job(JobsRepo(session), InterviewsRepo(session), job_id)  # FR-008
            await undo_applied(JobsRepo(session), job_id)
            await session.commit()
            return await detail(session, await load(session, job_id))

    @router.post("/{job_id}/inquired", response_model=JobDetailOut)
    async def inquired(job_id: UUID, body: InquiredIn | None = None) -> Any:
        today = deps.clock.now().date()
        async with deps.sessions() as session:
            await load(session, job_id)
            try:
                await mark_inquired(
                    JobsRepo(session),
                    job_id,
                    today=today,
                    inquired_on=body.inquired_on if body else None,
                )
            except PipelineDateError as error:
                return problem(
                    422,
                    str(error),
                    errors=[{"field": "inquired_on", "message": str(error)}],
                )
            except PipelineRuleError as error:
                raise _rule(error) from error
            except JobNotFoundError as error:
                raise _not_found() from error
            except IllegalJobTransitionError as error:
                raise ProblemError(409, str(error)) from error
            if (refused := await record_resume(session, job_id, body)) is not None:
                return refused
            await session.commit()
            return await detail(session, await load(session, job_id))

    @router.delete("/{job_id}/inquired", response_model=JobDetailOut)
    async def undo_inquiry(job_id: UUID) -> JobDetailOut:
        async with deps.sessions() as session:
            row = await load(session, job_id)
            if row.state != JobState.inquired:  # checked before the interview data is cleared
                raise _rule(
                    PipelineRuleError("not_inquired", "This job is not marked as inquired.")
                )
            await clear_for_job(JobsRepo(session), InterviewsRepo(session), job_id)  # FR-008
            await undo_inquired(JobsRepo(session), job_id)
            await session.commit()
            return await detail(session, await load(session, job_id))

    @router.delete("/{job_id}", status_code=204)
    async def delete_job(job_id: UUID) -> Response:
        async with deps.sessions() as session:
            try:
                await remove_job(session, job_id, deps.job_cleanups)
            except JobGoneError as error:
                raise _not_found() from error
            except IllegalJobTransitionError as error:
                raise ProblemError(409, str(error)) from error
            await session.commit()
        return Response(status_code=204)

    @router.put("/{job_id}/description", response_model=JobDetailOut)
    async def put_description(job_id: UUID, body: DescriptionIn) -> Any:
        """The person pastes the posting's text, for a job found without it (feature 002k)."""
        cleaned = sanitize(body.description)
        if cleaned.truncated is not None or len(cleaned.text) > DESCRIPTION_MAX:
            raise ProblemError(
                422, f"The description must be at most {DESCRIPTION_MAX} characters."
            )
        if len(cleaned.text) < DESCRIPTION_MIN:
            raise ProblemError(
                422, f"The description must be at least {DESCRIPTION_MIN} characters."
            )
        flags = [
            {
                "rule_id": f.rule_id,
                "severity": f.severity,
                "excerpt": f.excerpt,
                "location": f.location,
            }
            for f in screen(cleaned.text)
        ]
        async with deps.sessions() as session:
            row = await load(session, job_id)
            # what the new text asks for, as when a job is pasted; skills found earlier are kept
            facts = normalize_job(
                title=row.title,
                url="https://pasted.invalid/",
                location_text=row.location_text,
                posted_at=None,
                description=cleaned.text,
                requisition_id=None,
                stack_keywords=(),
            )
            skills = tuple(dict.fromkeys([*row.skills_found, *facts.skills_found]))
            await JobsRepo(session).set_description(
                job_id,
                description=cleaned.text,
                skills_found=skills,
                years_found=facts.years_found if facts.years_found is not None else row.years_found,
                injection_flags=flags,
            )
            await session.commit()
            await session.refresh(row)
            return await detail(session, row)

    return router
