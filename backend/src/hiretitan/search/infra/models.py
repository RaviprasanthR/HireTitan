"""ORM models for the search module's tables (data-model.md, migration 0013).

The database repeats every rule from the data model as a named constraint, so a repository bug
cannot store a value the model forbids.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from hiretitan.platform.db import APP_SCHEMA, Base, IdTimestampMixin
from hiretitan.search.domain.companies import CHECK_RESULTS, COMPANY_ORIGINS, RESOLUTIONS
from hiretitan.search.domain.interviews import ROUND_KINDS, ROUND_STATES, SOURCES

JsonDict = dict[str, Any]


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


RULE_SET_STATUSES = ("proposed", "approved", "superseded")
RUN_MODES = ("rules_and_ai", "rules_only", "mail_alerts")
# "budget_reached" is an outcome of searches from before HireTitan dropped its AI budget
RUN_OUTCOMES = ("finished", "stopped_by_user", "budget_reached", "out_of_credit", "failed")
JOB_STATES = ("explore", "skipped", "inquired", "applied", "deleted", "staged")
WORK_MODES = ("onsite", "hybrid", "remote")
SOURCE_KINDS = (
    "company_board",
    "careers_page",
    "paste",
    "email_alert",
    "email_confirmation",  # 004: a job matched or created from an application confirmation
    "pasted_link",  # 004: a job added from a link the person pasted
)
# how the person applied or reached out (004 FR-017, FR-022, FR-023)
APPLIED_VIA = ("linkedin", "wellfound", "indeed", "naukri", "other_site", "company_site", "email")
INQUIRED_VIA = ("email", "linkedin_message", "connection_request")
# the sites whose alert emails are read (feature 002c); mirrors hiretitan.mail.domain.senders
ALERT_SITES = ("linkedin", "naukri", "indeed", "foundit", "instahyre", "cutshort", "other")
DECISION_OUTCOMES = ("shown", "skipped")
DECIDED_BY = ("rule", "ai", "person", "rules_only_fallback")
DUPLICATE_STATUSES = ("open", "merged", "dismissed")


class CompanyRow(IdTimestampMixin, Base):
    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint("key"),  # several rows without a key are allowed (NULLs differ)
        # a company found by name (alert postings, pasted jobs)
        Index(
            "ix_companies_name_lower",
            text("lower(name)"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint(_in("origin", COMPANY_ORIGINS), name="origin_values"),
        CheckConstraint(_in("resolution", RESOLUTIONS), name="resolution_values"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 120", name="name_length"),
        CheckConstraint("char_length(city) <= 80", name="city_length"),
        CheckConstraint("char_length(website) <= 500", name="website_length"),
        CheckConstraint("char_length(careers_url) <= 500", name="careers_url_length"),
        CheckConstraint("char_length(board_id) <= 200", name="board_id_length"),
        CheckConstraint("ats_vendor IS NULL OR board_id IS NOT NULL", name="vendor_needs_board_id"),
        CheckConstraint(
            "last_check_result IS NULL OR " + _in("last_check_result", CHECK_RESULTS),
            name="last_check_result_values",
        ),
        CheckConstraint("char_length(last_check_error) <= 300", name="last_check_error_length"),
    )

    key: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    careers_url: Mapped[str | None] = mapped_column(Text)
    ats_vendor: Mapped[str | None] = mapped_column(Text)
    board_id: Mapped[str | None] = mapped_column(Text)
    resolution: Mapped[str] = mapped_column(Text)
    hidden: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    user_modified: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seed_version: Mapped[int | None] = mapped_column(Integer)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_check_result: Mapped[str | None] = mapped_column(Text)
    last_check_error: Mapped[str | None] = mapped_column(Text)


class SearchRuleSetRow(IdTimestampMixin, Base):
    __tablename__ = "search_rule_sets"
    __table_args__ = (
        UniqueConstraint("version"),
        CheckConstraint(_in("status", RULE_SET_STATUSES), name="status_values"),
        CheckConstraint(
            "approved_by IS NULL OR approved_by IN ('person', 'auto')", name="approved_by_values"
        ),
        # at most one approved set at a time
        Index(
            "uq_search_rule_sets_one_approved",
            "status",
            unique=True,
            postgresql_where=text("status = 'approved'"),
        ),
    )

    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)
    rules: Mapped[JsonDict] = mapped_column(JSONB)
    based_on: Mapped[JsonDict] = mapped_column(JSONB)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 'person', or 'auto' for the first rules approved when setup finished; none for a proposal
    approved_by: Mapped[str | None] = mapped_column(Text)


class SearchRunRow(IdTimestampMixin, Base):
    __tablename__ = "search_runs"
    __table_args__ = (
        UniqueConstraint("workflow_run_id"),
        CheckConstraint(_in("mode", RUN_MODES), name="mode_values"),
        CheckConstraint(
            "outcome IS NULL OR " + _in("outcome", RUN_OUTCOMES), name="outcome_values"
        ),
        CheckConstraint("char_length(stop_message) <= 300", name="stop_message_length"),
    )

    workflow_run_id: Mapped[UUID] = mapped_column(ForeignKey(f"{APP_SCHEMA}.workflow_runs.id"))
    rule_set_id: Mapped[UUID] = mapped_column(ForeignKey(f"{APP_SCHEMA}.search_rule_sets.id"))
    mode: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(Text)
    stop_message: Mapped[str | None] = mapped_column(Text)
    company_order: Mapped[list[UUID]] = mapped_column(ARRAY(PG_UUID(as_uuid=True)))
    next_index: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    stop_requested: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    batches_done: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    jobs_found: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    skipped_by_rules: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    judged_by_ai: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    kept: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    added: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    merged: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    not_checked_by_ai: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SearchRunCompanyRow(Base):
    __tablename__ = "search_run_companies"
    __table_args__ = (
        PrimaryKeyConstraint("search_run_id", "company_id", name="pk_search_run_companies"),
        CheckConstraint(_in("result", CHECK_RESULTS), name="result_values"),
        CheckConstraint("char_length(error) <= 300", name="error_length"),
    )

    search_run_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.search_runs.id", ondelete="CASCADE")
    )
    company_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.companies.id", ondelete="CASCADE")
    )
    batch_no: Mapped[int] = mapped_column(Integer)
    result: Mapped[str] = mapped_column(Text)
    jobs_found: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    error: Mapped[str | None] = mapped_column(Text)


class JobRow(IdTimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("canonical_url"),
        UniqueConstraint("ats_vendor", "requisition_id"),  # only binds when both are set
        CheckConstraint("char_length(company_name) BETWEEN 1 AND 120", name="company_name_length"),
        CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint(
            "role_short IS NULL OR char_length(role_short) BETWEEN 1 AND 60",
            name="role_short_length",
        ),
        CheckConstraint("char_length(location_text) <= 200", name="location_text_length"),
        CheckConstraint(
            "work_mode IS NULL OR " + _in("work_mode", WORK_MODES), name="work_mode_values"
        ),
        CheckConstraint("char_length(description) <= 30000", name="description_length"),
        CheckConstraint(_in("state", JOB_STATES), name="state_values"),
        CheckConstraint(
            "(state = 'applied') = (applied_on IS NOT NULL)", name="applied_on_iff_applied"
        ),
        CheckConstraint(
            "(state = 'inquired') = (inquired_on IS NOT NULL)", name="inquired_on_iff_inquired"
        ),
        CheckConstraint(
            "applied_via IS NULL OR (applied_on IS NOT NULL AND "
            + _in("applied_via", APPLIED_VIA)
            + ")",
            name="applied_via_values",
        ),
        CheckConstraint(
            "inquired_via IS NULL OR (inquired_on IS NOT NULL AND "
            + _in("inquired_via", INQUIRED_VIA)
            + ")",
            name="inquired_via_values",
        ),
        Index("ix_jobs_state_sort", "state", text("sort_key DESC"), "id"),
        Index("ix_jobs_company", "company_id"),
        Index("ix_jobs_company_name_lower", text("lower(company_name)")),
    )

    company_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.companies.id", ondelete="SET NULL")
    )
    company_name: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    role_short: Mapped[str | None] = mapped_column(Text)
    location_text: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    work_mode: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sort_key: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        Computed("coalesce(posted_at, first_seen_at)", persisted=True),
    )
    description: Mapped[str] = mapped_column(Text)
    pay_text: Mapped[str | None] = mapped_column(Text)
    skills_found: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'::text[]")
    )
    years_found: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    canonical_url: Mapped[str | None] = mapped_column(Text)
    ats_vendor: Mapped[str | None] = mapped_column(Text)
    requisition_id: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    restored: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    applied_on: Mapped[date | None] = mapped_column(Date)
    inquired_on: Mapped[date | None] = mapped_column(Date)
    applied_via: Mapped[str | None] = mapped_column(Text)
    inquired_via: Mapped[str | None] = mapped_column(Text)
    listed: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    injection_flags: Mapped[list[JsonDict]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    # for a job read from alert emails: who gave its company and place, "fixed" or "ai" (FR-013d)
    alert_read_by: Mapped[str | None] = mapped_column(Text)


class JobSourceRow(IdTimestampMixin, Base):
    __tablename__ = "job_sources"
    __table_args__ = (
        UniqueConstraint("job_id", "kind", "url"),
        CheckConstraint(_in("kind", SOURCE_KINDS), name="kind_values"),
        CheckConstraint("char_length(url) <= 1000", name="url_length"),
    )

    job_id: Mapped[UUID] = mapped_column(ForeignKey(f"{APP_SCHEMA}.jobs.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    search_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.search_runs.id", ondelete="SET NULL")
    )
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RelevanceDecisionRow(IdTimestampMixin, Base):
    __tablename__ = "relevance_decisions"
    __table_args__ = (
        CheckConstraint(_in("outcome", DECISION_OUTCOMES), name="outcome_values"),
        CheckConstraint(_in("decided_by", DECIDED_BY), name="decided_by_values"),
        CheckConstraint("char_length(reason) BETWEEN 1 AND 200", name="reason_length"),
        # history is kept, but exactly one decision per job is the current one
        Index(
            "uq_relevance_decisions_one_current",
            "job_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    job_id: Mapped[UUID] = mapped_column(ForeignKey(f"{APP_SCHEMA}.jobs.id", ondelete="CASCADE"))
    outcome: Mapped[str] = mapped_column(Text)
    decided_by: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    rule_key: Mapped[str | None] = mapped_column(Text)
    search_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.search_runs.id", ondelete="SET NULL")
    )
    prompt_name: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    llm_call_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.llm_calls.id", ondelete="SET NULL")
    )
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class PossibleDuplicateRow(IdTimestampMixin, Base):
    __tablename__ = "possible_duplicates"
    __table_args__ = (
        UniqueConstraint("job_a_id", "job_b_id"),
        CheckConstraint("job_a_id < job_b_id", name="ordered_pair"),
        CheckConstraint(_in("status", DUPLICATE_STATUSES), name="status_values"),
    )

    job_a_id: Mapped[UUID] = mapped_column(ForeignKey(f"{APP_SCHEMA}.jobs.id", ondelete="CASCADE"))
    job_b_id: Mapped[UUID] = mapped_column(ForeignKey(f"{APP_SCHEMA}.jobs.id", ondelete="CASCADE"))
    similarity: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    status: Mapped[str] = mapped_column(Text, server_default=text("'open'"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


CONTACT_CONFIDENCES = ("high", "medium", "low")
CONTACT_SOURCES = ("import", "typed", "mikasa")


class ContactRow(IdTimestampMixin, Base):
    """A person the user knows at a company (feature 002b). The user's own data, never AI input."""

    __tablename__ = "company_contacts"
    __table_args__ = (
        UniqueConstraint("company_id", "name_key", name="uq_company_contacts_company_name"),
        Index(
            "ix_company_contacts_company_link",
            "company_id",
            "link_key",
            postgresql_where=text("link_key IS NOT NULL"),
        ),
        CheckConstraint(
            "confidence IS NULL OR " + _in("confidence", CONTACT_CONFIDENCES), name="confidence"
        ),
        CheckConstraint("char_length(name) BETWEEN 1 AND 120", name="name_length"),
        CheckConstraint("char_length(name_key) BETWEEN 1 AND 120", name="name_key_not_empty"),
        CheckConstraint("char_length(role) <= 120", name="role_length"),
        CheckConstraint("char_length(linkedin_url) <= 500", name="linkedin_url_length"),
        CheckConstraint("char_length(email) <= 254", name="email_length"),
        CheckConstraint("phone IS NULL OR phone ~ '^[0-9 +()-]{5,30}$'", name="phone_shape"),
        CheckConstraint("char_length(note) <= 2000", name="note_length"),
        CheckConstraint(_in("source", CONTACT_SOURCES), name="source_values"),
    )

    company_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.companies.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(Text)
    name_key: Mapped[str] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    linkedin_url: Mapped[str | None] = mapped_column(Text)
    link_key: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)


class CompanyNoteRow(Base):
    """One free-text note per company; saving an empty note deletes the row (FR-010)."""

    __tablename__ = "company_notes"
    __table_args__ = (
        CheckConstraint("char_length(body) BETWEEN 1 AND 5000", name="body_length"),
        CheckConstraint(_in("source", CONTACT_SOURCES), name="source_values"),
    )

    company_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.companies.id", ondelete="CASCADE"), primary_key=True
    )
    body: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PipelineDetailsRow(Base):
    """The contact and the source of one pipeline job (feature 002e). The person's own data,
    never AI input. The spec's "pipeline contact" and "job source" are the columns of this row."""

    __tablename__ = "job_pipeline_details"
    __table_args__ = (
        CheckConstraint("source IS NULL OR " + _in("source", SOURCES), name="source_values"),
        CheckConstraint(
            "(source IS NOT DISTINCT FROM 'hiring_firm') = (firm_name IS NOT NULL)",
            name="firm_iff_hiring_firm",
        ),
        CheckConstraint(
            "contact_name IS NOT NULL OR (contact_role IS NULL AND contact_email IS NULL"
            " AND contact_phone IS NULL AND contact_linkedin IS NULL)",
            name="contact_has_name",
        ),
        CheckConstraint("char_length(contact_name) BETWEEN 1 AND 120", name="contact_name_length"),
        CheckConstraint("char_length(contact_role) <= 120", name="contact_role_length"),
        CheckConstraint("char_length(contact_email) <= 254", name="contact_email_length"),
        CheckConstraint(
            "contact_phone IS NULL OR contact_phone ~ '^[0-9 +()-]{5,30}$'",
            name="contact_phone_shape",
        ),
        CheckConstraint("char_length(contact_linkedin) <= 500", name="contact_linkedin_length"),
        CheckConstraint("char_length(firm_name) BETWEEN 1 AND 120", name="firm_name_length"),
        # the resume used (feature 002f): a link to the stored file, and a copy of its name and
        # day, so removing the file (link set to null) leaves the name behind as a note
        CheckConstraint("char_length(resume_name) BETWEEN 1 AND 255", name="resume_name_length"),
        CheckConstraint(
            "(resume_name IS NULL) = (resume_added_on IS NULL)", name="resume_snapshot_together"
        ),
        CheckConstraint(
            "resume_file_id IS NULL OR resume_name IS NOT NULL", name="resume_link_has_snapshot"
        ),
        Index("ix_job_pipeline_details_resume_file_id", "resume_file_id"),
    )

    job_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.jobs.id", ondelete="CASCADE"), primary_key=True
    )
    resume_file_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.resume_files.id", ondelete="SET NULL")
    )
    resume_name: Mapped[str | None] = mapped_column(Text)
    resume_added_on: Mapped[date | None] = mapped_column(Date)
    contact_name: Mapped[str | None] = mapped_column(Text)
    contact_role: Mapped[str | None] = mapped_column(Text)
    contact_email: Mapped[str | None] = mapped_column(Text)
    contact_phone: Mapped[str | None] = mapped_column(Text)
    contact_linkedin: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(Text)
    firm_name: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class InterviewRoundRow(IdTimestampMixin, Base):
    """One interview step of one job, numbered in the order added (feature 002e)."""

    __tablename__ = "interview_rounds"
    __table_args__ = (
        UniqueConstraint("job_id", "number", name="uq_interview_rounds_job_number"),
        CheckConstraint(_in("kind", ROUND_KINDS), name="kind_values"),
        CheckConstraint(_in("state", ROUND_STATES), name="state_values"),
        CheckConstraint("number >= 1", name="number_positive"),
        CheckConstraint("char_length(interviewers) <= 300", name="interviewers_length"),
        CheckConstraint("char_length(feedback) <= 10000", name="feedback_length"),
    )

    job_id: Mapped[UUID] = mapped_column(ForeignKey(f"{APP_SCHEMA}.jobs.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interviewers: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="scheduled")
    feedback: Mapped[str | None] = mapped_column(Text)


class InterviewQuestionRow(IdTimestampMixin, Base):
    """One question asked in a round, and the answer given (feature 002e)."""

    __tablename__ = "interview_questions"
    __table_args__ = (
        UniqueConstraint("round_id", "position", name="uq_interview_questions_round_position"),
        CheckConstraint("position >= 1", name="position_positive"),
        CheckConstraint("char_length(question) BETWEEN 1 AND 2000", name="question_length"),
        CheckConstraint("char_length(answer) <= 10000", name="answer_length"),
    )

    round_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.interview_rounds.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(Integer)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)


class PipelineSettingsRow(Base):
    """The pipeline's one settings row (feature 002f): the resume the person chose the last time
    they marked a job. Removing that file sets it back to nothing."""

    __tablename__ = "pipeline_settings"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    last_resume_file_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.resume_files.id", ondelete="SET NULL")
    )


class AlertSightingRow(IdTimestampMixin, Base):
    """One mention of a job in one alert email (feature 002c): the site, the link as the email gave
    it and the alert's date. A job found in alerts has one or more. The read-email record may be
    deleted (Disconnect); the sighting stays."""

    __tablename__ = "alert_sightings"
    __table_args__ = (
        # NULLs stay distinct on purpose (Disconnect sets read_message_id to NULL on all of them)
        UniqueConstraint(
            "job_id", "read_message_id", name="uq_alert_sightings_job_id_read_message_id"
        ),
        CheckConstraint(_in("site", ALERT_SITES), name="site_values"),
        CheckConstraint("char_length(link) <= 2000", name="link_length"),
        Index(
            "ix_alert_sightings_read_message_id",
            "read_message_id",
            postgresql_where=text("read_message_id IS NOT NULL"),
        ),
    )

    job_id: Mapped[UUID] = mapped_column(ForeignKey(f"{APP_SCHEMA}.jobs.id", ondelete="CASCADE"))
    read_message_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.mail_read_messages.id", ondelete="SET NULL")
    )
    site: Mapped[str] = mapped_column(Text)
    link: Mapped[str] = mapped_column(Text)
    alert_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
