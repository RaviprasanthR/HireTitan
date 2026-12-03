"""005 T003: the request state machine and reminder dates (FR-007, FR-015, FR-016, SC-004)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from hiretitan.connections.domain.status import (
    NotAllowed,
    RequestDates,
    change_status,
    first_reminder,
    is_stale_accepted,
    is_waiting,
    keep_waiting,
)

SENT = date(2026, 12, 1)


def day(n: int) -> date:
    return SENT + timedelta(days=n)


PENDING = RequestDates(status="pending")
ACCEPTED = RequestDates(status="accepted", accepted_on=day(2))


@pytest.mark.parametrize(
    ("current", "to", "field"),
    [
        (PENDING, "accepted", "accepted_on"),
        (PENDING, "gave_up", "closed_on"),
        (ACCEPTED, "messaged", "messaged_on"),
        (ACCEPTED, "gave_up", "closed_on"),
    ],
)
def test_FR007_allowed_changes(current: RequestDates, to: str, field: str) -> None:
    result = change_status(current, to, day(3))
    assert result.status == to
    assert result.date_field == field
    assert result.on == day(3)
    assert result.previous == {
        "status": current.status,
        "accepted_on": current.accepted_on.isoformat() if current.accepted_on else None,
        "messaged_on": None,
        "closed_on": None,
    }


@pytest.mark.parametrize(
    ("current", "to"),
    [
        (PENDING, "messaged"),
        (PENDING, "pending"),
        (ACCEPTED, "pending"),
        (ACCEPTED, "accepted"),
        (RequestDates(status="messaged", accepted_on=day(2), messaged_on=day(3)), "gave_up"),
        (RequestDates(status="gave_up", closed_on=day(3)), "accepted"),
        (PENDING, "lost"),
    ],
)
def test_FR007_refused_changes(current: RequestDates, to: str) -> None:
    with pytest.raises(NotAllowed):
        change_status(current, to, day(3))


def test_FR015_reminder_dates() -> None:
    assert first_reminder(SENT) == day(7)
    assert keep_waiting(day(8)) == day(15)


def test_SC004_waiting_boundaries() -> None:
    remind_on = first_reminder(SENT)
    assert not is_waiting(SENT, remind_on, day(7))  # 7 days: no notice
    assert is_waiting(SENT, remind_on, day(8))  # more than 7: notice
    later = keep_waiting(day(8))
    assert not is_waiting(SENT, later, day(14))  # Keep waiting hides it
    assert is_waiting(SENT, later, day(15))


def test_FR016_stale_accepted_boundaries() -> None:
    assert not is_stale_accepted(day(2), day(9))
    assert is_stale_accepted(day(2), day(10))
