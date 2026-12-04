"""Home notices for connection requests and acceptance emails, and how the person settles them
(005 FR-011, FR-014, research R8). Notices are computed from the data, never stored, so they
cannot drift from it. Reminders (``waiting``, ``accepted_stale``) follow FR-015 and FR-016."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from hiretitan.connections.application.acceptances import AcceptanceStore, change_to
from hiretitan.connections.application.requests import (
    ChangeStore,
    ConnectionView,
    RequestError,
    RequestStore,
    record_request,
)
from hiretitan.drafts.application.sent import NewContact, SentStore

OPEN_OUTCOMES = ("ambiguous", "unmatched")


class NoticeError(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class OpenAcceptance:
    id: UUID
    name: str
    headline: str | None
    outcome: str
    received_at: datetime
    profile_slug: str | None
    candidate_ids: tuple[UUID, ...] = ()
    candidates: list[ConnectionView] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Notice:
    kind: str  # accepted | accepted_stale | waiting | acceptance
    connection: ConnectionView | None = None
    acceptance: OpenAcceptance | None = None


class NoticeStore(AcceptanceStore, ChangeStore, Protocol):
    async def accepted_unasked(self, today: date) -> list[ConnectionView]:
        """Accepted 7 days ago or less, the message not yet asked about (FR-014)."""
        ...

    async def accepted_stale(self, today: date) -> list[ConnectionView]:
        """Accepted more than 7 days ago with no message, not yet asked again (FR-016)."""
        ...

    async def waiting(self, today: date) -> list[ConnectionView]:
        """Pending more than 7 days and due to remind (FR-015, SC-004)."""
        ...

    async def open_acceptances(self) -> list[OpenAcceptance]:
        """Ambiguous and unmatched readings not yet settled, newest first, with their candidates."""
        ...

    async def get_acceptance(self, acceptance_id: UUID) -> OpenAcceptance | None: ...

    async def set_outcome(self, acceptance_id: UUID, outcome: str) -> None: ...

    async def mark_asked(self, request_id: UUID, kind: str, now: datetime) -> bool: ...


async def list_notices(store: NoticeStore, today: date) -> list[Notice]:
    return [
        *(Notice("acceptance", acceptance=a) for a in await store.open_acceptances()),
        *(Notice("accepted", connection=c) for c in await store.accepted_unasked(today)),
        *(Notice("accepted_stale", connection=c) for c in await store.accepted_stale(today)),
        *(Notice("waiting", connection=c) for c in await store.waiting(today)),
    ]


async def answer_notice(store: NoticeStore, request_id: UUID, kind: str, now: datetime) -> None:
    if kind not in ("accepted", "accepted_stale"):
        raise NoticeError("invalid_kind", "That notice cannot be answered this way.")
    if not await store.mark_asked(request_id, kind, now):
        raise NoticeError("not_found", "That request does not exist.")


async def _open(store: NoticeStore, acceptance_id: UUID) -> OpenAcceptance:
    found = await store.get_acceptance(acceptance_id)
    if found is None:
        raise NoticeError("not_found", "That acceptance does not exist.")
    if found.outcome not in OPEN_OUTCOMES:
        raise NoticeError("already_resolved", "That acceptance is already settled.")
    return found


async def _accept(
    store: NoticeStore, found: OpenAcceptance, request_id: UUID, now: datetime
) -> ConnectionView:
    await change_to(store, request_id, "accepted", found.received_at.date(), now, found.id)
    if found.profile_slug is not None:
        await store.save_profile_link(request_id, found.profile_slug)
    await store.set_outcome(found.id, "resolved")
    view = await store.view(request_id)
    assert view is not None
    return view


async def resolve_with_candidate(
    store: NoticeStore, acceptance_id: UUID, connection_id: UUID, now: datetime
) -> ConnectionView:
    found = await _open(store, acceptance_id)
    current = await store.dates_of(connection_id)
    if connection_id not in found.candidate_ids or current is None or current.status != "pending":
        raise NoticeError("not_a_candidate", "That request is not one this email could be for.")
    return await _accept(store, found, connection_id, now)


async def resolve_for_job(
    store: NoticeStore,
    sent: SentStore,
    requests: RequestStore,
    acceptance_id: UUID,
    job_id: UUID,
    *,
    contact_id: UUID | None,
    new_contact: NewContact | None,
    add_company: bool,
    now: datetime,
) -> ConnectionView:
    """ "Record it for a job": a request that was never recorded, made now from the email, then
    Accepted on the email's date. With no contact named, the person in the email is the contact."""
    found = await _open(store, acceptance_id)
    if contact_id is None and new_contact is None:
        link = None if found.profile_slug is None else _profile_url(found.profile_slug)
        new_contact = NewContact(found.name[:120], None, link)
    day = found.received_at.date()
    done = await record_request(
        sent,
        requests,
        job_id,
        contact_id=contact_id,
        new_contact=new_contact,
        add_company=add_company,
        sent_on=min(day, now.date()),
        today=now.date(),
        now=now,
        recorded_by="job_page",
    )
    return await _accept(store, found, done.id, now)


async def dismiss(store: NoticeStore, acceptance_id: UUID) -> None:
    found = await _open(store, acceptance_id)
    await store.set_outcome(found.id, "dismissed")


def _profile_url(slug: str) -> str:
    return f"https://www.linkedin.com/in/{slug}"


__all__ = [
    "Notice",
    "NoticeError",
    "NoticeStore",
    "OpenAcceptance",
    "RequestError",
    "answer_notice",
    "dismiss",
    "list_notices",
    "resolve_for_job",
    "resolve_with_candidate",
]
