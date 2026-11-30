"""A confirmation that the person applied becomes an applied job (feature 004, FR-013..FR-015,
FR-019, research R6).

Matching, in order: the posting link or the platform's job id (an exact key); else the same
company and a very similar title among the person's jobs. One good match is moved to applied; two
good matches are left for the person to choose; a weaker one becomes a new job offered as a
possible duplicate (002c FR-023); no match creates the job straight in In pipeline. Rules and the
AI relevance check never run on it (the person already applied), and no company is added.
Nothing here commits.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Final, Literal, Protocol
from uuid import UUID

from rapidfuzz import fuzz

from hiretitan.search.domain.dedup import SAME_POSTING_TITLE_MIN, TITLE_SIMILARITY_MIN
from hiretitan.search.domain.normalize import canonical_url
from hiretitan.search.domain.places import key

Change = Literal["created", "moved", "matched", "left_for_person"]
SOURCE_KIND: Final = "email_confirmation"
TITLE_MAX: Final = 200
COMPANY_MAX: Final = 120


@dataclass(frozen=True, slots=True)
class ApplicationInput:
    company: str
    title: str | None
    place: str | None
    applied_on: date
    applied_via: str
    link: str | None = None
    ats_vendor: str | None = None
    requisition_id: str | None = None
    pay_text: str | None = None


@dataclass(frozen=True, slots=True)
class KnownJob:
    id: UUID
    company_name: str
    title: str
    state: str
    applied_on: date | None
    inquired_on: date | None
    applied_via: str | None
    inquired_via: str | None
    pay_text: str | None = None
    listed: bool = True

    def snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "applied_on": self.applied_on.isoformat() if self.applied_on else None,
            "inquired_on": self.inquired_on.isoformat() if self.inquired_on else None,
            "applied_via": self.applied_via,
            "inquired_via": self.inquired_via,
            "pay_text": self.pay_text,
            "listed": self.listed,
        }


@dataclass(frozen=True, slots=True)
class ApplicationOutcome:
    change: Change
    job_id: UUID | None
    before: dict[str, Any] = field(default_factory=dict)
    candidates: tuple[tuple[UUID, str], ...] = ()  # left_for_person: the jobs it could be


class ApplicationStore(Protocol):
    async def find_exact(
        self, canonical: str | None, vendor: str | None, requisition: str | None
    ) -> KnownJob | None: ...

    async def jobs_of_company(self, company: str) -> list[KnownJob]: ...

    async def set_applied(
        self, job_id: UUID, applied_on: date, via: str, pay_text: str | None
    ) -> None: ...

    async def set_pay_text(self, job_id: UUID, pay_text: str) -> None: ...

    async def create_applied(self, data: ApplicationInput, title: str, now: datetime) -> UUID: ...

    async def add_candidate(self, job_id: UUID, other: UUID, similarity: float) -> None: ...

    async def get(self, job_id: UUID) -> KnownJob | None: ...

    async def restore(self, job_id: UUID, before: dict[str, Any]) -> None: ...

    async def remove(self, job_id: UUID) -> None: ...

    async def has_work(self, job_id: UUID) -> bool: ...


class ChangedSinceError(Exception):
    """The job changed after the confirmation was read; Undo would lose the person's change."""


def title_of(data: ApplicationInput) -> str:
    title = (data.title or "").strip() or f"Role at {data.company} (from a confirmation)"
    return title[:TITLE_MAX]


def _similar(title: str, other: str) -> float:
    a, b = key(title), key(other)
    words_a, words_b = len(a.split()), len(b.split())
    if not words_a or not words_b or min(words_a, words_b) / max(words_a, words_b) < 2 / 3:
        return 0.0
    return float(fuzz.token_set_ratio(a, b))


async def _apply_to(
    store: ApplicationStore, job: KnownJob, data: ApplicationInput
) -> ApplicationOutcome:
    pay = data.pay_text if not job.pay_text else None
    if job.state == "applied":  # the earlier date and channel are kept (FR-014)
        if pay:
            await store.set_pay_text(job.id, pay)
        return ApplicationOutcome("matched", job.id, job.snapshot())
    await store.set_applied(job.id, data.applied_on, data.applied_via, pay)
    return ApplicationOutcome("moved", job.id, job.snapshot())


async def record_application(
    store: ApplicationStore, data: ApplicationInput, now: datetime
) -> ApplicationOutcome:
    canonical = canonical_url(data.link) if data.link else None
    exact = await store.find_exact(canonical, data.ats_vendor, data.requisition_id)
    if exact is not None:  # a deleted job comes back too: the person applied to it
        return await _apply_to(store, exact, data)

    title = title_of(data)
    scored = [
        (score, job)
        for job in await store.jobs_of_company(data.company)
        if job.state not in ("deleted", "staged") and (score := _similar(title, job.title))
    ]
    strong = [job for score, job in scored if score >= SAME_POSTING_TITLE_MIN]
    if len(strong) == 1:
        return await _apply_to(store, strong[0], data)
    if len(strong) > 1:  # never pick one silently (EC two jobs could match)
        return ApplicationOutcome(
            "left_for_person", None, candidates=tuple((j.id, j.title) for j in strong)
        )

    job_id = await store.create_applied(data, title, now)
    for score, job in scored:
        if score >= TITLE_SIMILARITY_MIN:  # a weaker match: the person decides (002c FR-023)
            await store.add_candidate(job_id, job.id, score)
    return ApplicationOutcome("created", job_id)


async def resolve_application(
    store: ApplicationStore, data: ApplicationInput, job_id: UUID | None, now: datetime
) -> ApplicationOutcome:
    """The person said which job a left-for-person confirmation was, or to add it as new."""
    if job_id is None:
        return ApplicationOutcome("created", await store.create_applied(data, title_of(data), now))
    job = await store.get(job_id)
    if job is None:
        raise LookupError(str(job_id))
    return await _apply_to(store, job, data)


async def undo_application(
    store: ApplicationStore, outcome: ApplicationOutcome, data: ApplicationInput
) -> None:
    """Put the job back as it was (FR-016). Refused when the person changed it since."""
    if outcome.job_id is None or outcome.change in ("matched", "left_for_person"):
        return
    job = await store.get(outcome.job_id)
    if job is None:
        return  # deleted since: nothing to put back
    if job.state != "applied" or job.applied_on != data.applied_on:
        raise ChangedSinceError(str(outcome.job_id))
    if outcome.change == "created":
        if await store.has_work(outcome.job_id):  # removing it would take drafts or rounds too
            raise ChangedSinceError(str(outcome.job_id))
        await store.remove(outcome.job_id)
    else:
        await store.restore(outcome.job_id, outcome.before)
