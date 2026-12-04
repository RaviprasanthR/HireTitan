"""The database side of recording an application from a confirmation (feature 004, T010).
Nothing here commits."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import column, delete, exists, func, or_, select, table, update
from sqlalchemy.ext.asyncio import AsyncSession

from climb.platform.db import APP_SCHEMA
from climb.search.application.applications import (
    SOURCE_KIND,
    ApplicationInput,
    KnownJob,
)
from climb.search.domain.normalize import canonical_url
from climb.search.infra.models import CompanyRow, JobRow
from climb.search.infra.repos import DuplicatesRepo, JobsRepo

# what the person adds to a job; a hard delete would cascade them away (names fixed in code)
_WORK_TABLES = (
    "outreach_drafts",
    "outreach_records",
    "tailored_resumes",
    "interview_rounds",
)
# A pipeline details row alone is not work: the newest resume is attached to every job that enters
# the pipeline (migration 0033). It counts once the person typed something into it.
_DETAILS_BY_PERSON = (
    "contact_name",
    "contact_role",
    "contact_email",
    "contact_phone",
    "contact_linkedin",
    "source",
    "firm_name",
)
_DETAILS = table(
    "job_pipeline_details",
    column("job_id"),
    *(column(name) for name in _DETAILS_BY_PERSON),
    schema=APP_SCHEMA,
)


def _known(row: JobRow) -> KnownJob:
    return KnownJob(
        id=row.id,
        company_name=row.company_name,
        title=row.title,
        state=row.state,
        applied_on=row.applied_on,
        inquired_on=row.inquired_on,
        applied_via=row.applied_via,
        inquired_via=row.inquired_via,
        pay_text=row.pay_text,
        listed=row.listed,
    )


def _day(value: Any) -> date | None:
    return date.fromisoformat(value) if value else None


class SqlApplicationStore:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._jobs = JobsRepo(session)

    async def find_exact(
        self, canonical: str | None, vendor: str | None, requisition: str | None
    ) -> KnownJob | None:
        keys = []
        if canonical:
            keys.append(JobRow.canonical_url == canonical)
        if vendor and requisition:
            keys.append((JobRow.ats_vendor == vendor) & (JobRow.requisition_id == requisition))
        if not keys:
            return None
        query = select(JobRow).where(or_(*keys), JobRow.state != "staged")
        if canonical:  # the link match wins when the two keys name different jobs
            query = query.order_by((JobRow.canonical_url == canonical).desc())
        row = await self._session.scalar(query.limit(1))
        return _known(row) if row else None

    async def jobs_of_company(self, company: str) -> list[KnownJob]:
        rows = await self._session.scalars(
            select(JobRow).where(func.lower(JobRow.company_name) == company.strip().lower())
        )
        return [_known(r) for r in rows]

    async def set_applied(
        self, job_id: UUID, applied_on: date, via: str, pay_text: str | None
    ) -> None:
        values: dict[str, Any] = {
            "state": "applied",
            "applied_on": applied_on,
            "applied_via": via,
            "inquired_on": None,
            "inquired_via": None,
            "listed": True,
        }
        if pay_text:
            values["pay_text"] = pay_text
        await self._session.execute(update(JobRow).where(JobRow.id == job_id).values(**values))
        await self._session.flush()

    async def set_pay_text(self, job_id: UUID, pay_text: str) -> None:
        await self._session.execute(
            update(JobRow).where(JobRow.id == job_id).values(pay_text=pay_text)
        )
        await self._session.flush()

    async def create_applied(self, data: ApplicationInput, title: str, now: datetime) -> UUID:
        company_id = await self._session.scalar(
            select(CompanyRow.id)
            .where(
                func.lower(CompanyRow.name) == data.company.strip().lower(),
                CompanyRow.deleted_at.is_(None),
            )
            .limit(1)
        )
        row = await self._jobs.add(
            company_id=company_id,
            company_name=data.company.strip()[:120],
            title=title,
            location_text=(data.place or None),
            first_seen_at=now,
            last_seen_at=now,
            description="",
            pay_text=data.pay_text,
            canonical_url=canonical_url(data.link) if data.link else None,
            ats_vendor=data.ats_vendor if data.requisition_id else None,
            requisition_id=data.requisition_id if data.ats_vendor else None,
            state="applied",
            applied_on=data.applied_on,
            applied_via=data.applied_via,
            listed=True,
        )
        await self._jobs.add_source(row.id, kind=SOURCE_KIND, url=data.link or "", seen_at=now)
        return row.id

    async def add_candidate(self, job_id: UUID, other: UUID, similarity: float) -> None:
        await DuplicatesRepo(self._session).add(job_id, other, similarity=similarity)

    async def get(self, job_id: UUID) -> KnownJob | None:
        row = await self._session.get(JobRow, job_id, populate_existing=True)
        return _known(row) if row else None

    async def restore(self, job_id: UUID, before: dict[str, Any]) -> None:
        values: dict[str, Any] = {
            "state": before.get("state", "explore"),
            "applied_on": _day(before.get("applied_on")),
            "inquired_on": _day(before.get("inquired_on")),
            "applied_via": before.get("applied_via"),
            "inquired_via": before.get("inquired_via"),
            "pay_text": before.get("pay_text"),
            "listed": before.get("listed", True),
        }
        await self._session.execute(update(JobRow).where(JobRow.id == job_id).values(**values))
        await self._session.flush()

    async def has_work(self, job_id: UUID) -> bool:
        """Whether the person added anything to the job (drafts, records, rounds, details)."""
        found = await self._session.scalar(
            select(
                or_(
                    *(
                        exists().where(
                            table(t, column("job_id"), schema=APP_SCHEMA).c.job_id == job_id
                        )
                        for t in _WORK_TABLES
                    ),
                    exists().where(
                        _DETAILS.c.job_id == job_id,
                        or_(*(_DETAILS.c[name].is_not(None) for name in _DETAILS_BY_PERSON)),
                    ),
                )
            )
        )
        return bool(found)

    async def remove(self, job_id: UUID) -> None:
        await self._session.execute(delete(JobRow).where(JobRow.id == job_id))
        await self._session.flush()
