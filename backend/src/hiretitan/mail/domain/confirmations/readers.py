"""Fixed readers for the built-in confirmation senders (004 FR-004, FR-005, research R3). Pure.

Each reader gets the subject, the lines left after ``cut`` and the links, and returns the job or
``None`` when the layout is not the one it knows: nothing is guessed. No AI is involved.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final

from hiretitan.mail.domain.mime import Link

COMPANY_MAX: Final = 120
TITLE_MAX: Final = 200
PLACE_MAX: Final = 200
_DOT: Final = " · "


@dataclass(frozen=True, slots=True)
class ConfirmationJob:
    company: str
    title: str | None
    place: str | None
    applied_on: date
    platform: str  # the site the email came from: linkedin, wellfound, workable ...
    applied_via: str  # how the person applied, as stored on the job (FR-017)
    link: str | None = None
    platform_job_id: str | None = None
    pay_text: str | None = None
    read_by: str = "fixed"  # or "ai" for a format no fixed reader knows (FR-007)


VIA_OF_PLATFORM: Final = {
    "linkedin": "linkedin",
    "wellfound": "wellfound",
    "workable": "company_site",
    "greenhouse": "company_site",
    "ashby": "company_site",
}


def _fit(value: str | None, size: int) -> str | None:
    value = (value or "").strip()
    return value[:size] if value else None


def _company_line(lines: Sequence[str], company: str) -> int | None:
    """The ``Company · place`` line."""
    for index, line in enumerate(lines):
        if line.strip().casefold().startswith(f"{company.casefold()}{_DOT}"):
            return index
    return None


def _title_before(lines: Sequence[str], index: int, company: str) -> str | None:
    for line in reversed(lines[:index]):
        clean = line.strip()
        if clean and clean.casefold() != company.casefold() and "application" not in clean.lower():
            return clean
    return None


_LINKEDIN_SUBJECT: Final = re.compile(r"application was sent to (?P<company>.+?)\s*$", re.I)
_LINKEDIN_DATE: Final = re.compile(r"^Applied on (?P<day>[A-Z][a-z]+ \d{1,2}, \d{4})$")
_LINKEDIN_JOB: Final = re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(?P<id>\d{4,20})")


def _linkedin(
    subject: str, lines: Sequence[str], links: Sequence[Link], received: datetime
) -> ConfirmationJob | None:
    found = _LINKEDIN_SUBJECT.search(subject)
    if not found:
        return None
    company = found["company"]
    at = _company_line(lines, company)
    if at is None:
        return None
    applied = received.date()
    for line in lines:
        day = _LINKEDIN_DATE.match(line.strip())
        if day:
            applied = datetime.strptime(day["day"], "%B %d, %Y").date()  # noqa: DTZ007 - a day
    job_id = next((m["id"] for link in links if (m := _LINKEDIN_JOB.search(link.href))), None)
    return ConfirmationJob(
        company=company[:COMPANY_MAX],
        title=_fit(_title_before(lines, at, company), TITLE_MAX),
        place=_fit(lines[at].strip()[len(company) + 2 :], PLACE_MAX),
        applied_on=applied,
        platform="linkedin",
        applied_via="linkedin",
        link=f"https://www.linkedin.com/jobs/view/{job_id}/" if job_id else None,
        platform_job_id=job_id,
    )


_WELLFOUND_SUBJECT: Final = re.compile(
    r"^Application to (?P<company>.+?) successfully submitted\s*$", re.I
)
_PAY: Final = re.compile(r"^[₹$€£][\d.,]+(?:\s*[-–]\s*[₹$€£]?[\d.,]+)?\s*[KkLM]?$")  # noqa: RUF001 - real emails use this character


def _wellfound(
    subject: str, lines: Sequence[str], links: Sequence[Link], received: datetime
) -> ConfirmationJob | None:
    found = _WELLFOUND_SUBJECT.search(subject.strip())
    if not found:
        return None
    company = found["company"]
    at = _company_line(lines, company)
    if at is None:
        return None
    after = lines[at + 1].strip() if at + 1 < len(lines) else ""
    return ConfirmationJob(
        company=company[:COMPANY_MAX],
        title=_fit(_title_before(lines, at, company), TITLE_MAX),
        place=_fit(lines[at].strip()[len(company) + 2 :], PLACE_MAX),
        applied_on=received.date(),  # "You applied today" (FR-005)
        platform="wellfound",
        applied_via="wellfound",
        pay_text=after if _PAY.match(after) else None,
    )


_WORKABLE_SUBJECT: Final = re.compile(r"^Thanks for applying to (?P<company>.+?)\s*$", re.I)
_WORKABLE_TITLE: Final = re.compile(
    r"application for the (?P<title>.+?) (?:job|position|role) was submitted", re.I
)


def _workable(
    subject: str, lines: Sequence[str], links: Sequence[Link], received: datetime
) -> ConfirmationJob | None:
    found = _WORKABLE_SUBJECT.search(subject.strip())
    title = next((m["title"] for line in lines if (m := _WORKABLE_TITLE.search(line))), None)
    if not found or title is None:
        return None
    return ConfirmationJob(
        company=found["company"][:COMPANY_MAX],
        title=_fit(title, TITLE_MAX),
        place=None,
        applied_on=received.date(),
        platform="workable",
        applied_via="company_site",
    )


_GREENHOUSE_SUBJECT: Final = re.compile(r"^(?P<company>.+?) - Thank you for applying\s*$", re.I)
_GREENHOUSE_TITLE: Final = re.compile(
    r"applying (?:for|to) the (?P<title>.+?) (?:role|position|job) at ", re.I
)


def _greenhouse(
    subject: str, lines: Sequence[str], links: Sequence[Link], received: datetime
) -> ConfirmationJob | None:
    found = _GREENHOUSE_SUBJECT.search(subject.strip())
    if not found:
        return None
    title = next((m["title"] for line in lines if (m := _GREENHOUSE_TITLE.search(line))), None)
    return ConfirmationJob(
        company=found["company"][:COMPANY_MAX],
        title=_fit(title, TITLE_MAX),
        place=None,
        applied_on=received.date(),
        platform="greenhouse",
        applied_via="company_site",
    )


_ASHBY_SUBJECT: Final = re.compile(
    r"got your application for (?:the )?(?P<title>.+?) (?:role|position|job) at "
    r"(?P<company>.+?)\s*$",
    re.I,
)


def _ashby(
    subject: str, lines: Sequence[str], links: Sequence[Link], received: datetime
) -> ConfirmationJob | None:
    found = _ASHBY_SUBJECT.search(subject.strip())
    if not found:
        return None
    return ConfirmationJob(
        company=found["company"][:COMPANY_MAX],
        title=_fit(found["title"], TITLE_MAX),
        place=None,
        applied_on=received.date(),
        platform="ashby",
        applied_via="company_site",
    )


Reader = Callable[[str, Sequence[str], Sequence[Link], datetime], ConfirmationJob | None]
READERS: Final[dict[str, Reader]] = {
    "linkedin": _linkedin,
    "wellfound": _wellfound,
    "workable": _workable,
    "greenhouse": _greenhouse,
    "ashby": _ashby,
}


def read_confirmation(
    platform: str, subject: str, lines: Sequence[str], links: Sequence[Link], received: datetime
) -> ConfirmationJob | None:
    reader = READERS.get(platform)
    return reader(subject, lines, links, received) if reader else None
