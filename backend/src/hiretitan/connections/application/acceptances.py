"""Taking an acceptance email into a connection request (005 FR-011, SC-002, SC-003).

The email was read by a fixed reader (no AI). A Pending request that belongs to it becomes
Accepted on the email's date; several candidates or none are kept for the person to settle (T017).
Reading the same email again changes nothing. A status change can be undone for 7 days (R4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final, Protocol
from uuid import UUID

from hiretitan.connections.domain.matching import Candidate, matching_requests
from hiretitan.connections.domain.profiles import profile_slug
from hiretitan.connections.domain.status import (
    NotAllowed,
    RequestDates,
    StatusChange,
    change_status,
)

UNDO_WINDOW: Final = timedelta(days=7)


@dataclass(frozen=True, slots=True)
class AcceptanceReading:
    """What the reader took from one email: never its body (data-model.md)."""

    message_id: str
    mail_check_id: UUID | None
    received_at: datetime
    name: str
    headline: str | None
    profile_link: str | None


@dataclass(frozen=True, slots=True)
class AcceptanceResult:
    outcome: str  # matched, ambiguous, unmatched, unchanged
    acceptance_id: UUID | None = None
    request_id: UUID | None = None
    candidate_ids: tuple[UUID, ...] = ()


class UndoError(Exception):
    """Nothing to undo (``nothing_to_undo``), or its 7 days have passed (``undo_expired``)."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class StatusStore(Protocol):
    async def dates_of(self, request_id: UUID) -> RequestDates | None: ...

    async def apply_change(
        self,
        request_id: UUID,
        change: StatusChange,
        undo_until: datetime,
        acceptance_id: UUID | None,
    ) -> None: ...

    async def undoable(self, request_id: UUID) -> tuple[dict[str, str | None], datetime] | None:
        """The values before the last change and when its Undo ends; None when there is none."""
        ...

    async def restore(self, request_id: UUID, previous: dict[str, str | None]) -> None: ...


class AcceptanceStore(StatusStore, Protocol):
    async def already_read(self, message_id: str) -> bool: ...

    async def pending_candidates(self) -> list[Candidate]: ...

    async def add_acceptance(
        self,
        reading: AcceptanceReading,
        slug: str | None,
        outcome: str,
        candidate_ids: list[UUID],
    ) -> UUID: ...

    async def save_profile_link(self, request_id: UUID, slug: str) -> None:
        """Give the request's contact the profile link when it has none."""
        ...


async def change_to(
    store: StatusStore,
    request_id: UUID,
    to: str,
    on: date,
    now: datetime,
    acceptance_id: UUID | None = None,
) -> None:
    """One status change with its Undo; ``NotAllowed`` when FR-007 does not allow it."""
    current = await store.dates_of(request_id)
    if current is None:
        raise NotAllowed("There is no such request.")
    change = change_status(current, to, on)
    await store.apply_change(request_id, change, now + UNDO_WINDOW, acceptance_id)


async def undo_status(store: StatusStore, request_id: UUID, now: datetime) -> None:
    saved = await store.undoable(request_id)
    if saved is None:
        raise UndoError("nothing_to_undo", "There is nothing to undo.")
    if saved[1] < now:
        raise UndoError("undo_expired", "The 7 days to undo this have passed.")
    await store.restore(request_id, saved[0])


async def take_acceptance(
    store: AcceptanceStore, reading: AcceptanceReading, now: datetime
) -> AcceptanceResult:
    if await store.already_read(reading.message_id):
        return AcceptanceResult("unchanged")
    slug = profile_slug(reading.profile_link)
    found = matching_requests(slug, reading.name, await store.pending_candidates())
    if len(found) == 1:
        acceptance_id = await store.add_acceptance(reading, slug, "matched", [])
        await change_to(store, found[0], "accepted", reading.received_at.date(), now, acceptance_id)
        if slug is not None:
            await store.save_profile_link(found[0], slug)
        return AcceptanceResult("matched", acceptance_id, found[0])
    outcome = "ambiguous" if found else "unmatched"
    acceptance_id = await store.add_acceptance(reading, slug, outcome, found)
    return AcceptanceResult(outcome, acceptance_id, None, tuple(found))
