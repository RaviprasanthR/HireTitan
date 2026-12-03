"""Adapters that answer the drafts module's questions from the profile and search modules.

The drafts module may not import other features, so this composition-level file (allowed to see
every module) reads the confirmed profile, the jobs and the company contacts for it, and gives
``search`` the job clean-up it calls when a job is deleted (feature 002k).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.connections.infra.repos import ConnectionRequestsRepo
from hiretitan.drafts.application.ports import (
    ConfirmedProfile,
    ContactInfo,
    JobInfo,
)
from hiretitan.drafts.application.sent import NewContact, OutreachRecord, SentDraft, SentError
from hiretitan.drafts.domain.checks import TechTerms
from hiretitan.drafts.domain.profile_view import (
    CertificationView,
    ContactView,
    EducationView,
    ExperienceView,
    ProfileView,
    ProjectView,
    YearMonth,
)
from hiretitan.drafts.infra.models import OutreachDraftRow, OutreachRecordRow
from hiretitan.drafts.infra.repos import DraftsRepo, KeywordsRepo, TailoredRepo
from hiretitan.profile.domain.content import ProfileContent
from hiretitan.profile.domain.content import YearMonth as ProfileYearMonth
from hiretitan.profile.infra.repos import VersionsRepo
from hiretitan.search.application.discovery import add_company as add_listed_company
from hiretitan.search.domain.contacts import check_contact, name_key
from hiretitan.search.domain.job_state import JobState
from hiretitan.search.domain.tech_names import TechTable
from hiretitan.search.infra.models import CompanyRow, ContactRow, JobRow
from hiretitan.search.infra.repos import CompaniesRepo, ContactsRepo, JobsRepo


def _ym(value: ProfileYearMonth | None) -> YearMonth | None:
    return None if value is None else (value.year, value.month)


def profile_view(content: ProfileContent) -> ProfileView:
    """The confirmed profile as the plain values the drafts module works with."""
    contact = content.contact
    return ProfileView(
        contact=ContactView(
            name=contact.name,
            email=contact.email,
            phone=contact.phone,
            location=contact.location,
            links=tuple(link.url for link in contact.links),
        ),
        headline=content.headline,
        summary=content.summary,
        experience=tuple(
            ExperienceView(
                id=str(job.id),
                employer=job.employer,
                title=job.title,
                start=_ym(job.start),
                end=_ym(job.end),
                current=job.current,
                location=job.location,
                bullets=job.bullets,
            )
            for job in content.experience
        ),
        education=tuple(
            EducationView(
                id=str(edu.id),
                institution=edu.institution,
                qualification=edu.qualification,
                field_of_study=edu.field_of_study,
                start=_ym(edu.start),
                end=_ym(edu.end),
            )
            for edu in content.education
        ),
        skills=content.skills,
        projects=tuple(
            ProjectView(
                id=str(project.id),
                name=project.name,
                description=project.description,
                technologies=project.technologies,
            )
            for project in content.projects
        ),
        certifications=tuple(
            CertificationView(
                id=str(cert.id), name=cert.name, issuer=cert.issuer, date=_ym(cert.date)
            )
            for cert in content.certifications
        ),
    )


def tech_terms(table: TechTable) -> TechTerms:
    """Technology names the checks watch for. Ordinary words that need a context word (``Go``)
    are left out: they cannot be told from plain English."""
    return tuple((tech.name, tech.aliases) for tech in table if not tech.context)


class SqlProfileFacts:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def current(self) -> ConfirmedProfile | None:
        async with self._sessions() as session:
            version = await VersionsRepo(session).current()
        if version is None:
            return None
        return ConfirmedProfile(version.id, profile_view(version.content))


class SqlJobs:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, job_id: UUID) -> JobInfo | None:
        async with self._sessions() as session:
            row = await JobsRepo(session).get(job_id)
        if row is None or row.state == "deleted":
            return None
        return JobInfo(
            id=row.id,
            title=row.title,
            company_name=row.company_name,
            company_id=row.company_id,
            description=row.description,
            state=row.state,
        )


class SqlContacts:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def for_company(self, company_id: UUID) -> list[ContactInfo]:
        async with self._sessions() as session:
            rows = await ContactsRepo(session).list_for_company(company_id)
        return [ContactInfo(r.id, r.company_id, r.name, r.role) for r in rows]

    async def get(self, contact_id: UUID) -> ContactInfo | None:
        async with self._sessions() as session:
            row = await ContactsRepo(session).get(contact_id)
        return None if row is None else ContactInfo(row.id, row.company_id, row.name, row.role)


async def clear_drafts_for_job(session: AsyncSession, job_id: UUID) -> None:
    """Everything the drafts module holds about a job goes with it (spec FR-009)."""
    await KeywordsRepo(session).clear_for_job(job_id)
    await DraftsRepo(session).clear_for_job(job_id)
    await TailoredRepo(session).clear_for_job(job_id)


def _status(row: JobRow) -> dict[str, Any]:
    return {
        "state": row.state,
        "applied_on": row.applied_on.isoformat() if row.applied_on else None,
        "inquired_on": row.inquired_on.isoformat() if row.inquired_on else None,
        "applied_via": row.applied_via,
        "inquired_via": row.inquired_via,
    }


def _day(value: Any) -> date | None:
    return date.fromisoformat(value) if value else None


async def job_company_id(session: AsyncSession, job: JobRow) -> UUID | None:
    """The job's company, or the listed company with its name (case-insensitive)."""
    if job.company_id is not None:
        return job.company_id
    known: UUID | None = await session.scalar(
        select(CompanyRow.id).where(
            func.lower(CompanyRow.name) == job.company_name.lower(),
            CompanyRow.deleted_at.is_(None),
        )
    )
    return known


class SqlSentStore:
    """``SentStore`` (004 FR-020..FR-026): drafts and outreach records here, the job's status in
    the search module's table. One session, so a recording is all or nothing."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def draft(self, draft_id: UUID) -> SentDraft | None:
        # locked, so two requests recording the same draft take turns (the second is refused)
        row = await self._session.get(
            OutreachDraftRow, draft_id, with_for_update=True, populate_existing=True
        )
        return None if row is None else SentDraft(row.id, row.job_id, row.kind, row.sent_on)

    async def job_status(self, job_id: UUID) -> dict[str, Any] | None:
        row = await self._session.get(JobRow, job_id, populate_existing=True)
        return None if row is None or row.state == "deleted" else _status(row)

    async def set_job_status(self, job_id: UUID, state: str, day: date, via: str) -> None:
        await JobsRepo(self._session).set_status(
            job_id,
            JobState(state),
            day if state == "applied" else None,
            day if state == "inquired" else None,
            via=via,
        )

    async def restore_job_status(self, job_id: UUID, before: dict[str, Any]) -> None:
        row = await self._session.get_one(JobRow, job_id)
        row.state = before["state"]
        row.applied_on, row.inquired_on = _day(before["applied_on"]), _day(before["inquired_on"])
        row.applied_via, row.inquired_via = before["applied_via"], before["inquired_via"]
        await self._session.flush()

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
    ) -> UUID:
        row = OutreachRecordRow(
            job_id=job_id,
            draft_id=None if draft is None else draft.id,
            contact_id=contact_id,
            channel=channel,
            purpose=purpose,
            sent_on=sent_on,
            recorded_by=recorded_by,
            before=before,
            undo_until=undo_until,
        )
        self._session.add(row)
        await self._session.flush()
        if channel == "connection_request":  # 005: every recorded request is followed up
            name = await self._recipient_name(contact_id, draft)
            if name:
                await ConnectionRequestsRepo(self._session).add_for_record(
                    record_id=row.id,
                    job_id=job_id,
                    contact_id=contact_id,
                    contact_name=name,
                    sent_on=sent_on,
                )
        elif channel == "linkedin_message" and contact_id is not None:
            # 005 FR-008: a message to someone who accepted moves that request to Messaged
            await ConnectionRequestsRepo(self._session).message_accepted(
                job_id, contact_id, sent_on, undo_until
            )
        return row.id

    async def _recipient_name(self, contact_id: UUID | None, draft: SentDraft | None) -> str | None:
        if contact_id is not None:
            contact = await self._session.get(ContactRow, contact_id)
            if contact is not None:
                return contact.name
        if draft is not None:
            row = await self._session.get(OutreachDraftRow, draft.id)
            return None if row is None else row.recipient_name
        return None

    async def set_draft_sent(self, draft_id: UUID, sent_on: date | None) -> None:
        row = await self._session.get_one(OutreachDraftRow, draft_id)
        row.sent_on = sent_on
        await self._session.flush()

    async def record(self, record_id: UUID) -> OutreachRecord | None:
        row = await self._session.get(OutreachRecordRow, record_id, with_for_update=True)
        if row is None:
            return None
        return OutreachRecord(
            row.id,
            row.job_id,
            row.draft_id,
            dict(row.before),
            row.channel,
            row.purpose,
            row.sent_on,
            row.undo_until,
            row.undone_at is not None,
        )

    async def mark_undone(self, record_id: UUID, now: datetime) -> None:
        row = await self._session.get_one(OutreachRecordRow, record_id)
        row.undone_at = now
        await self._session.flush()
        # 005 FR-006: undoing a recorded request removes it, and a contact added only for it
        repo = ConnectionRequestsRepo(self._session)
        request = await repo.remove_for_record(record_id)
        if request is not None and request.contact_id is not None:
            await self._remove_if_added_for(request.contact_id, row)
        if row.channel == "linkedin_message" and row.contact_id is not None:
            await repo.unmessage(row.job_id, row.contact_id, row.undo_until)  # FR-008, R5

    async def _remove_if_added_for(self, contact_id: UUID, record: OutreachRecordRow) -> None:
        # shortcut: "added for it" means made in the same transaction (now() is the transaction's
        # start) and used by no other outreach; upgrade to a stored flag if contacts gain sources
        contact = await self._session.get(ContactRow, contact_id)
        if contact is None or contact.created_at != record.created_at:
            return
        others = await self._session.scalar(
            select(func.count())
            .select_from(OutreachRecordRow)
            .where(OutreachRecordRow.contact_id == contact_id, OutreachRecordRow.id != record.id)
        )
        if not others:
            await ContactsRepo(self._session).remove(contact_id)

    async def contact_for_job(
        self, job_id: UUID, contact: NewContact, *, add_company: bool
    ) -> UUID:
        job = await self._session.get_one(JobRow, job_id)
        fields, issues = check_contact(
            name=contact.name, role=contact.role, linkedin_url=contact.linkedin_url
        )
        if fields is None:
            raise SentError(
                "invalid_contact", issues[0].message if issues else "Check the contact."
            )
        company_id = await job_company_id(self._session, job)
        if company_id is None:
            if not add_company:
                raise SentError(
                    "company_not_listed",
                    f"{job.company_name} is not on your company list. Add it first?",
                )
            view = await add_listed_company(
                CompaniesRepo(self._session), name=job.company_name, careers_url=""
            )
            company_id = view.id
        if job.company_id is None:
            job.company_id = company_id
        contacts = ContactsRepo(self._session)
        same = await contacts.find_by_name_key(company_id, name_key(fields.name))
        if same is not None:
            return same.id
        row = await contacts.add(company_id, fields, source="mikasa")
        return row.id
