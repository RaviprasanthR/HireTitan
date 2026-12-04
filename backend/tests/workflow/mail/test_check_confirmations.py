"""004 T011: confirmations read in the mail check (FR-001, FR-003, FR-004, FR-010, FR-012, SC-001).

Fake Gmail over synthetic confirmations, real PostgreSQL. No AI is wired, and any HTTP request
fails the test: a confirmation's links are never opened (FR-012)."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from tests.workflow.mail.test_check import Env

from hiretitan.mail.infra.models import ApplicationReadingRow, MailReadMessageRow
from hiretitan.search.infra.models import JobRow

CONFIRMATIONS = Path(__file__).resolve().parents[2] / "fixtures" / "mail" / "confirmations"


def add_confirmations(env: Env) -> None:
    for eml in CONFIRMATIONS.glob("*.eml"):
        shutil.copy(eml, env.mailbox / "messages" / eml.name.replace("-", "_"))


@pytest.fixture(autouse=True)
def no_http(monkeypatch: pytest.MonkeyPatch) -> None:
    async def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a mail check must not make an HTTP request")

    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)


async def test_SC001_known_confirmations_become_applied_jobs_with_no_ai(env: Env) -> None:
    add_confirmations(env)

    await env.check()

    async with env.sessions() as session:
        jobs = {j.company_name: j for j in await session.scalars(select(JobRow))}
        readings = list(await session.scalars(select(ApplicationReadingRow)))
        purposes = set(await session.scalars(select(MailReadMessageRow.purpose)))
    assert set(jobs) == {"Acme", "Initech", "Globex", "Umbrella Inc.", "Hooli", "Stark Labs"}
    acme, initech, globex = jobs["Acme"], jobs["Initech"], jobs["Globex"]
    assert (acme.state, acme.applied_on, acme.applied_via) == (
        "applied",
        date(2026, 11, 16),
        "linkedin",
    )
    assert (acme.title, acme.location_text) == ("Software Engineer", "India (Remote)")
    assert (acme.ats_vendor, acme.requisition_id) == ("linkedin", "4123456789")
    assert initech.title == "Senior Engineer — Trading Systems"
    assert (initech.applied_via, initech.pay_text) == ("wellfound", "₹1500-2500K")
    assert initech.applied_on == date(2026, 11, 17)  # "You applied today" (FR-005)
    assert (globex.title, globex.applied_via) == ("Backend Engineer", "company_site")
    # LinkedIn's "similar jobs" block after the confirmation does not make it an alert
    umbrella = jobs["Umbrella Inc."]
    assert (umbrella.state, umbrella.title, umbrella.applied_on) == (
        "applied",
        "Platform Engineer",
        date(2026, 11, 17),
    )
    assert (jobs["Hooli"].title, jobs["Hooli"].applied_via) == (
        "Senior Engineer, Software",
        "company_site",
    )
    assert jobs["Stark Labs"].title == "Senior Software Engineer - Developer Tools & AI"
    assert {r.change for r in readings} == {"created"}
    assert {r.read_by for r in readings} == {"fixed"}
    assert purposes == {"application_update"}


async def test_FR003_a_confirmation_read_again_changes_nothing(env: Env) -> None:
    add_confirmations(env)
    await env.check()
    async with env.sessions() as session:
        await session.execute(MailReadMessageRow.__table__.delete())  # "Read the last day again"
        await session.commit()

    await env.check()

    async with env.sessions() as session:
        assert len(list(await session.scalars(select(JobRow)))) == 6
        assert len(list(await session.scalars(select(ApplicationReadingRow)))) == 6
