"""004 T002: migration 0030 adds application tracking (data-model.md)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

JOB = (
    "INSERT INTO app.jobs (id, company_name, title, description, state, first_seen_at, "
    "last_seen_at, applied_on, applied_via, inquired_on, inquired_via, created_at, updated_at) "
    "VALUES (gen_random_uuid(), 'Acme', 'Engineer', '', :state, now(), now(), :applied_on, "
    ":applied_via, :inquired_on, :inquired_via, now(), now())"
)


def _job(
    state: str,
    applied_via: str | None = None,
    inquired_via: str | None = None,
) -> dict[str, object]:
    return {
        "state": state,
        "applied_on": "2026-11-27" if state == "applied" else None,
        "applied_via": applied_via,
        "inquired_on": "2026-11-27" if state == "inquired" else None,
        "inquired_via": inquired_via,
    }


def test_T002_channels_and_tables(
    fresh_database_url: str, make_alembic_config: Callable[[str], Config]
) -> None:
    cfg = make_alembic_config(fresh_database_url)
    command.upgrade(cfg, "head")
    engine = create_engine(fresh_database_url)
    try:
        with engine.begin() as conn:
            conn.execute(text(JOB), _job("applied", applied_via="linkedin"))
            conn.execute(text(JOB), _job("inquired", inquired_via="connection_request"))
            conn.execute(text(JOB), _job("applied"))  # a mark made by hand has no channel
        for bad in (
            _job("applied", applied_via="carrier_pigeon"),
            _job("explore", applied_via="linkedin"),  # a channel only with its date
            _job("inquired", inquired_via="fax"),
        ):
            with engine.begin() as conn, pytest.raises(DBAPIError):
                conn.execute(text(JOB), bad)
        with engine.connect() as conn:
            tables = set(
                conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'app'")
                ).scalars()
            )
        assert {"application_readings", "outreach_records"} <= tables

        command.downgrade(cfg, "0029")
        command.upgrade(cfg, "head")
    finally:
        engine.dispose()
