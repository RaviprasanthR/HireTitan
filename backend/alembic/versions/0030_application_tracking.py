"""Application tracking (feature 004, data-model.md).

Confirmation emails become readings; jobs record how the person applied or reached out; drafts
can be marked sent; sent outreach is recorded. Nothing here sends anything.

Revision ID: 0030
Revises: 0029
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "app"


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


OLD_SITES = ("linkedin", "naukri", "indeed", "foundit", "instahyre", "cutshort", "other")
NEW_SITES = (*OLD_SITES[:-1], "wellfound", "workable", "other")
OLD_PURPOSES = ("job_alert",)
NEW_PURPOSES = ("job_alert", "application_update")
OLD_SOURCE_KINDS = ("company_board", "careers_page", "paste", "email_alert")
NEW_SOURCE_KINDS = (*OLD_SOURCE_KINDS, "email_confirmation", "pasted_link")
OLD_CONTACT_SOURCES = ("import", "typed")
NEW_CONTACT_SOURCES = ("import", "typed", "mikasa")
APPLIED_VIA = ("linkedin", "wellfound", "indeed", "naukri", "other_site", "company_site", "email")
INQUIRED_VIA = ("email", "linkedin_message", "connection_request")


def _swap(table: str, name: str, condition: str) -> None:
    op.drop_constraint(f"ck_{table}_{name}", table, type_="check", schema=S)
    op.create_check_constraint(f"ck_{table}_{name}", table, condition, schema=S)


def _timestamps() -> list[sa.Column[sa.DateTime]]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    _swap("mail_senders", "site_values", _in("site", NEW_SITES))
    _swap("mail_senders", "purpose_values", _in("purpose", NEW_PURPOSES))
    _swap("mail_read_messages", "purpose_values", _in("purpose", NEW_PURPOSES))
    _swap("job_sources", "kind_values", _in("kind", NEW_SOURCE_KINDS))
    _swap("company_contacts", "source_values", _in("source", NEW_CONTACT_SOURCES))

    op.add_column("jobs", sa.Column("applied_via", sa.Text()), schema=S)
    op.add_column("jobs", sa.Column("inquired_via", sa.Text()), schema=S)
    op.create_check_constraint(
        "ck_jobs_applied_via_values",
        "jobs",
        "applied_via IS NULL OR (applied_on IS NOT NULL AND "
        + _in("applied_via", APPLIED_VIA)
        + ")",
        schema=S,
    )
    op.create_check_constraint(
        "ck_jobs_inquired_via_values",
        "jobs",
        "inquired_via IS NULL OR (inquired_on IS NOT NULL AND "
        + _in("inquired_via", INQUIRED_VIA)
        + ")",
        schema=S,
    )

    op.add_column("outreach_drafts", sa.Column("sent_on", sa.Date()), schema=S)
    op.add_column(
        "outreach_drafts", sa.Column("sent_asked_at", sa.DateTime(timezone=True)), schema=S
    )

    op.create_table(
        "application_readings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("mail_check_id", sa.Uuid()),
        sa.Column("provider_message_id", sa.Text(), nullable=False),
        sa.Column("sender", sa.Text(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("platform", sa.Text(), nullable=False),
        sa.Column("read_by", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("company", sa.Text()),
        sa.Column("title", sa.Text()),
        sa.Column("place", sa.Text()),
        sa.Column("applied_on", sa.Date()),
        sa.Column("job_id", sa.Uuid()),
        sa.Column("change", sa.Text(), nullable=False),
        sa.Column(
            "before",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("undo_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("undone_at", sa.DateTime(timezone=True)),
        sa.Column("seen_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_application_readings"),
        sa.UniqueConstraint(
            "provider_message_id", name="uq_application_readings_provider_message_id"
        ),
        sa.ForeignKeyConstraint(
            ["mail_check_id"],
            [f"{S}.mail_checks.id"],
            name="fk_application_readings_mail_check_id_mail_checks",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            [f"{S}.jobs.id"],
            name="fk_application_readings_job_id_jobs",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "char_length(provider_message_id) BETWEEN 1 AND 64",
            name="ck_application_readings_id_length",
        ),
        sa.CheckConstraint(
            "char_length(sender) BETWEEN 3 AND 320", name="ck_application_readings_sender_length"
        ),
        sa.CheckConstraint(
            "char_length(platform) BETWEEN 1 AND 40", name="ck_application_readings_platform_length"
        ),
        sa.CheckConstraint(
            _in("read_by", ("fixed", "ai")), name="ck_application_readings_read_by_values"
        ),
        sa.CheckConstraint(
            _in("kind", ("confirmation", "alert", "unsure")),
            name="ck_application_readings_kind_values",
        ),
        sa.CheckConstraint(
            _in("change", ("created", "moved", "matched", "left_for_person", "none")),
            name="ck_application_readings_change_values",
        ),
        sa.CheckConstraint(
            "kind = 'confirmation' OR change = 'none'",
            name="ck_application_readings_change_only_confirmed",
        ),
        sa.CheckConstraint(
            "char_length(company) <= 120", name="ck_application_readings_company_length"
        ),
        sa.CheckConstraint(
            "char_length(title) <= 200", name="ck_application_readings_title_length"
        ),
        sa.CheckConstraint(
            "char_length(place) <= 200", name="ck_application_readings_place_length"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(before) = 'object'", name="ck_application_readings_before_object"
        ),
        schema=S,
    )
    op.create_index("ix_application_readings_job_id", "application_readings", ["job_id"], schema=S)
    op.create_index(
        "ix_application_readings_unseen",
        "application_readings",
        ["created_at"],
        schema=S,
        postgresql_where=sa.text("seen_at IS NULL"),
    )

    op.create_table(
        "outreach_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("draft_id", sa.Uuid()),
        sa.Column("contact_id", sa.Uuid()),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text()),
        sa.Column("sent_on", sa.Date(), nullable=False),
        sa.Column("recorded_by", sa.Text(), nullable=False),
        sa.Column(
            "before",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("undo_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("undone_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_outreach_records"),
        sa.ForeignKeyConstraint(
            ["job_id"], [f"{S}.jobs.id"], name="fk_outreach_records_job_id_jobs", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["draft_id"],
            [f"{S}.outreach_drafts.id"],
            name="fk_outreach_records_draft_id_outreach_drafts",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            [f"{S}.company_contacts.id"],
            name="fk_outreach_records_contact_id_company_contacts",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(_in("channel", INQUIRED_VIA), name="ck_outreach_records_channel_values"),
        sa.CheckConstraint(
            "purpose IS NULL OR " + _in("purpose", ("application", "question")),
            name="ck_outreach_records_purpose_values",
        ),
        sa.CheckConstraint(
            "(channel = 'email') = (purpose IS NOT NULL)",
            name="ck_outreach_records_purpose_iff_email",
        ),
        sa.CheckConstraint(
            _in("recorded_by", ("mikasa", "draft_page", "sent_card")),
            name="ck_outreach_records_recorded_by_values",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(before) = 'object'", name="ck_outreach_records_before_object"
        ),
        schema=S,
    )
    op.create_index("ix_outreach_records_job_id", "outreach_records", ["job_id"], schema=S)
    op.create_index(
        "ix_outreach_records_draft_id",
        "outreach_records",
        ["draft_id"],
        schema=S,
        postgresql_where=sa.text("draft_id IS NOT NULL"),
    )
    op.create_index(
        "ix_outreach_records_contact_id",
        "outreach_records",
        ["contact_id"],
        schema=S,
        postgresql_where=sa.text("contact_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("outreach_records", schema=S)
    op.drop_table("application_readings", schema=S)
    op.drop_column("outreach_drafts", "sent_asked_at", schema=S)
    op.drop_column("outreach_drafts", "sent_on", schema=S)
    op.drop_constraint("ck_jobs_inquired_via_values", "jobs", type_="check", schema=S)
    op.drop_constraint("ck_jobs_applied_via_values", "jobs", type_="check", schema=S)
    op.drop_column("jobs", "inquired_via", schema=S)
    op.drop_column("jobs", "applied_via", schema=S)
    op.execute("UPDATE app.company_contacts SET source = 'typed' WHERE source = 'mikasa'")
    _swap("company_contacts", "source_values", _in("source", OLD_CONTACT_SOURCES))
    op.execute("DELETE FROM app.job_sources WHERE kind IN ('email_confirmation', 'pasted_link')")
    _swap("job_sources", "kind_values", _in("kind", OLD_SOURCE_KINDS))
    op.execute("DELETE FROM app.mail_read_messages WHERE purpose = 'application_update'")
    _swap("mail_read_messages", "purpose_values", _in("purpose", OLD_PURPOSES))
    op.execute(
        "DELETE FROM app.mail_senders WHERE purpose = 'application_update' "
        "OR site IN ('wellfound', 'workable')"
    )
    _swap("mail_senders", "purpose_values", _in("purpose", OLD_PURPOSES))
    _swap("mail_senders", "site_values", _in("site", OLD_SITES))
