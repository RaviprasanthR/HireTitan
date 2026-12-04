"""Connection request endpoints (feature 005, contracts/rest-api.md).

HireTitan never sends a connection request or a message (constitution I): these only record what
the person did on LinkedIn themselves.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.connections.application.notices import (
    Notice,
    NoticeError,
    NoticeStore,
    OpenAcceptance,
    answer_notice,
    dismiss,
    list_notices,
    resolve_for_job,
    resolve_with_candidate,
)
from hiretitan.connections.application.requests import (
    ConnectionView,
    RequestError,
    RequestStore,
    keep_waiting,
    record_request,
    set_status,
    undo,
)
from hiretitan.drafts.application.sent import NewContact, SentStore
from hiretitan.platform.clock import ClockPort, SystemClock
from hiretitan.platform.web.problems import ProblemError

Status = Literal["pending", "accepted", "messaged", "gave_up"]
_STATUS = {
    "not_found": 404,
    "company_not_listed": 409,
    "same_name_contact": 409,
    "already_recorded": 409,
    "already_resolved": 409,
    "not_a_candidate": 409,
    "not_allowed": 409,
    "nothing_to_undo": 409,
    "undo_expired": 409,
    "invalid_kind": 422,
}


@dataclass(frozen=True)
class ConnectionsApiDeps:
    sessions: async_sessionmaker[AsyncSession]
    sent: Callable[[AsyncSession], SentStore]
    store: Callable[[AsyncSession], RequestStore]
    notices: Callable[[AsyncSession], NoticeStore]
    clock: ClockPort = field(default_factory=SystemClock)


class ConnectionNewContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    role: str | None = Field(default=None, max_length=120)
    linkedin_url: str | None = Field(default=None, max_length=500)


class RecordIn(BaseModel):
    contact_ref: str | None = Field(default=None, max_length=60)
    new_contact: ConnectionNewContactIn | None = None
    add_company: bool = False
    sent_on: date | None = None


class RecordedOut(BaseModel):
    id: UUID
    status: Literal["pending"]
    job_state: str
    undo_until: datetime


class JobOut(BaseModel):
    ref: str
    title: str
    company: str


class ConnectionContactOut(BaseModel):
    ref: str
    name: str
    role: str | None
    linkedin_url: str | None


class ConnectionOut(BaseModel):
    id: UUID
    job: JobOut
    contact: ConnectionContactOut | None
    contact_name: str
    sent_on: date
    status: Status
    accepted_on: date | None
    messaged_on: date | None
    closed_on: date | None
    last_change_on: date
    days_since_change: int
    undo_until: datetime | None
    outreach_record_id: UUID


def connection_out(view: ConnectionView, today: date) -> ConnectionOut:
    changed = view.last_change_on
    return ConnectionOut(
        id=view.id,
        job=JobOut(ref=f"job:{view.job_id}", title=view.job_title, company=view.company),
        contact=None
        if view.contact is None
        else ConnectionContactOut(
            ref=f"contact:{view.contact.id}",
            name=view.contact.name,
            role=view.contact.role,
            linkedin_url=view.contact.linkedin_url,
        ),
        contact_name=view.contact_name,
        sent_on=view.sent_on,
        status=view.status,
        accepted_on=view.accepted_on,
        messaged_on=view.messaged_on,
        closed_on=view.closed_on,
        last_change_on=changed,
        days_since_change=(today - changed).days,
        undo_until=view.undo_until,
        outreach_record_id=view.outreach_record_id,
    )


class AcceptanceOut(BaseModel):
    id: UUID
    name: str
    headline: str | None
    outcome: Literal["ambiguous", "unmatched"]
    candidates: list[ConnectionOut]


class NoticeOut(BaseModel):
    kind: Literal["accepted", "accepted_stale", "waiting", "acceptance"]
    connection: ConnectionOut | None
    acceptance: AcceptanceOut | None


class StatusIn(BaseModel):
    status: Literal["accepted", "gave_up"]


class AnsweredIn(BaseModel):
    kind: Literal["accepted", "accepted_stale"]


class ResolveIn(BaseModel):
    connection_id: UUID | None = None
    job_ref: str | None = Field(default=None, max_length=60)
    contact_ref: str | None = Field(default=None, max_length=60)
    new_contact: ConnectionNewContactIn | None = None
    add_company: bool = False


def _acceptance_out(found: OpenAcceptance, today: date) -> AcceptanceOut:
    return AcceptanceOut(
        id=found.id,
        name=found.name,
        headline=found.headline,
        outcome="ambiguous" if found.outcome == "ambiguous" else "unmatched",
        candidates=[connection_out(c, today) for c in found.candidates],
    )


def _notice_out(notice: Notice, today: date) -> NoticeOut:
    return NoticeOut(
        kind=notice.kind,  # list_notices makes only these kinds
        connection=None if notice.connection is None else connection_out(notice.connection, today),
        acceptance=None if notice.acceptance is None else _acceptance_out(notice.acceptance, today),
    )


def _notice_problem(error: NoticeError) -> ProblemError:
    return ProblemError(_STATUS.get(error.reason, 404), str(error), reason=error.reason)


def _job_id(ref: str) -> UUID:
    kind, _, raw = ref.partition(":")
    try:
        if kind != "job":
            raise ValueError(kind)
        return UUID(raw)
    except ValueError as error:
        raise ProblemError(422, "That is not a job.", reason="invalid_ref") from error


def _contact_id(ref: str) -> UUID:
    kind, _, raw = ref.partition(":")
    try:
        if kind != "contact":
            raise ValueError(kind)
        return UUID(raw)
    except ValueError as error:
        raise ProblemError(422, "That is not a contact.", reason="invalid_ref") from error


def _problem(error: RequestError) -> ProblemError:
    extra: dict[str, str] = {}
    if error.ref is not None:
        key, prefix = (
            ("contact_ref", "contact:") if error.reason == "same_name_contact" else ("id", "")
        )
        extra[key] = f"{prefix}{error.ref}"
    return ProblemError(_STATUS.get(error.reason, 422), str(error), reason=error.reason, **extra)


def create_connections_router(deps: ConnectionsApiDeps) -> APIRouter:
    router = APIRouter(tags=["connections"])

    @router.post("/jobs/{job_id}/connections", status_code=201)
    async def record(job_id: UUID, body: RecordIn) -> RecordedOut:
        """The person sent a connection request on LinkedIn; record it (FR-001)."""
        if (body.contact_ref is None) == (body.new_contact is None):
            raise ProblemError(
                422, "Pick a contact or name a new one.", reason="contact_or_new_contact"
            )
        contact_id = _contact_id(body.contact_ref) if body.contact_ref else None
        now = deps.clock.now()
        async with deps.sessions() as session:
            try:
                done = await record_request(
                    deps.sent(session),
                    deps.store(session),
                    job_id,
                    contact_id=contact_id,
                    new_contact=NewContact(**body.new_contact.model_dump())
                    if body.new_contact
                    else None,
                    add_company=body.add_company,
                    sent_on=body.sent_on,
                    today=now.date(),
                    now=now,
                    recorded_by="job_page",
                )
            except RequestError as error:
                raise _problem(error) from error
            await session.commit()
        return RecordedOut(
            id=done.id, status="pending", job_state=done.job_state, undo_until=done.undo_until
        )

    @router.get("/jobs/{job_id}/connections")
    async def for_job(job_id: UUID) -> list[ConnectionOut]:
        async with deps.sessions() as session:
            views = await deps.store(session).views_for_job(job_id)
        if views is None:
            raise ProblemError(404, "That job does not exist.", reason="not_found")
        today = deps.clock.now().date()
        return [connection_out(view, today) for view in views]

    @router.get("/connections")
    async def all_connections(status: Status | None = None) -> list[ConnectionOut]:
        """Every recorded request across jobs, newest first, for the Connections tab (FR-018)."""
        async with deps.sessions() as session:
            views = await deps.store(session).views(status)
        today = deps.clock.now().date()
        return [connection_out(view, today) for view in views]

    @router.get("/connections/notices")
    async def notices() -> list[NoticeOut]:
        today = deps.clock.now().date()
        async with deps.sessions() as session:
            found = await list_notices(deps.notices(session), today)
        return [_notice_out(n, today) for n in found]

    @router.post("/connections/{request_id}/status")
    async def change_status(request_id: UUID, body: StatusIn) -> ConnectionOut:
        """The person marks a request Accepted or Gave up (FR-009), today, with Undo for 7 days."""
        now = deps.clock.now()
        async with deps.sessions() as session:
            try:
                view = await set_status(deps.notices(session), request_id, body.status, now)
            except RequestError as error:
                raise _problem(error) from error
            await session.commit()
        return connection_out(view, now.date())

    @router.post("/connections/{request_id}/keep-waiting")
    async def keep_waiting_on(request_id: UUID) -> ConnectionOut:
        """Hide the waiting notice for another 7 days (FR-015)."""
        today = deps.clock.now().date()
        async with deps.sessions() as session:
            try:
                view = await keep_waiting(deps.notices(session), request_id, today)
            except RequestError as error:
                raise _problem(error) from error
            await session.commit()
        return connection_out(view, today)

    @router.post("/connections/{request_id}/undo")
    async def undo_change(request_id: UUID) -> ConnectionOut:
        """Undo the request's last status change (FR-006)."""
        now = deps.clock.now()
        async with deps.sessions() as session:
            try:
                view = await undo(deps.notices(session), request_id, now)
            except RequestError as error:
                raise _problem(error) from error
            await session.commit()
        return connection_out(view, now.date())

    @router.post("/connections/{request_id}/notice-answered", status_code=204)
    async def notice_answered(request_id: UUID, body: AnsweredIn) -> None:
        async with deps.sessions() as session:
            try:
                await answer_notice(deps.notices(session), request_id, body.kind, deps.clock.now())
            except NoticeError as error:
                raise _notice_problem(error) from error
            await session.commit()

    @router.post("/connections/acceptances/{acceptance_id}/resolve")
    async def resolve(acceptance_id: UUID, body: ResolveIn) -> ConnectionOut:
        """Settle an acceptance the check could not match: pick the request it was for, or record
        it for a job (FR-011). The request becomes Accepted on the email's date."""
        if (body.connection_id is None) == (body.job_ref is None):
            raise ProblemError(422, "Pick a request or a job.", reason="connection_or_job")
        now = deps.clock.now()
        async with deps.sessions() as session:
            store = deps.notices(session)
            try:
                if body.connection_id is not None:
                    view = await resolve_with_candidate(
                        store, acceptance_id, body.connection_id, now
                    )
                else:
                    assert body.job_ref is not None
                    view = await resolve_for_job(
                        store,
                        deps.sent(session),
                        deps.store(session),
                        acceptance_id,
                        _job_id(body.job_ref),
                        contact_id=_contact_id(body.contact_ref) if body.contact_ref else None,
                        new_contact=NewContact(**body.new_contact.model_dump())
                        if body.new_contact
                        else None,
                        add_company=body.add_company,
                        now=now,
                    )
            except NoticeError as error:
                raise _notice_problem(error) from error
            except RequestError as error:
                raise _problem(error) from error
            await session.commit()
        return connection_out(view, now.date())

    @router.post("/connections/acceptances/{acceptance_id}/dismiss", status_code=204)
    async def dismiss_acceptance(acceptance_id: UUID) -> None:
        async with deps.sessions() as session:
            try:
                await dismiss(deps.notices(session), acceptance_id)
            except NoticeError as error:
                raise _notice_problem(error) from error
            await session.commit()

    return router
