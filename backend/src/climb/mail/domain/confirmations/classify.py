"""Is an email a confirmation that the person applied, an invitation to apply, or neither (004
FR-006, research R2)? Pure.

Only the subject and the opening lines are looked at, so a footer offering "similar jobs" cannot
turn a confirmation into an alert. Invitation wording wins: recording an application the person
never made is the worst mistake this feature can make. The one exception: a subject that says the
application was sent, with nothing inviting before the line that says so, is a confirmation even
when "similar jobs" follow it (LinkedIn's "next steps" block).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final, Literal

Kind = Literal["confirmation", "alert", "other"]
OPENING_LINES: Final = 8

_CONFIRMED: Final = re.compile(
    r"application (?:was|has been|is) (?:sent|submitted|received)"
    r"|application\b.{0,60}\b(?:successfully )?submitted"
    r"|thanks? (?:you )?for applying"
    r"|(?:we(?:'ve| have)? )?received your application"
    r"|application received"
    r"|\byou applied (?:to|for)\b"
    r"|we(?:'ve| have) got your application"
    r"|your application for .{1,200}? is in\b",
    re.IGNORECASE,
)
_INVITES: Final = re.compile(
    r"could be a (?:strong |good |great )?match"
    r"|\bapply (?:now|today|before)\b"
    r"|recommended"
    r"|you may (?:be interested|like)"
    r"|\bsimilar (?:jobs|roles)\b|\bjobs similar\b"
    r"|\bnew jobs?\b|\bjob alert\b|\bjobs? for you\b"
    r"|\b(?:is|are) (?:hiring|looking for)\b"
    r"|great fit|early applicant|explore jobs|viewed your profile|still looking|closing soon"
    r"|finish it|complete your application",
    re.IGNORECASE,
)


def _confirmed_first(subject: str, lines: Sequence[str]) -> bool:
    """The subject confirms and invites nothing, and no line before the confirming one invites."""
    if not _CONFIRMED.search(subject) or _INVITES.search(subject):
        return False
    for line in lines:
        if _CONFIRMED.search(line):
            return True
        if _INVITES.search(line):
            return False
    return False


def classify(subject: str, lines: Sequence[str]) -> Kind:
    opening = lines[:OPENING_LINES]
    if _confirmed_first(subject, opening):
        return "confirmation"
    text = "\n".join([subject, *opening])
    if _INVITES.search(text):
        return "alert"
    if _CONFIRMED.search(text):
        return "confirmation"
    return "other"
