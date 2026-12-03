"""Outreach draft endpoints (contracts/rest-api.md, "Recipients" and "Outreach drafts").

Drafts are text for the person to copy. Nothing here, or anywhere in the app, sends them
(constitution I).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.drafts.application.ports import (
    ConfirmedProfile,
    ContactLookup,
    JobInfo,
    JobSource,
    ProfileFactsSource,
)
from hiretitan.drafts.application.sent import (
    NewContact,
    Purpose,
    SentError,
    SentStore,
    record_outreach,
    record_sent,
    undo_sent,
)
from hiretitan.drafts.domain.facts import drafting_facts
from hiretitan.drafts.domain.recipient import (
    KINDS,
    RecipientKind,
    clean_typed,
    kind_from_role,
    recipient_key,
)
from hiretitan.drafts.domain.resume_doc import strip_control
from hiretitan.drafts.infra.models import OutreachDraftRow, OutreachRecordRow
from hiretitan.drafts.infra.repos import DraftsRepo, KeywordsRepo, lock_job_drafts
from hiretitan.drafts.workflow.outreach import OUTREACH_WORKFLOW
from hiretitan.platform.clock import ClockPort, SystemClock
from hiretitan.platform.llm.infra.provider_status_repo import ProviderStatusRepo
from hiretitan.platform.llm.provider_status import MESSAGES
from hiretitan.platform.runtime.domain.run_state import RunStatus
from hiretitan.platform.runtime.infra.runs_repo import RunsRepo
from hiretitan.platform.runtime.runner import RunQueue
from hiretitan.platform.web.problems import ProblemError

CONNECTION_LIMIT = 200
TEXT_MAX = 2000
UNAVAILABLE = ("missing", "rejected", "out_of_credit")
PAUSE_TO_STATUS = {
    "key_missing": "missing",
    "key_rejected": "rejected",
    "out_of_credit": "out_of_credit",
}


@dataclass(frozen=True)
class DraftsApiDeps:
    sessions: async_sessionmaker[AsyncSession]
    queue: RunQueue
    jobs: JobSource
    profile: ProfileFactsSource
    contacts: ContactLookup
    provider: str = "openai"
    # 004: recording a draft the person sent; wired at the composition root
    sent: Callable[[AsyncSession], SentStore] | None = None
    clock: ClockPort = field(default_factory=SystemClock)


class RecipientContactOut(BaseModel):
    contact_id: UUID
    name: str
    role: str | None
    kind: RecipientKind


class RecipientsOut(BaseModel):
    contacts: list[RecipientContactOut]
    kinds: list[RecipientKind]


class RecipientOut(BaseModel):
    contact_id: UUID | None
    name: str
    role: str | None
    kind: RecipientKind


class CitedFactOut(BaseModel):
    id: str
    text: str


class SignalOut(BaseModel):
    rule_id: str
    severity: str
    excerpt: str


class DraftOut(BaseModel):
    id: UUID
    kind: Literal["connection_request", "referral_message", "email"]
    recipient: RecipientOut
    status: Literal["writing", "ready", "failed"]
    paused_reason: str | None
    text: str | None
    source: Literal["ai", "fallback"] | None
    edited: bool
    cited_facts: list[CitedFactOut]
    failure_reason: str | None
    chars: int
    over_limit: bool
    updated_at: datetime
    sent_on: date | None = None  # the person said they sent it (004 FR-026)
    ask_sent: bool = False  # show the one-time "Did you send it?" card (004 FR-020)


class DraftsOut(BaseModel):
    drafts: list[DraftOut]
    injection_signals: list[SignalOut]


class NewContactIn(BaseModel):
    name: str = Field(max_length=400)
    role: str | None = Field(default=None, max_length=400)
    linkedin_url: str | None = Field(default=None, max_length=1000)


class SentIn(BaseModel):
    purpose: Purpose | None = None  # an email: an application or a question (004 FR-022)
    contact_id: UUID | None = None
    new_contact: NewContactIn | None = None  # someone not yet a contact (004 FR-024)
    add_company: bool = False  # the person agreed to add the job's company to the list
    sent_on: date | None = None


class OutreachIn(BaseModel):
    """A LinkedIn message the person sent, recorded with no draft (005 R5)."""

    channel: Literal["linkedin_message"]
    contact_id: UUID | None = None
    sent_on: date | None = None


class SentOut(BaseModel):
    record_id: UUID
    job_state: str
    undo_until: datetime


class OutreachOut(BaseModel):
    id: UUID
    channel: str
    purpose: str | None
    sent_on: date
    contact_id: UUID | None
    draft_id: UUID | None
    undone: bool


class OutreachList(BaseModel):
    items: list[OutreachOut]


ASK_AFTER = timedelta(minutes=10)  # the same wait as the draft page's card
ASK_MAX = 3


class ToAskOut(BaseModel):
    draft_id: UUID
    job_id: UUID
    job_title: str
    company_name: str
    kind: str
    recipient_name: str | None
    recipient_contact_id: UUID | None  # recorded with the yes, so the person is not asked again


class ToAskList(BaseModel):
    items: list[ToAskOut]


_SENT_STATUS = {
    "not_found": 404,
    "undo_expired": 409,
    "changed_since": 409,
    "company_not_listed": 409,
    "already_recorded": 409,
}


def _sent_problem(error: SentError) -> ProblemError:
    return ProblemError(_SENT_STATUS.get(error.reason, 422), str(error), reason=error.reason)


class RecipientIn(BaseModel):
    contact_id: UUID | None = None
    name: str | None = Field(default=None, max_length=400)
    role: str | None = Field(default=None, max_length=400)


class DraftIn(BaseModel):
    kind: Literal["connection_request", "referral_message", "email"]
    recipient: RecipientIn
    recipient_kind: RecipientKind | None = None
    regenerate: bool = False


class DraftStarted(BaseModel):
    id: UUID
    status: Literal["writing"]


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=TEXT_MAX)


def _not_found(what: str = "job") -> ProblemError:
    return ProblemError(404, f"That {what} was not found.")


def injection_signals(stored: tuple[Any, ...]) -> list[SignalOut]:
    return [
        SignalOut(
            rule_id=str(s.get("rule_id", "")),
            severity=str(s.get("severity", "")),
            excerpt=str(s.get("excerpt", ""))[:200],
        )
        for s in stored
        if isinstance(s, dict)
    ]


async def paused_message(session: AsyncSession, provider: str, run_id: UUID | None) -> str | None:
    """Why a waiting draft is paused, in the provider's own words, when its run is paused."""
    if run_id is None:
        return None
    run = await RunsRepo(session).get(run_id)
    if run is None or run.state.status is not RunStatus.paused or run.state.pause_reason is None:
        return None
    status = PAUSE_TO_STATUS.get(run.state.pause_reason.value)
    stored = await ProviderStatusRepo(session).get(provider)
    if stored is not None and stored.message:
        return stored.message
    return MESSAGES.get(status or "") or "The AI is not available right now."


async def require_ai(session: AsyncSession, provider: str) -> None:
    """Refuse to start AI work when the provider is known to be down (spec FR-007)."""
    stored = await ProviderStatusRepo(session).get(provider)
    if stored is not None and stored.status in UNAVAILABLE:
        message = stored.message or MESSAGES.get(stored.status) or "The AI is not available."
        raise ProblemError(409, message, reason="ai_unavailable")


async def start_draft(
    deps: DraftsApiDeps, job_id: UUID, body: DraftIn
) -> DraftStarted | OutreachDraftRow:
    """Start writing a draft (or return the ready one when not asked to write it again).

    Shared by the draft endpoint and Mikasa's quick actions (002m). Raises ``ProblemError``.
    """
    job = await deps.jobs.get(job_id)
    if job is None:
        raise _not_found()
    contact_id: UUID | None = None
    if body.recipient.contact_id is not None:
        contact = await deps.contacts.get(body.recipient.contact_id)
        if contact is None or job.company_id is None or contact.company_id != job.company_id:
            raise _not_found("contact")
        contact_id, name, role = contact.id, contact.name, contact.role
    else:
        try:
            typed = clean_typed(body.recipient.name or "", body.recipient.role)
        except ValueError as error:
            raise ProblemError(422, str(error)) from error
        name, role = typed.name, typed.role
    kind: RecipientKind = body.recipient_kind or kind_from_role(role)
    key = recipient_key(contact_id, name)
    profile = await deps.profile.current()
    async with deps.sessions() as session:
        repo = DraftsRepo(session)
        await lock_job_drafts(session, job_id)
        existing = await repo.find(job_id, body.kind, key)
        if existing is not None and existing.status == "writing":
            raise ProblemError(
                409, "This draft is still being written.", reason="draft_in_progress"
            )
        if existing is not None and existing.status == "ready" and not body.regenerate:
            return existing
        if profile is None:
            raise ProblemError(
                409, "Finish your profile first, then write a draft.", reason="no_confirmed_profile"
            )
        await require_ai(session, deps.provider)
        row = await repo.start_writing(
            job_id,
            kind=body.kind,
            recipient_contact_id=contact_id,
            recipient_name=name,
            recipient_role=role,
            recipient_kind=kind,
            recipient_key=key,
        )
        run = await RunsRepo(session).create(OUTREACH_WORKFLOW, subject_id=row.id)
        await repo.set_run(row.id, run.id)
        await session.commit()
        draft_id = row.id
    await deps.queue.enqueue(run.id)
    return DraftStarted(id=draft_id, status="writing")


def create_drafts_router(deps: DraftsApiDeps) -> APIRouter:
    router = APIRouter(tags=["drafts"])

    async def load_job(job_id: UUID) -> JobInfo:
        job = await deps.jobs.get(job_id)
        if job is None:
            raise _not_found()
        return job

    async def to_out(
        session: AsyncSession, row: OutreachDraftRow, profile: ConfirmedProfile | None
    ) -> DraftOut:
        by_id = {f.id: f.text for f in drafting_facts(profile.view)} if profile else {}
        cited = [CitedFactOut(id=i, text=by_id[i]) for i in row.cited_fact_ids if i in by_id]
        paused = (
            await paused_message(session, deps.provider, row.run_id)
            if row.status == "writing"
            else None
        )
        text = row.text
        return DraftOut(
            id=row.id,
            kind=row.kind,
            recipient=RecipientOut(
                contact_id=row.recipient_contact_id,
                name=row.recipient_name,
                role=row.recipient_role,
                kind=row.recipient_kind,
            ),
            status=row.status,
            paused_reason=paused,
            text=text,
            source=row.source,
            edited=row.edited,
            cited_facts=cited,
            failure_reason=row.failure_reason,
            chars=len(text) if text else 0,
            over_limit=row.kind == "connection_request" and len(text or "") > CONNECTION_LIMIT,
            updated_at=row.updated_at,
            sent_on=row.sent_on,
            ask_sent=row.status == "ready" and row.sent_on is None and row.sent_asked_at is None,
        )

    @router.get("/jobs/{job_id}/recipients", response_model=RecipientsOut)
    async def recipients(job_id: UUID) -> RecipientsOut:
        job = await load_job(job_id)
        people = await deps.contacts.for_company(job.company_id) if job.company_id else []
        return RecipientsOut(
            contacts=[
                RecipientContactOut(
                    contact_id=c.id, name=c.name, role=c.role, kind=kind_from_role(c.role)
                )
                for c in people
            ],
            kinds=list(KINDS),
        )

    @router.get("/jobs/{job_id}/drafts", response_model=DraftsOut)
    async def list_drafts(job_id: UUID) -> DraftsOut:
        await load_job(job_id)
        profile = await deps.profile.current()
        async with deps.sessions() as session:
            rows = await DraftsRepo(session).list_for_job(job_id)
            stored = await KeywordsRepo(session).get(job_id)
            out = [await to_out(session, row, profile) for row in rows]
        signals = injection_signals(stored.injection_signals) if stored else []
        return DraftsOut(drafts=out, injection_signals=signals)

    @router.post("/jobs/{job_id}/drafts", response_model=None, status_code=202)
    async def create_draft(job_id: UUID, body: DraftIn, response: Response) -> Any:
        started = await start_draft(deps, job_id, body)
        if isinstance(started, DraftStarted):
            return started
        response.status_code = 200
        profile = await deps.profile.current()
        async with deps.sessions() as session:
            return await to_out(session, started, profile)

    @router.get("/drafts/{draft_id}", response_model=DraftOut)
    async def get_draft(draft_id: UUID) -> DraftOut:
        """One draft, for Mikasa's chat (002m quick actions) to show as it is written."""
        profile = await deps.profile.current()
        async with deps.sessions() as session:
            return await to_out(session, await load_draft(session, draft_id), profile)

    async def load_draft(session: AsyncSession, draft_id: UUID) -> OutreachDraftRow:
        row = await DraftsRepo(session).get(draft_id)
        if row is None:
            raise _not_found("draft")
        return row

    @router.put("/drafts/{draft_id}", response_model=DraftOut)
    async def edit_draft(draft_id: UUID, body: TextIn) -> DraftOut:
        profile = await deps.profile.current()
        async with deps.sessions() as session:
            row = await load_draft(session, draft_id)
            if row.status == "writing":
                raise ProblemError(
                    409, "This draft is still being written.", reason="draft_in_progress"
                )
            await DraftsRepo(session).save_edit(draft_id, strip_control(body.text))
            await session.commit()
            saved = await load_draft(session, draft_id)
            await session.refresh(saved)  # the server set updated_at
            return await to_out(session, saved, profile)

    @router.delete("/drafts/{draft_id}", status_code=204)
    async def remove_draft(draft_id: UUID) -> Response:
        async with deps.sessions() as session:
            await load_draft(session, draft_id)
            await DraftsRepo(session).remove(draft_id)
            await session.commit()
        return Response(status_code=204)

    def sent_store(session: AsyncSession) -> SentStore:
        if deps.sent is None:
            raise ProblemError(404, "Recording sent drafts is not available.", reason="not_found")
        return deps.sent(session)

    @router.post("/drafts/{draft_id}/sent", status_code=201)
    async def mark_sent(draft_id: UUID, body: SentIn) -> SentOut:
        """The person sent this draft themselves; HireTitan only records it (004 FR-021)."""
        now = deps.clock.now()
        async with deps.sessions() as session:
            try:
                done = await record_sent(
                    sent_store(session),
                    draft_id,
                    purpose=body.purpose,
                    contact_id=body.contact_id,
                    sent_on=body.sent_on,
                    today=now.date(),
                    now=now,
                    recorded_by="draft_page",
                    new_contact=NewContact(**body.new_contact.model_dump())
                    if body.new_contact
                    else None,
                    add_company=body.add_company,
                )
            except SentError as error:
                raise _sent_problem(error) from error
            await session.commit()
        return SentOut(
            record_id=done.record_id, job_state=done.job_state, undo_until=done.undo_until
        )

    @router.post("/drafts/{draft_id}/sent/ask-dismissed", status_code=204)
    async def dismiss_sent_question(draft_id: UUID) -> Response:
        """ "Not yet" on the "Did you send it?" card: it is never asked again (004 FR-020)."""
        async with deps.sessions() as session:
            row = await load_draft(session, draft_id)
            row.sent_asked_at = row.sent_asked_at or deps.clock.now()
            await session.commit()
        return Response(status_code=204)

    @router.get("/outreach/to-ask")
    async def outreach_to_ask() -> ToAskList:
        """Drafts to ask "Did you send it?" about in a new Mikasa conversation (004 FR-020): ready,
        not marked, never asked, written at least ten minutes ago. Newest first, at most three."""
        settled = deps.clock.now() - ASK_AFTER
        async with deps.sessions() as session:
            rows = list(
                await session.scalars(
                    select(OutreachDraftRow)
                    .where(
                        OutreachDraftRow.status == "ready",
                        OutreachDraftRow.sent_on.is_(None),
                        OutreachDraftRow.sent_asked_at.is_(None),
                        OutreachDraftRow.updated_at <= settled,
                    )
                    .order_by(OutreachDraftRow.updated_at.desc())
                    .limit(ASK_MAX)
                )
            )
        items = []
        for row in rows:
            job = await deps.jobs.get(row.job_id)
            if job is not None:
                items.append(
                    ToAskOut(
                        draft_id=row.id,
                        job_id=job.id,
                        job_title=job.title,
                        company_name=job.company_name,
                        kind=row.kind,
                        recipient_name=row.recipient_name,
                        recipient_contact_id=row.recipient_contact_id,
                    )
                )
        return ToAskList(items=items)

    @router.post("/outreach/{record_id}/undo")
    async def undo_outreach(record_id: UUID) -> Response:
        async with deps.sessions() as session:
            try:
                await undo_sent(sent_store(session), record_id, deps.clock.now())
            except SentError as error:
                raise _sent_problem(error) from error
            await session.commit()
        return Response(status_code=204)

    @router.post("/jobs/{job_id}/outreach", status_code=201)
    async def record_message(job_id: UUID, body: OutreachIn) -> SentOut:
        """The person sent a LinkedIn message themselves; HireTitan only records it (005 R5)."""
        now = deps.clock.now()
        async with deps.sessions() as session:
            try:
                done = await record_outreach(
                    sent_store(session),
                    job_id,
                    channel=body.channel,
                    purpose=None,
                    contact_id=body.contact_id,
                    sent_on=body.sent_on,
                    today=now.date(),
                    now=now,
                    recorded_by="job_page",
                )
            except SentError as error:
                raise _sent_problem(error) from error
            await session.commit()
        return SentOut(
            record_id=done.record_id, job_state=done.job_state, undo_until=done.undo_until
        )

    @router.get("/jobs/{job_id}/outreach")
    async def job_outreach(job_id: UUID) -> OutreachList:
        await load_job(job_id)
        async with deps.sessions() as session:
            rows = await session.scalars(
                select(OutreachRecordRow)
                .where(OutreachRecordRow.job_id == job_id)
                .order_by(OutreachRecordRow.sent_on.desc(), OutreachRecordRow.created_at.desc())
            )
            return OutreachList(
                items=[
                    OutreachOut(
                        id=r.id,
                        channel=r.channel,
                        purpose=r.purpose,
                        sent_on=r.sent_on,
                        contact_id=r.contact_id,
                        draft_id=r.draft_id,
                        undone=r.undone_at is not None,
                    )
                    for r in rows
                ]
            )

    return router
