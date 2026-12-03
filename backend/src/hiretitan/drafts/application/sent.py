"""The person sent a draft themselves and records it (feature 004, FR-020..FR-026, research R8).

HireTitan never sends anything (constitution I): this only notes that the person did. An email
draft is an application or a question (the person says which, FR-022); a referral message is a
LinkedIn message and a connection request a connection request, both inquiries (FR-023). A job
already applied keeps its state; the outreach is still kept on the job. Every record can be
undone for 7 days. Nothing here commits.

005 (R3): outreach can be recorded with no draft at all, such as a connection request sent without
a note; ``record_outreach`` is that entry point and ``record_sent`` calls it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final, Literal, Protocol
from uuid import UUID

UNDO_DAYS: Final = 7
CHANNEL_OF_KIND: Final = {
    "email": "email",
    "referral_message": "linkedin_message",
    "connection_request": "connection_request",
}
Purpose = Literal["application", "question"]


@dataclass(frozen=True, slots=True)
class SentDraft:
    id: UUID
    job_id: UUID
    kind: str
    sent_on: date | None = None  # already recorded as sent (an undo clears it)


@dataclass(frozen=True, slots=True)
class OutreachRecord:
    id: UUID
    job_id: UUID
    draft_id: UUID | None
    before: dict[str, Any]
    channel: str
    purpose: str | None
    sent_on: date
    undo_until: datetime
    undone: bool


@dataclass(frozen=True, slots=True)
class NewContact:
    name: str
    role: str | None = None
    linkedin_url: str | None = None


@dataclass(frozen=True, slots=True)
class Recorded:
    record_id: UUID
    job_state: str
    undo_until: datetime
    contact_id: UUID | None = None


class SentStore(Protocol):
    async def draft(self, draft_id: UUID) -> SentDraft | None: ...

    async def job_status(self, job_id: UUID) -> dict[str, Any] | None: ...

    async def set_job_status(self, job_id: UUID, state: str, day: date, via: str) -> None: ...

    async def restore_job_status(self, job_id: UUID, before: dict[str, Any]) -> None: ...

    async def add_record(
        self,
        *,
        job_id: UUID,
        draft: SentDraft | None,
        contact_id: UUID | None,
        channel: str,
        purpose: str | None,
        sent_on: date,
        recorded_by: str,
        before: dict[str, Any],
        undo_until: datetime,
    ) -> UUID: ...

    async def set_draft_sent(self, draft_id: UUID, sent_on: date | None) -> None: ...

    async def record(self, record_id: UUID) -> OutreachRecord | None: ...

    async def mark_undone(self, record_id: UUID, now: datetime) -> None: ...

    async def contact_for_job(
        self, job_id: UUID, contact: NewContact, *, add_company: bool
    ) -> UUID: ...


class SentError(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _target(channel: str, purpose: str | None, current: str) -> tuple[str, str] | None:
    """The state and channel the job moves to, or ``None`` when it keeps its state."""
    if current == "applied":
        return None
    if channel == "email" and purpose == "application":
        return "applied", "email"
    if current == "inquired":
        return None
    return "inquired", channel


def status_after(
    before: dict[str, Any], channel: str, purpose: str | None, day: date
) -> dict[str, Any]:
    """The job's status once the outreach is recorded (unchanged when it keeps its state)."""
    target = _target(channel, purpose, before["state"])
    if target is None:
        return before
    state, via = target
    return {
        "state": state,
        "applied_on": day.isoformat() if state == "applied" else None,
        "inquired_on": day.isoformat() if state == "inquired" else None,
        "applied_via": via if state == "applied" else None,
        "inquired_via": via if state == "inquired" else None,
    }


async def record_sent(
    store: SentStore,
    draft_id: UUID,
    *,
    purpose: Purpose | None,
    contact_id: UUID | None,
    sent_on: date | None,
    today: date,
    now: datetime,
    recorded_by: str,
    new_contact: NewContact | None = None,
    add_company: bool = False,
) -> Recorded:
    draft = await store.draft(draft_id)
    if draft is None:
        raise SentError("not_found", "That draft does not exist.")
    if draft.sent_on is not None:  # a double click, or the page and Mikasa both recording it
        raise SentError("already_recorded", "This draft is already recorded as sent.")
    recorded = await record_outreach(
        store,
        draft.job_id,
        channel=CHANNEL_OF_KIND[draft.kind],
        purpose=purpose,
        contact_id=contact_id,
        sent_on=sent_on,
        today=today,
        now=now,
        recorded_by=recorded_by,
        new_contact=new_contact,
        add_company=add_company,
        draft=draft,
    )
    await store.set_draft_sent(draft.id, sent_on or today)
    return recorded


async def record_outreach(
    store: SentStore,
    job_id: UUID,
    *,
    channel: str,
    purpose: Purpose | None,
    contact_id: UUID | None,
    sent_on: date | None,
    today: date,
    now: datetime,
    recorded_by: str,
    new_contact: NewContact | None = None,
    add_company: bool = False,
    draft: SentDraft | None = None,
) -> Recorded:
    """Record outreach the person sent, with or without a draft (005 FR-003..FR-005)."""
    if channel not in CHANNEL_OF_KIND.values():
        raise SentError("invalid_channel", "That is not a way HireTitan records outreach.")
    if new_contact is not None and contact_id is not None:
        raise SentError("contact_or_new_contact", "Pick a contact or name a new one, not both.")
    if channel == "email" and purpose is None:
        raise SentError("purpose_needed", "Was the email an application or a question?")
    if channel != "email":
        purpose = None
    day = sent_on or today
    if day > today:
        raise SentError("future_date", "The date cannot be in the future.")
    before = await store.job_status(job_id)
    if before is None:
        raise SentError("not_found", "That job does not exist.")
    if new_contact is not None:
        # FR-024: the person's own contact, added to the job's company (a same-name one is
        # reused); made only once every other check passed, so a refusal leaves nothing behind
        contact_id = await store.contact_for_job(job_id, new_contact, add_company=add_company)
    target = _target(channel, purpose, before["state"])
    if target is not None:
        await store.set_job_status(job_id, target[0], day, target[1])
    undo_until = now + timedelta(days=UNDO_DAYS)
    record_id = await store.add_record(
        job_id=job_id,
        draft=draft,
        contact_id=contact_id,
        channel=channel,
        purpose=purpose,
        sent_on=day,
        recorded_by=recorded_by,
        before=before,
        undo_until=undo_until,
    )
    return Recorded(record_id, target[0] if target else before["state"], undo_until, contact_id)


async def undo_sent(store: SentStore, record_id: UUID, now: datetime) -> None:
    record = await store.record(record_id)
    if record is None:
        raise SentError("not_found", "That record does not exist.")
    if record.undone:
        return
    if now > record.undo_until:
        raise SentError("undo_expired", "It is more than 7 days since this was recorded.")
    current = await store.job_status(record.job_id)
    after = status_after(record.before, record.channel, record.purpose, record.sent_on)
    if current is not None and record.before != after:
        if current != after:
            raise SentError(
                "changed_since",
                "The job was changed after this was recorded, so Undo would lose that change.",
            )
        await store.restore_job_status(record.job_id, record.before)
    if record.draft_id is not None:
        await store.set_draft_sent(record.draft_id, None)
    await store.mark_undone(record_id, now)
