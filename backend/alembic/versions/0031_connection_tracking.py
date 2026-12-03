"""Connection tracking (feature 005, data-model.md).

LinkedIn connection requests the person sent for a job, the acceptance emails read for them, and a
second mail account for LinkedIn mail. Nothing here sends anything.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "app"


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


OLD_PURPOSES = ("job_alert", "application_update")
NEW_PURPOSES = (*OLD_PURPOSES, "connection_update")
OLD_RECORDED_BY = ("mikasa", "draft_page", "sent_card")
NEW_RECORDED_BY = (*OLD_RECORDED_BY, "job_page")
ROLES = ("job_search", "linkedin")
STATUSES = ("pending", "accepted", "messaged", "gave_up")
OUTCOMES = ("matched", "ambiguous", "unmatched", "resolved", "dismissed")
STATUS_DATES = (
    "(status <> 'accepted' OR accepted_on IS NOT NULL)"
    " AND (status <> 'messaged' OR messaged_on IS NOT NULL)"
    " AND (status <> 'gave_up' OR closed_on IS NOT NULL)"
)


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
    _swap("mail_senders", "purpose_values", _in("purpose", NEW_PURPOSES))
    _swap("mail_read_messages", "purpose_values", _in("purpose", NEW_PURPOSES))
    _swap("outreach_records", "recorded_by_values", _in("recorded_by", NEW_RECORDED_BY))

    # R6: one connection per role; an existing connection is the job-search account
    op.add_column(
        "mail_connection",
        sa.Column("role", sa.Text(), server_default="job_search", nullable=False),
        schema=S,
    )
    op.create_check_constraint(
        "ck_mail_connection_role_values", "mail_connection", _in("role", ROLES), schema=S
    )
    op.drop_constraint("uq_mail_connection_provider", "mail_connection", type_="unique", schema=S)
    op.create_unique_constraint(
        "uq_mail_connection_provider_role", "mail_connection", ["provider", "role"], schema=S
    )

    op.add_column(
        "mail_checks",
        sa.Column(
            "accounts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        schema=S,
    )
    op.add_column(
        "mail_checks",
        sa.Column("acceptances", sa.Integer(), server_default="0", nullable=False),
        schema=S,
    )
    op.create_check_constraint(
        "ck_mail_checks_accounts_array", "mail_checks", "jsonb_typeof(accounts) = 'array'", schema=S
    )
    op.create_check_constraint(
        "ck_mail_checks_acceptances_not_negative", "mail_checks", "acceptances >= 0", schema=S
    )

    op.create_table(
        "connection_acceptances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("mail_check_id", sa.Uuid()),
        sa.Column("provider_message_id", sa.Text(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("headline", sa.Text()),
        sa.Column("profile_slug", sa.Text()),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column(
            "candidate_ids",
            postgresql.ARRAY(sa.Uuid()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_connection_acceptances"),
        sa.UniqueConstraint(
            "provider_message_id", name="uq_connection_acceptances_provider_message_id"
        ),
        sa.ForeignKeyConstraint(
            ["mail_check_id"],
            [f"{S}.mail_checks.id"],
            name="fk_connection_acceptances_mail_check_id_mail_checks",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "char_length(provider_message_id) BETWEEN 1 AND 64",
            name="ck_connection_acceptances_id_length",
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 200", name="ck_connection_acceptances_name_length"
        ),
        sa.CheckConstraint(
            "char_length(headline) <= 300", name="ck_connection_acceptances_headline_length"
        ),
        sa.CheckConstraint(
            "char_length(profile_slug) <= 100", name="ck_connection_acceptances_slug_length"
        ),
        sa.CheckConstraint(
            _in("outcome", OUTCOMES), name="ck_connection_acceptances_outcome_values"
        ),
        schema=S,
    )

    op.create_table(
        "connection_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid()),
        sa.Column("contact_name", sa.Text(), nullable=False),
        sa.Column("outreach_record_id", sa.Uuid(), nullable=False),
        sa.Column("sent_on", sa.Date(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("accepted_on", sa.Date()),
        sa.Column("messaged_on", sa.Date()),
        sa.Column("closed_on", sa.Date()),
        sa.Column("acceptance_id", sa.Uuid()),
        sa.Column("remind_on", sa.Date(), nullable=False),
        sa.Column("message_asked_at", sa.DateTime(timezone=True)),
        sa.Column("stale_asked_at", sa.DateTime(timezone=True)),
        sa.Column(
            "previous",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("undo_until", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_connection_requests"),
        sa.UniqueConstraint("outreach_record_id", name="uq_connection_requests_outreach_record_id"),
        sa.ForeignKeyConstraint(
            ["job_id"],
            [f"{S}.jobs.id"],
            name="fk_connection_requests_job_id_jobs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            [f"{S}.company_contacts.id"],
            name="fk_connection_requests_contact_id_company_contacts",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["outreach_record_id"],
            [f"{S}.outreach_records.id"],
            name="fk_connection_requests_outreach_record_id_outreach_records",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["acceptance_id"],
            [f"{S}.connection_acceptances.id"],
            name="fk_connection_requests_acceptance_id_connection_acceptances",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "char_length(contact_name) BETWEEN 1 AND 200",
            name="ck_connection_requests_contact_name_length",
        ),
        sa.CheckConstraint(_in("status", STATUSES), name="ck_connection_requests_status_values"),
        sa.CheckConstraint(STATUS_DATES, name="ck_connection_requests_status_dates"),
        sa.CheckConstraint(
            "jsonb_typeof(previous) = 'object'", name="ck_connection_requests_previous_object"
        ),
        schema=S,
    )
    op.create_index("ix_connection_requests_job_id", "connection_requests", ["job_id"], schema=S)
    op.create_index(
        "uq_connection_requests_open",
        "connection_requests",
        ["job_id", "contact_id"],
        unique=True,
        schema=S,
        postgresql_where=sa.text("status IN ('pending', 'accepted')"),
    )


def downgrade() -> None:
    op.drop_table("connection_requests", schema=S)
    op.drop_table("connection_acceptances", schema=S)
    op.drop_constraint(
        "ck_mail_checks_acceptances_not_negative", "mail_checks", type_="check", schema=S
    )
    op.drop_constraint("ck_mail_checks_accounts_array", "mail_checks", type_="check", schema=S)
    op.drop_column("mail_checks", "acceptances", schema=S)
    op.drop_column("mail_checks", "accounts", schema=S)
    op.execute("DELETE FROM app.mail_connection WHERE role <> 'job_search'")
    op.drop_constraint(
        "uq_mail_connection_provider_role", "mail_connection", type_="unique", schema=S
    )
    op.create_unique_constraint(
        "uq_mail_connection_provider", "mail_connection", ["provider"], schema=S
    )
    op.drop_constraint("ck_mail_connection_role_values", "mail_connection", type_="check", schema=S)
    op.drop_column("mail_connection", "role", schema=S)
    op.execute(
        "UPDATE app.outreach_records SET recorded_by = 'mikasa' WHERE recorded_by = 'job_page'"
    )
    _swap("outreach_records", "recorded_by_values", _in("recorded_by", OLD_RECORDED_BY))
    op.execute("DELETE FROM app.mail_read_messages WHERE purpose = 'connection_update'")
    _swap("mail_read_messages", "purpose_values", _in("purpose", OLD_PURPOSES))
    op.execute("DELETE FROM app.mail_senders WHERE purpose = 'connection_update'")
    _swap("mail_senders", "purpose_values", _in("purpose", OLD_PURPOSES))
