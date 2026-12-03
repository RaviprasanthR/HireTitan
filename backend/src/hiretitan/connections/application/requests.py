"""Recording a LinkedIn connection request the person sent for a job (005 FR-001..FR-006).

HireTitan never sends anything (constitution I). The recording itself is 004's outreach record
(``record_outreach``, channel ``connection_request``), so the job's status and Undo work as they do
for every other outreach; the wiring adds the Pending request with that record.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from hiretitan.drafts.application.sent import NewContact, SentError, SentStore, record_outreach


@dataclass(frozen=True, slots=True)
class RecordedRequest:
    id: UUID
    record_id: UUID
    job_state: str
    undo_until: datetime


@dataclass(frozen=True, slots=True)
class ContactView:
    id: UUID
    name: str
    role: str | None
    linkedin_url: str | None


@dataclass(frozen=True, slots=True)
class ConnectionView:
    """A request as the job page and the Connections tab show it (FR-018, FR-019)."""

    id: UUID
    job_id: UUID
    job_title: str
    company: str
    contact: ContactView | None  # None once the contact was deleted; the name is kept
    contact_name: str
    sent_on: date
    status: str
    accepted_on: date | None
    messaged_on: date | None
    closed_on: date | None
    undo_until: datetime | None
    outreach_record_id: UUID

    @property
    def last_change_on(self) -> date:
        return max(
            d for d in (self.sent_on, self.accepted_on, self.messaged_on, self.closed_on) if d
        )


class RequestError(Exception):
    def __init__(self, reason: str, message: str, ref: UUID | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.ref = ref  # the request already recorded, or the same-name contact to offer


class RequestStore(Protocol):
    async def open_request(self, job_id: UUID, contact_id: UUID) -> UUID | None: ...

    async def same_name_contact(self, job_id: UUID, name: str) -> UUID | None: ...

    async def for_record(self, record_id: UUID) -> UUID | None: ...

    async def views_for_job(self, job_id: UUID) -> list[ConnectionView] | None:
        """None when there is no such job."""
        ...


async def record_request(
    sent: SentStore,
    store: RequestStore,
    job_id: UUID,
    *,
    contact_id: UUID | None,
    new_contact: NewContact | None,
    add_company: bool,
    sent_on: date | None,
    today: date,
    now: datetime,
    recorded_by: str,
) -> RecordedRequest:
    if (contact_id is None) == (new_contact is None):
        raise RequestError("contact_or_new_contact", "Pick a contact or name a new one.")
    if sent_on is not None and sent_on > today:
        raise RequestError("date_in_future", "The date cannot be in the future.")
    if new_contact is not None:
        same = await store.same_name_contact(job_id, new_contact.name)
        if same is not None:
            raise RequestError(
                "same_name_contact", "A contact with that name is already listed.", same
            )
    if contact_id is not None:
        existing = await store.open_request(job_id, contact_id)
        if existing is not None:
            raise RequestError(
                "already_recorded", "A request to this person for this job is open.", existing
            )
    try:
        done = await record_outreach(
            sent,
            job_id,
            channel="connection_request",
            purpose=None,
            contact_id=contact_id,
            sent_on=sent_on,
            today=today,
            now=now,
            recorded_by=recorded_by,
            new_contact=new_contact,
            add_company=add_company,
        )
    except SentError as error:
        raise RequestError(error.reason, str(error)) from error
    request_id = await store.for_record(done.record_id)
    if request_id is None:  # the wiring adds it with the record; nothing else can be open
        raise RequestError("already_recorded", "A request to this person for this job is open.")
    return RecordedRequest(request_id, done.record_id, done.job_state, done.undo_until)
