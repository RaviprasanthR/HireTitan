"""Connection tracking tables (feature 005, data-model.md, migration 0031).

A request records an invitation the person sent themselves; HireTitan never sends one
(constitution I). An acceptance keeps what was read from the email, never its body.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from hiretitan.platform.db import APP_SCHEMA, Base, IdTimestampMixin

STATUSES = ("pending", "accepted", "messaged", "gave_up")
OUTCOMES = ("matched", "ambiguous", "unmatched", "resolved", "dismissed")
STATUS_DATES = (
    "(status <> 'accepted' OR accepted_on IS NOT NULL)"
    " AND (status <> 'messaged' OR messaged_on IS NOT NULL)"
    " AND (status <> 'gave_up' OR closed_on IS NOT NULL)"
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class ConnectionAcceptanceRow(IdTimestampMixin, Base):
    """One "accepted your invitation" email that was read (R1). Read again: no change."""

    __tablename__ = "connection_acceptances"
    __table_args__ = (
        UniqueConstraint("provider_message_id"),
        CheckConstraint("char_length(provider_message_id) BETWEEN 1 AND 64", name="id_length"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("char_length(headline) <= 300", name="headline_length"),
        CheckConstraint("char_length(profile_slug) <= 100", name="slug_length"),
        CheckConstraint(_in("outcome", OUTCOMES), name="outcome_values"),
    )

    mail_check_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.mail_checks.id", ondelete="SET NULL")
    )
    provider_message_id: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    name: Mapped[str] = mapped_column(Text)
    headline: Mapped[str | None] = mapped_column(Text)
    profile_slug: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)
    candidate_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default=text("'{}'"))


class ConnectionRequestRow(IdTimestampMixin, Base):
    """A LinkedIn invitation the person sent for a job and recorded (FR-001, FR-007)."""

    __tablename__ = "connection_requests"
    __table_args__ = (
        UniqueConstraint("outreach_record_id"),
        CheckConstraint("char_length(contact_name) BETWEEN 1 AND 200", name="contact_name_length"),
        CheckConstraint(_in("status", STATUSES), name="status_values"),
        CheckConstraint(STATUS_DATES, name="status_dates"),
        CheckConstraint("jsonb_typeof(previous) = 'object'", name="previous_object"),
        Index("ix_connection_requests_job_id", "job_id"),
        # FR-003: one open request per person per job
        Index(
            "uq_connection_requests_open",
            "job_id",
            "contact_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'accepted')"),
        ),
    )

    job_id: Mapped[UUID] = mapped_column(ForeignKey(f"{APP_SCHEMA}.jobs.id", ondelete="CASCADE"))
    contact_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.company_contacts.id", ondelete="SET NULL")
    )
    contact_name: Mapped[str] = mapped_column(Text)
    outreach_record_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.outreach_records.id", ondelete="CASCADE")
    )
    sent_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text)
    accepted_on: Mapped[date | None] = mapped_column(Date)
    messaged_on: Mapped[date | None] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)
    acceptance_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{APP_SCHEMA}.connection_acceptances.id", ondelete="SET NULL")
    )
    remind_on: Mapped[date] = mapped_column(Date)
    message_asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stale_asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    previous: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    undo_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
