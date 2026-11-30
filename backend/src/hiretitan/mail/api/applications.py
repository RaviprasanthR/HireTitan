"""Applications a mail check recorded from confirmation emails (004 contracts/rest-api.md):
the list, the Home notice, Undo for 7 days, and choosing the job when two could match."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.mail.application.ports import (
    AlreadyResolvedError,
    ApplicationsPort,
    NotACandidateError,
    ReadingChangedSinceError,
    ReadingNotFoundError,
    UndoExpiredError,
)
from hiretitan.mail.infra.models import ApplicationReadingRow
from hiretitan.mail.infra.repos import ApplicationReadingsRepo
from hiretitan.platform.clock import ClockPort
from hiretitan.platform.web.problems import ProblemError


@dataclass(frozen=True)
class ApplicationsApiDeps:
    sessions: async_sessionmaker[AsyncSession]
    applications: ApplicationsPort
    clock: ClockPort


class CandidateOut(BaseModel):
    id: UUID
    title: str


class ApplicationOut(BaseModel):
    id: UUID
    platform: str
    company: str | None
    title: str | None
    applied_on: date | None
    change: str
    job_id: UUID | None
    candidates: list[CandidateOut]  # for left_for_person: the jobs it could be
    undo_until: datetime
    undone: bool
    received_at: datetime

    @classmethod
    def of(cls, row: ApplicationReadingRow) -> ApplicationOut:
        return cls(
            id=row.id,
            platform=row.platform,
            company=row.company,
            title=row.title,
            applied_on=row.applied_on,
            change=row.change,
            job_id=row.job_id,
            candidates=[CandidateOut(**c) for c in row.before.get("candidates", [])],
            undo_until=row.undo_until,
            undone=row.undone_at is not None,
            received_at=row.received_at,
        )


class ApplicationList(BaseModel):
    items: list[ApplicationOut]


class Notice(BaseModel):
    count: int


class UndoOut(BaseModel):
    job_id: UUID | None


class Resolve(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: UUID | None = None
    add_as_new: bool = False


class Resolved(BaseModel):
    job_id: UUID


def _problem(error: Exception) -> ProblemError:
    if isinstance(error, NotACandidateError):
        return ProblemError(
            422, "Choose one of the jobs this email could match.", reason="not_a_candidate"
        )
    if isinstance(error, ReadingNotFoundError):
        return ProblemError(404, "That application is not on the list.", reason="not_found")
    if isinstance(error, UndoExpiredError):
        return ProblemError(
            409,
            "It is more than 7 days since this was read, so it can no longer be undone.",
            reason="undo_expired",
        )
    if isinstance(error, ReadingChangedSinceError):
        return ProblemError(
            409,
            "The job was changed after this was read, so Undo would lose that change.",
            reason="changed_since",
        )
    return ProblemError(409, "This application is already settled.", reason="already_resolved")


def create_applications_router(deps: ApplicationsApiDeps) -> APIRouter:
    router = APIRouter(prefix="/mail/applications", tags=["mail"])

    @router.get("")
    async def list_applications(unseen: bool = Query(default=False)) -> ApplicationList:
        async with deps.sessions() as session:
            rows = await ApplicationReadingsRepo(session).list_recent(unseen_only=unseen)
            return ApplicationList(items=[ApplicationOut.of(r) for r in rows])

    @router.get("/notice")
    async def notice() -> Notice:
        async with deps.sessions() as session:
            return Notice(count=await ApplicationReadingsRepo(session).unseen_changes())

    @router.post("/seen", status_code=204)
    async def seen() -> Response:
        async with deps.sessions() as session:
            await ApplicationReadingsRepo(session).mark_all_seen(deps.clock.now())
            await session.commit()
        return Response(status_code=204)

    @router.post("/{reading_id}/undo")
    async def undo(reading_id: UUID) -> UndoOut:
        try:
            job_id = await deps.applications.undo(reading_id, deps.clock.now())
        except (ReadingNotFoundError, UndoExpiredError, ReadingChangedSinceError) as error:
            raise _problem(error) from error
        return UndoOut(job_id=job_id)

    @router.post("/{reading_id}/resolve")
    async def resolve(reading_id: UUID, body: Resolve) -> Resolved:
        if (body.job_id is None) == (not body.add_as_new):
            raise ProblemError(422, "Choose a job or add it as new.", reason="job_or_add_as_new")
        try:
            job_id = await deps.applications.resolve(reading_id, body.job_id, deps.clock.now())
        except (ReadingNotFoundError, AlreadyResolvedError, NotACandidateError) as error:
            raise _problem(error) from error
        return Resolved(job_id=job_id)

    return router
