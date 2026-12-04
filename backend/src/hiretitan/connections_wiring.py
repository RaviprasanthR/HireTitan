"""Composition root for connection tracking (005): the connections module's ports, implemented
with the search module's jobs and contacts and the drafts module's outreach records."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from hiretitan.connections.application.acceptances import AcceptanceReading, take_acceptance
from hiretitan.connections.application.notices import OPEN_OUTCOMES, OpenAcceptance
from hiretitan.connections.application.requests import ConnectionView, ContactView
from hiretitan.connections.domain.matching import Candidate
from hiretitan.connections.domain.status import WAIT, RequestDates, StatusChange
from hiretitan.connections.infra.models import ConnectionAcceptanceRow, ConnectionRequestRow
from hiretitan.connections.infra.repos import ConnectionRequestsRepo
from hiretitan.drafts.infra.models import OutreachRecordRow
from hiretitan.drafts_wiring import job_company_id
from hiretitan.mail.domain.acceptances import Acceptance
from hiretitan.search.domain.contacts import link_key, name_key
from hiretitan.search.infra.models import ContactRow, JobRow
from hiretitan.search.infra.repos import ContactsRepo


class SqlRequestStore:
    """``RequestStore`` (connections.application.requests)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def open_request(self, job_id: UUID, contact_id: UUID) -> UUID | None:
        row = await ConnectionRequestsRepo(self._session).open_for(job_id, contact_id)
        return None if row is None else row.id

    async def same_name_contact(self, job_id: UUID, name: str) -> UUID | None:
        job = await self._session.get(JobRow, job_id)
        if job is None:
            return None
        company_id = await job_company_id(self._session, job)
        if company_id is None:
            return None
        same = await ContactsRepo(self._session).find_by_name_key(company_id, name_key(name))
        return None if same is None else same.id

    async def for_record(self, record_id: UUID) -> UUID | None:
        row = await ConnectionRequestsRepo(self._session).for_record(record_id)
        return None if row is None else row.id

    async def views_for_job(self, job_id: UUID) -> list[ConnectionView] | None:
        job = await self._session.get(JobRow, job_id)
        if job is None or job.state == "deleted":
            return None
        return await _views(self._session, ConnectionRequestRow.job_id == job_id)

    async def views(self, status: str | None) -> list[ConnectionView]:
        if status is None:
            return await _views(self._session)
        return await _views(self._session, ConnectionRequestRow.status == status)


async def _views(session: AsyncSession, *conditions: ColumnElement[bool]) -> list[ConnectionView]:
    rows = await session.execute(
        select(ConnectionRequestRow, ContactRow, JobRow, OutreachRecordRow.undo_until)
        .join(OutreachRecordRow, OutreachRecordRow.id == ConnectionRequestRow.outreach_record_id)
        .join(JobRow, JobRow.id == ConnectionRequestRow.job_id)
        .outerjoin(ContactRow, ContactRow.id == ConnectionRequestRow.contact_id)
        .where(JobRow.state != "deleted", *conditions)  # a deleted job takes them away (FR-020)
        .order_by(ConnectionRequestRow.sent_on.desc(), ConnectionRequestRow.created_at.desc())
        .execution_options(populate_existing=True)
    )
    return [_view(request, contact, job, undo) for request, contact, job, undo in rows]


class SqlAcceptanceStore:
    """``AcceptanceStore`` and ``StatusStore`` (connections.application.acceptances)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _request(self, request_id: UUID) -> ConnectionRequestRow | None:
        return await self._session.get(
            ConnectionRequestRow, request_id, with_for_update=True, populate_existing=True
        )

    async def dates_of(self, request_id: UUID) -> RequestDates | None:
        row = await self._request(request_id)
        if row is None:
            return None
        return RequestDates(row.status, row.accepted_on, row.messaged_on, row.closed_on)

    async def apply_change(
        self,
        request_id: UUID,
        change: StatusChange,
        undo_until: datetime,
        acceptance_id: UUID | None,
    ) -> None:
        row = await self._request(request_id)
        if row is None:
            return
        row.status = change.status
        setattr(row, change.date_field, change.on)
        row.previous = dict(change.previous)
        row.undo_until = undo_until
        if acceptance_id is not None:
            row.acceptance_id = acceptance_id
        await self._session.flush()

    async def undoable(self, request_id: UUID) -> tuple[dict[str, str | None], datetime] | None:
        row = await self._request(request_id)
        if row is None or not row.previous or row.undo_until is None:
            return None
        return dict(row.previous), row.undo_until

    async def set_remind_on(self, request_id: UUID, on: date) -> None:
        row = await self._request(request_id)
        if row is not None:
            row.remind_on = on
            await self._session.flush()

    async def restore(self, request_id: UUID, previous: dict[str, str | None]) -> None:
        row = await self._request(request_id)
        if row is None:
            return
        ConnectionRequestsRepo.restore_previous(row)
        await self._session.flush()

    async def already_read(self, message_id: str) -> bool:
        found = await self._session.scalar(
            select(ConnectionAcceptanceRow.id).where(
                ConnectionAcceptanceRow.provider_message_id == message_id
            )
        )
        return found is not None

    async def pending_candidates(self) -> list[Candidate]:
        rows = await self._session.execute(
            select(
                ConnectionRequestRow.id, ConnectionRequestRow.contact_name, ContactRow.linkedin_url
            )
            .outerjoin(ContactRow, ContactRow.id == ConnectionRequestRow.contact_id)
            .where(ConnectionRequestRow.status == "pending")
            .order_by(ConnectionRequestRow.created_at)
        )
        return [Candidate(rid, name, link) for rid, name, link in rows]

    async def add_acceptance(
        self,
        reading: AcceptanceReading,
        slug: str | None,
        outcome: str,
        candidate_ids: list[UUID],
    ) -> UUID:
        row = ConnectionAcceptanceRow(
            mail_check_id=reading.mail_check_id,
            provider_message_id=reading.message_id,
            received_at=reading.received_at,
            name=reading.name[:200],
            headline=reading.headline[:300] if reading.headline else None,
            profile_slug=slug,
            outcome=outcome,
            candidate_ids=candidate_ids,
        )
        self._session.add(row)
        await self._session.flush()
        return row.id

    async def save_profile_link(self, request_id: UUID, slug: str) -> None:
        request = await self._session.get(ConnectionRequestRow, request_id)
        contact = (
            None
            if request is None or request.contact_id is None
            else await self._session.get(ContactRow, request.contact_id)
        )
        if contact is None or contact.linkedin_url:
            return
        url = f"https://www.linkedin.com/in/{slug}"
        taken = await ContactsRepo(self._session).find_by_link_key(
            contact.company_id, link_key(url)
        )
        if taken is None:  # one link per person at a company
            contact.linkedin_url = url
            contact.link_key = link_key(url)
            await self._session.flush()


class SqlNoticeStore(SqlAcceptanceStore):
    """``NoticeStore`` (connections.application.notices)."""

    async def accepted_unasked(self, today: date) -> list[ConnectionView]:
        return await _views(
            self._session,
            ConnectionRequestRow.status == "accepted",
            ConnectionRequestRow.message_asked_at.is_(None),
            ConnectionRequestRow.accepted_on >= today - WAIT,  # older ones get the stale notice
        )

    async def accepted_stale(self, today: date) -> list[ConnectionView]:
        return await _views(
            self._session,
            ConnectionRequestRow.status == "accepted",
            ConnectionRequestRow.stale_asked_at.is_(None),
            ConnectionRequestRow.accepted_on < today - WAIT,
        )

    async def waiting(self, today: date) -> list[ConnectionView]:
        return await _views(
            self._session,
            ConnectionRequestRow.status == "pending",
            ConnectionRequestRow.remind_on <= today,
            ConnectionRequestRow.sent_on < today - WAIT,
        )

    async def _open_rows(self, *conditions: ColumnElement[bool]) -> list[OpenAcceptance]:
        rows = await self._session.scalars(
            select(ConnectionAcceptanceRow)
            .where(*conditions)
            .order_by(ConnectionAcceptanceRow.received_at.desc())
            .execution_options(populate_existing=True)
        )
        found = []
        for row in rows:
            ids = tuple(row.candidate_ids)
            views = await _views(self._session, ConnectionRequestRow.id.in_(ids)) if ids else []
            found.append(
                OpenAcceptance(
                    row.id,
                    row.name,
                    row.headline,
                    row.outcome,
                    row.received_at,
                    row.profile_slug,
                    ids,
                    [v for v in views if v.status == "pending"],
                )
            )
        return found

    async def open_acceptances(self) -> list[OpenAcceptance]:
        return await self._open_rows(ConnectionAcceptanceRow.outcome.in_(OPEN_OUTCOMES))

    async def get_acceptance(self, acceptance_id: UUID) -> OpenAcceptance | None:
        found = await self._open_rows(ConnectionAcceptanceRow.id == acceptance_id)
        return found[0] if found else None

    async def set_outcome(self, acceptance_id: UUID, outcome: str) -> None:
        row = await self._session.get(ConnectionAcceptanceRow, acceptance_id, with_for_update=True)
        if row is not None:
            row.outcome = outcome
            await self._session.flush()

    async def mark_asked(self, request_id: UUID, kind: str, now: datetime) -> bool:
        row = await self._request(request_id)
        if row is None:
            return False
        if kind == "accepted_stale":
            row.stale_asked_at = now  # the last ask: the first one is settled with it
        row.message_asked_at = row.message_asked_at or now
        await self._session.flush()
        return True

    async def view(self, request_id: UUID) -> ConnectionView | None:
        found = await _views(self._session, ConnectionRequestRow.id == request_id)
        return found[0] if found else None


class SqlAcceptanceSink:
    """``AcceptanceSink`` (mail.application.ports): what the mail check hands over, taken inside
    the check's own transaction."""

    async def take(
        self,
        session: AsyncSession,
        *,
        message_id: str,
        mail_check_id: UUID,
        received_at: datetime,
        acceptance: Acceptance,
        now: datetime,
    ) -> str:
        reading = AcceptanceReading(
            message_id,
            mail_check_id,
            received_at,
            acceptance.name,
            acceptance.headline,
            acceptance.profile_link,
        )
        done = await take_acceptance(SqlAcceptanceStore(session), reading, now)
        return done.outcome


def _view(
    request: ConnectionRequestRow, contact: ContactRow | None, job: JobRow, record_undo: datetime
) -> ConnectionView:
    return ConnectionView(
        id=request.id,
        job_id=job.id,
        job_title=job.title,
        company=job.company_name,
        contact=None
        if contact is None
        else ContactView(contact.id, contact.name, contact.role, contact.linkedin_url),
        contact_name=request.contact_name,
        sent_on=request.sent_on,
        status=request.status,
        accepted_on=request.accepted_on,
        messaged_on=request.messaged_on,
        closed_on=request.closed_on,
        # a status change has its own Undo (R4); before any, Undo removes the recording
        undo_until=request.undo_until or record_undo,
        outreach_record_id=request.outreach_record_id,
    )
