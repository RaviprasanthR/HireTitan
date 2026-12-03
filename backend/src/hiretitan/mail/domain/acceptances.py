"""The fixed reader for LinkedIn "accepted your invitation" emails (005 FR-010, FR-012, R1).

Pure, no AI. An email is an acceptance only when it comes from ``invitations@linkedin.com`` and
carries ``X-LinkedIn-Class: INVITE-ACCEPT`` (the subject is the fallback when the header is
missing). The reader takes the first profile link, its text as the name and the next line as the
headline, and stops at the "Message" button: the "Suggestions from ...'s network" block holds other
people and is never read. Nothing is guessed: a layout it does not know gives ``None``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from typing import Final
from urllib.parse import urlsplit

from hiretitan.mail.domain.mime import Flat

SENDER: Final = "invitations@linkedin.com"
ACCEPT_CLASS: Final = "INVITE-ACCEPT"
SUBJECT_FALLBACK: Final = "accepted your invitation"
HEADLINE_MAX: Final = 300
NAME_MAX: Final = 200
_VIA: Final = re.compile(r"\s+via\s+linkedin\s*$", re.I)
_PROFILE_PATH: Final = re.compile(r"^/(?:comm/)?in/[^/]+/?$")


@dataclass(frozen=True, slots=True)
class Acceptance:
    name: str
    headline: str | None
    profile_link: str  # as the email gave it, never followed


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def is_acceptance(from_header: str, subject: str, flat: Flat) -> bool:
    _, address = parseaddr(from_header)
    if address.strip().lower() != SENDER:
        return False
    if flat.linkedin_class is not None:
        return flat.linkedin_class.strip().upper() == ACCEPT_CLASS
    return SUBJECT_FALLBACK in subject.lower()


def _is_profile_link(href: str) -> bool:
    parts = urlsplit(href)
    host = (parts.hostname or "").lower()
    linkedin = host == "linkedin.com" or host.endswith(".linkedin.com")
    return linkedin and bool(_PROFILE_PATH.match(parts.path))


def _stop_line(flat: Flat) -> int:
    """The line of the "Message" button or the suggestions heading, whichever comes first."""
    for index, line in enumerate(flat.lines):
        text = line.text.strip()
        if text.casefold() == "message" or text.casefold().startswith("suggestions from"):
            return index
    return len(flat.lines)


def read_acceptance(from_header: str, subject: str, flat: Flat) -> Acceptance | None:
    if not is_acceptance(from_header, subject, flat):
        return None
    stop = _stop_line(flat)
    link = next(
        (
            item
            for item in flat.links
            if item.line < stop and item.text.strip() and _is_profile_link(item.href)
        ),
        None,
    )
    if link is None:
        return None
    name = link.text.strip()[:NAME_MAX]
    display = _VIA.sub("", parseaddr(from_header)[0])
    if _fold(name) != _fold(display):
        return None
    after = link.line + 1
    headline = flat.lines[after].text.strip() if after < stop else ""
    return Acceptance(name, headline[:HEADLINE_MAX] or None, link.href)


def acceptance_in(raw: bytes, flat: Flat) -> tuple[bool, Acceptance | None]:
    """For mail from the acceptance sender: is it an acceptance, and what did the reader take.

    ``(True, None)`` is an acceptance whose layout the reader does not know (nothing is guessed);
    ``(False, None)`` is any other mail from that sender (an invitation received), ignored (FR-013).
    Only the From and Subject headers are looked at."""
    try:
        head = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
        sender, subject = str(head.get("From") or ""), str(head.get("Subject") or "")
    except Exception:  # a hostile header must not stop the check
        return False, None
    return is_acceptance(sender, subject, flat), read_acceptance(sender, subject, flat)
