"""005 T016: acceptance emails read in the mail check (FR-010, FR-012, FR-013, SC-002).

Fake Gmail over synthetic acceptances, real PostgreSQL. No AI is wired and any HTTP request fails
the test: an acceptance is read by a fixed reader and none of its links is opened."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from tests.integration.connections.test_record_request import a_contact, a_job, record, requests
from tests.workflow.mail.test_check import Env, the_check

from hiretitan.connections.infra.models import ConnectionAcceptanceRow
from hiretitan.connections_wiring import SqlAcceptanceSink
from hiretitan.mail.infra.models import MailReadMessageRow
from hiretitan.mail.workflow.check import CheckDeps
from hiretitan.mail_wiring import SqlAlertSink

ACCEPTANCES = Path(__file__).resolve().parents[2] / "fixtures" / "mail" / "acceptances"


def add(env: Env, name: str) -> None:
    """Copy one acceptance fixture into the mailbox, moved inside the check's 24-hour window."""
    raw = (ACCEPTANCES / f"{name}.eml").read_text("utf-8")
    raw = raw.replace("Wed, 02 Dec 2026 09:30:00 +0530", "Tue, 17 Nov 2026 08:00:00 +0530")
    (env.mailbox / "messages" / f"{name.replace('-', '_')}.eml").write_text(raw, "utf-8")


@pytest.fixture(autouse=True)
def no_http(monkeypatch: pytest.MonkeyPatch) -> None:
    async def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a mail check must not make an HTTP request")

    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)


@pytest.fixture(autouse=True)
def with_acceptances(env: Env) -> None:
    sink = SqlAlertSink(env.sessions, {}, (), SqlAcceptanceSink())
    env.deps = CheckDeps(**{**env.deps.__dict__, "sink": sink})


async def a_pending_request_for_dana(env: Env) -> None:
    async with env.sessions() as session:
        job_id = await a_job(session)
        dana = await a_contact(session, job_id, "Dana Fernandes")
        await record(session, job_id, contact_id=dana, sent_on=date(2026, 11, 10))


async def test_SC002_an_acceptance_marks_the_request_accepted_with_no_ai(env: Env) -> None:
    await a_pending_request_for_dana(env)
    add(env, "accept-01")

    run_id = await env.check()

    async with env.sessions() as session:
        [request] = await requests(session)
        stored = await session.scalar(select(ConnectionAcceptanceRow))
    assert (request.status, request.accepted_on) == ("accepted", date(2026, 11, 17))
    assert stored is not None
    assert (stored.outcome, stored.name) == ("matched", "Dana Fernandes")
    assert stored.profile_slug == "dana-fernandes-4b3c2d"
    check = await the_check(env, run_id)
    assert (check.acceptances, check.emails_read, check.emails_unreadable) == (1, 1, 0)


async def test_FR012_no_name_from_the_suggestions_block_is_stored(env: Env) -> None:
    await a_pending_request_for_dana(env)
    add(env, "accept-01")

    await env.check()

    async with env.sessions() as session:
        names = list(await session.scalars(select(ConnectionAcceptanceRow.name)))
    assert names == ["Dana Fernandes"]


async def test_FR010_an_acceptance_with_no_matching_request_is_kept_as_unmatched(env: Env) -> None:
    add(env, "accept-01")

    run_id = await env.check()

    async with env.sessions() as session:
        stored = await session.scalar(select(ConnectionAcceptanceRow))
    assert stored is not None
    assert stored.outcome == "unmatched"
    assert (await the_check(env, run_id)).acceptances == 1


async def test_FR013_other_mail_from_the_sender_keeps_only_its_message_id(env: Env) -> None:
    await a_pending_request_for_dana(env)
    add(env, "invitation-received")

    run_id = await env.check()

    async with env.sessions() as session:
        [request] = await requests(session)
        accepted = list(await session.scalars(select(ConnectionAcceptanceRow)))
        [message] = list(await session.scalars(select(MailReadMessageRow)))
    assert request.status == "pending"
    assert accepted == []
    assert (message.purpose, message.outcome, message.reader) == (
        "connection_update",
        "no_jobs",
        "ignored",
    )
    assert message.injection_signals == []
    assert (await the_check(env, run_id)).acceptances == 0


async def test_EC_an_acceptance_in_a_layout_the_reader_does_not_know_is_unreadable(
    env: Env,
) -> None:
    await a_pending_request_for_dana(env)
    add(env, "accept-text-only")

    run_id = await env.check()

    async with env.sessions() as session:
        [request] = await requests(session)
    assert request.status == "pending"
    check = await the_check(env, run_id)
    assert (check.emails_unreadable, check.acceptances) == (1, 0)


async def test_EC_a_headline_that_reads_like_instructions_is_flagged_and_not_obeyed(
    env: Env,
) -> None:
    await a_pending_request_for_dana(env)
    add(env, "accept-injection-headline")

    await env.check()

    async with env.sessions() as session:
        [request] = await requests(session)
        [message] = list(await session.scalars(select(MailReadMessageRow)))
        stored = await session.scalar(select(ConnectionAcceptanceRow))
    assert request.status == "accepted"  # the one request, for the right person; nothing else moved
    assert message.injection_signals  # flagged, as for alerts
    assert all(signal["excerpt"] == "" for signal in message.injection_signals)
    assert stored is not None
    assert stored.headline is not None  # kept as plain text for the person to read


async def test_SC003_the_same_email_is_never_read_twice(env: Env) -> None:
    await a_pending_request_for_dana(env)
    add(env, "accept-01")
    await env.check()

    again = await env.check()

    async with env.sessions() as session:
        stored = list(await session.scalars(select(ConnectionAcceptanceRow)))
    assert len(stored) == 1
    check = await the_check(env, again)
    assert (check.emails_skipped, check.acceptances) == (1, 0)
