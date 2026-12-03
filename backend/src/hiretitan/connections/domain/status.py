"""The connection request state machine and its reminder dates (FR-007, FR-015, FR-016).

pending -> accepted | gave_up; accepted -> messaged | gave_up; messaged and gave_up are final
except by Undo, which restores ``previous`` (R4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

WAIT = timedelta(days=7)
ALLOWED: dict[str, frozenset[str]] = {
    "pending": frozenset({"accepted", "gave_up"}),
    "accepted": frozenset({"messaged", "gave_up"}),
}
DATE_FIELD = {"accepted": "accepted_on", "messaged": "messaged_on", "gave_up": "closed_on"}


class NotAllowed(ValueError):
    """The change is not one FR-007 allows from the current status."""


@dataclass(frozen=True)
class RequestDates:
    status: str
    accepted_on: date | None = None
    messaged_on: date | None = None
    closed_on: date | None = None


@dataclass(frozen=True)
class StatusChange:
    status: str
    date_field: str
    on: date
    previous: dict[str, str | None]  # JSON-ready, for the one-level Undo


def change_status(current: RequestDates, to: str, on: date) -> StatusChange:
    if to not in ALLOWED.get(current.status, frozenset()):
        raise NotAllowed(f"{current.status} cannot become {to}")
    previous = {
        "status": current.status,
        **{
            field: value.isoformat() if value else None
            for field, value in (
                ("accepted_on", current.accepted_on),
                ("messaged_on", current.messaged_on),
                ("closed_on", current.closed_on),
            )
        },
    }
    return StatusChange(status=to, date_field=DATE_FIELD[to], on=on, previous=previous)


def first_reminder(sent_on: date) -> date:
    return sent_on + WAIT


def keep_waiting(today: date) -> date:
    return today + WAIT


def is_waiting(sent_on: date, remind_on: date, today: date) -> bool:
    """A Pending request asks "still waiting?" once more than 7 days have passed (SC-004)."""
    return remind_on <= today and today - sent_on > WAIT


def is_stale_accepted(accepted_on: date, today: date) -> bool:
    return today - accepted_on > WAIT
