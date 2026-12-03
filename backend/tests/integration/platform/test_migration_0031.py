"""005 T002: migration 0031 adds connection tracking (data-model.md)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import DBAPIError

CONNECTION = (
    "INSERT INTO app.mail_connection (id, provider, address, state, connected_at, created_at, "
    "updated_at) VALUES (gen_random_uuid(), 'gmail', 'person@example.com', 'connected', now(), "
    "now(), now())"
)
WITH_ROLE = (
    "INSERT INTO app.mail_connection (id, provider, role, address, state, connected_at, "
    "created_at, updated_at) VALUES (gen_random_uuid(), 'gmail', :role, 'other@example.com', "
    "'connected', now(), now(), now())"
)
JOB = (
    "INSERT INTO app.jobs (id, company_name, title, description, state, first_seen_at, "
    "last_seen_at, created_at, updated_at) VALUES (gen_random_uuid(), 'Acme', 'Engineer', '', "
    "'explore', now(), now(), now(), now()) RETURNING id"
)
RECORD = (
    "INSERT INTO app.outreach_records (id, job_id, channel, sent_on, recorded_by, undo_until, "
    "created_at, updated_at) VALUES (gen_random_uuid(), :job, 'connection_request', "
    "'2026-12-01', :by, now(), now(), now()) RETURNING id"
)
REQUEST = (
    "INSERT INTO app.connection_requests (id, job_id, contact_id, contact_name, "
    "outreach_record_id, sent_on, status, accepted_on, messaged_on, closed_on, remind_on, "
    "created_at, updated_at) VALUES (gen_random_uuid(), :job, :contact, :name, :record, "
    "'2026-12-01', :status, :accepted_on, NULL, :closed_on, '2026-12-08', now(), now())"
)
ACCEPTANCE = (
    "INSERT INTO app.connection_acceptances (id, provider_message_id, received_at, name, "
    "headline, profile_slug, outcome, candidate_ids, created_at, updated_at) VALUES "
    "(gen_random_uuid(), :mid, now(), :name, :headline, :slug, :outcome, '{}', now(), now())"
)


def _record(conn: Connection, job: Any, by: str = "job_page") -> Any:
    return conn.execute(text(RECORD), {"job": job, "by": by}).scalar_one()


def _request(conn: Connection, job: Any, contact: Any = None, **over: Any) -> None:
    values: dict[str, Any] = {
        "job": job,
        "contact": contact,
        "name": "Priya Sharma",
        "record": _record(conn, job),
        "status": "pending",
        "accepted_on": None,
        "closed_on": None,
    }
    conn.execute(text(REQUEST), values | over)


def _contact(conn: Connection) -> Any:
    company = conn.execute(
        text(
            "INSERT INTO app.companies (id, origin, name, resolution) VALUES "
            "(gen_random_uuid(), 'user', 'Acme', 'unresolved') RETURNING id"
        )
    ).scalar_one()
    return conn.execute(
        text(
            "INSERT INTO app.company_contacts (id, company_id, name, name_key, source) VALUES "
            "(gen_random_uuid(), :c, 'Priya Sharma', 'priya sharma', 'typed') RETURNING id"
        ),
        {"c": company},
    ).scalar_one()


def _rejects(engine: Engine, sql: str, params: dict[str, Any]) -> None:
    with engine.begin() as conn, pytest.raises(DBAPIError):
        conn.execute(text(sql), params)


def test_T002_existing_connection_becomes_job_search(
    fresh_database_url: str, make_alembic_config: Callable[[str], Config]
) -> None:
    cfg = make_alembic_config(fresh_database_url)
    command.upgrade(cfg, "0030")
    engine = create_engine(fresh_database_url)
    try:
        with engine.begin() as conn:
            conn.execute(text(CONNECTION))
        command.upgrade(cfg, "0031")
        with engine.begin() as conn:
            assert conn.execute(text("SELECT role FROM app.mail_connection")).scalar() == (
                "job_search"
            )
            # FR-021: a second role is allowed, a second job-search row is not
            conn.execute(text(WITH_ROLE), {"role": "linkedin"})
        _rejects(engine, CONNECTION, {})
        _rejects(engine, WITH_ROLE, {"role": "other"})
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM app.mail_connection WHERE role = 'linkedin'"))
        command.downgrade(cfg, "0030")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM app.mail_connection")).scalar() == 1
        command.upgrade(cfg, "head")
    finally:
        engine.dispose()


def test_T002_connection_tables_and_rules(
    fresh_database_url: str, make_alembic_config: Callable[[str], Config]
) -> None:
    cfg = make_alembic_config(fresh_database_url)
    command.upgrade(cfg, "head")
    engine = create_engine(fresh_database_url)
    try:
        with engine.begin() as conn:
            job = conn.execute(text(JOB)).scalar_one()
            contact = _contact(conn)
            _request(conn, job, contact)
            # a closed request does not block a new one to the same person
            _request(conn, job, contact, status="gave_up", closed_on="2026-12-09")
            conn.execute(
                text(ACCEPTANCE),
                {
                    "mid": "m1",
                    "name": "Priya",
                    "headline": None,
                    "slug": None,
                    "outcome": "matched",
                },
            )
            conn.execute(
                text(
                    "INSERT INTO app.mail_senders (id, address, site, purpose, built_in, "
                    "enabled, created_at, updated_at) VALUES (gen_random_uuid(), "
                    "'someone@linkedin.com', 'linkedin', 'connection_update', false, true, "
                    "now(), now())"
                )
            )
            conn.execute(text("SELECT accounts, acceptances FROM app.mail_checks LIMIT 0"))

        # FR-003: a second open request to the same person for the same job
        with engine.begin() as conn, pytest.raises(DBAPIError):
            _request(conn, job, contact)
        # each status has its date
        with engine.begin() as conn, pytest.raises(DBAPIError):
            _request(conn, job, None, status="accepted")
        with engine.begin() as conn, pytest.raises(DBAPIError):
            _request(conn, job, None, status="gave_up")
        for bad in ({"status": "lost"}, {"name": ""}, {"name": "x" * 201}):
            with engine.begin() as conn, pytest.raises(DBAPIError):
                _request(conn, job, None, **bad)
        with engine.begin() as conn, pytest.raises(DBAPIError):
            _record(conn, job, by="carrier_pigeon")
        for bad_acc in (
            {"mid": "m1", "outcome": "matched"},  # read again: unique message id
            {"mid": "m2", "outcome": "lost"},
            {"mid": "m3", "outcome": "matched", "name": ""},
            {"mid": "m4", "outcome": "matched", "headline": "h" * 301},
            {"mid": "m5", "outcome": "matched", "slug": "s" * 101},
        ):
            params = {"name": "Priya", "headline": None, "slug": None} | bad_acc
            _rejects(engine, ACCEPTANCE, params)

        command.downgrade(cfg, "0030")
        command.upgrade(cfg, "head")
    finally:
        engine.dispose()
