"""Read a job link the person pasted (feature 004 US5, FR-027..FR-029, research R7).

Order: the link guards (before any request) -> a known vendor's public job API (no AI) -> the
page itself through the careers-page fetcher (private addresses, forbidden sites and credentials
refused at every redirect, robots.txt, 2 MB, 10 s) and its JSON-LD ``JobPosting``. Anything else
asks the person to paste the description, in one plain sentence. The text read is untrusted: it
is cleaned and screened, and the job is only shown for the person to add.

shortcut: a page without JSON-LD job data is not sent to the AI (the page prompt lists jobs, it
does not read one); add a single-posting prompt if such pages turn out common.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Final, Literal, Protocol

from hiretitan.platform.untrusted.sanitize import sanitize
from hiretitan.platform.untrusted.screen import screen
from hiretitan.search.application.ports import PageFetcherPort
from hiretitan.search.domain.link_safety import check_link
from hiretitan.search.infra.careers_page.parse import parse_careers_page

PASTE: Final = "Paste the job description and I'll add it."
MIN_DESCRIPTION: Final = 40
_MESSAGES: Final = {
    "private_address": "The link points to your own machine or network, so I did not open it.",
    "too_many_redirects": "The link redirects too many times, so I stopped.",
    "refused_by_site": "The site does not allow automatic reading of that page.",
    "sign_in_needed": "That page needs a sign-in, so I can't read it.",
    "too_large": "That page is too large to read.",
    "timed_out": "The site took too long to answer.",
    "no_job_found": "I couldn't find a job on that page.",
}


class VendorText(Protocol):
    async def from_vendor(self, url: str) -> str | None: ...


@dataclass(frozen=True, slots=True)
class LinkJob:
    description: str
    url: str
    title: str | None = None
    company: str | None = None
    place: str | None = None
    signals: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class LinkRead:
    status: Literal["read", "paste_needed"]
    job: LinkJob | None = None
    reason: str | None = None
    message: str | None = None


def _paste(reason: str, said: str | None = None) -> LinkRead:
    first = said or _MESSAGES.get(reason, _MESSAGES["no_job_found"])
    return LinkRead("paste_needed", reason=reason, message=f"{first} {PASTE}")


def _read(url: str, text: str, title: str | None = None, place: str | None = None) -> LinkRead:
    cleaned = sanitize(text).text
    if len(cleaned) < MIN_DESCRIPTION:
        return _paste("no_job_found")
    signals = [
        {"rule_id": f.rule_id, "severity": f.severity, "excerpt": f.excerpt}
        for f in screen(f"{title or ''}\n{cleaned}")
    ]
    return LinkRead("read", LinkJob(cleaned, url, title, None, place, signals))


class LinkReader:
    def __init__(
        self, pages: PageFetcherPort, vendor: VendorText, total_seconds: float = 10.0
    ) -> None:
        self._pages = pages
        self._vendor = vendor
        self._total_seconds = total_seconds

    async def read(self, url: str) -> LinkRead:
        # the whole read, redirects and slow bodies included, gets one limit (FR-028b)
        try:
            async with asyncio.timeout(self._total_seconds):
                return await self._read_link(url)
        except TimeoutError:
            return _paste("timed_out")

    async def _read_link(self, url: str) -> LinkRead:
        link = url.strip()
        refusal = check_link(link)
        if refusal is not None:
            return _paste(refusal.reason, refusal.message)
        text = await self._vendor.from_vendor(link)
        if text:
            return _read(link, text)
        fetched = await self._pages.fetch(link)
        if fetched.status != "ok" or not fetched.body:
            reason = fetched.reason or "no_job_found"
            return _paste(reason, None if reason in _MESSAGES else fetched.error)
        parsed = parse_careers_page(fetched.body, fetched.final_url or link)
        postings = [p for p in parsed.postings if parsed.via == "json_ld" and p.description]
        if not postings:
            return _paste("no_job_found")
        best = max(postings, key=lambda p: len(p.description or ""))
        return _read(link, best.description or "", best.title, best.location)
