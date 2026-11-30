"""004 T012 and T018: applications recorded from confirmations over the API (FR-013, FR-016,
FR-016a, SC-007, US1 AS6). Synthetic data only."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.api_main import create_app
from hiretitan.mail.api.applications import ApplicationsApiDeps, create_applications_router
from hiretitan.mail.application.ports import ReadEmail
from hiretitan.mail.domain.confirmations.readers import ConfirmationJob
from hiretitan.mail_wiring import SqlApplications, record_confirmation
from hiretitan.platform.clock import FakeClock
from hiretitan.platform.config.settings import Settings
from hiretitan.search.infra.models import JobRow
from hiretitan.search.infra.repos import JobsRepo

NOW = datetime(2026, 11, 28, 9, tzinfo=UTC)
URL = "/api/v1/mail/applications"


@dataclass
class Env:
    client: httpx.AsyncClient
    sessions: async_sessionmaker[AsyncSession]
    clock: FakeClock


@pytest.fixture
async def env(sessions: async_sessionmaker[AsyncSession], tmp_path: Path) -> AsyncIterator[Env]:
    clock = FakeClock(NOW)
    app = create_app(
        Settings(),
        frontend_dist=tmp_path / "none",
        routers=[
            create_applications_router(
                ApplicationsApiDeps(sessions, SqlApplications(sessions), clock)
            )
        ],
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield Env(client, sessions, clock)


async def read(env: Env, message_id: str, company: str = "Acme", title: str = "Engineer") -> None:
    job = ConfirmationJob(company, title, None, date(2026, 11, 27), "linkedin", "linkedin")
    email = ReadEmail(message_id, "jobs-noreply@linkedin.com", NOW, "read", "x", [], [], job)
    async with env.sessions() as session:
        await record_confirmation(session, email, None, NOW)  # type: ignore[arg-type]
        await session.commit()


async def items(env: Env, **params: object) -> list[dict[str, object]]:
    return (await env.client.get(URL, params=params)).json()["items"]  # type: ignore[no-any-return]


async def test_FR016a_the_notice_counts_until_the_summary_is_opened(env: Env) -> None:
    await read(env, "m1")
    await read(env, "m2", company="Initech")

    assert (await env.client.get(f"{URL}/notice")).json() == {"count": 2}
    assert len(await items(env, unseen=True)) == 2
    assert (await env.client.post(f"{URL}/seen")).status_code == 204
    assert (await env.client.get(f"{URL}/notice")).json() == {"count": 0}
    assert len(await items(env)) == 2


async def test_US1_AS6_undo_removes_a_created_job(env: Env) -> None:
    await read(env, "m1")
    [reading] = await items(env)

    response = await env.client.post(f"{URL}/{reading['id']}/undo")

    assert response.status_code == 200
    async with env.sessions() as session:
        assert await session.get(JobRow, reading["job_id"]) is None
    assert (await items(env))[0]["undone"] is True


async def test_FR016_undo_after_7_days_and_after_a_change_is_refused(env: Env) -> None:
    await read(env, "m1")
    await read(env, "m2", company="Initech")
    first, second = sorted(await items(env), key=lambda i: str(i["company"]))
    async with env.sessions() as session:
        row = await session.get(JobRow, second["job_id"])
        assert row is not None
        row.applied_on = date(2026, 11, 20)
        await session.commit()

    changed = await env.client.post(f"{URL}/{second['id']}/undo")
    env.clock.advance(timedelta(days=8))
    expired = await env.client.post(f"{URL}/{first['id']}/undo")
    missing = await env.client.post(f"{URL}/00000000-0000-7000-8000-000000000000/undo")

    assert (changed.status_code, changed.json()["reason"]) == (409, "changed_since")
    assert (expired.status_code, expired.json()["reason"]) == (409, "undo_expired")
    assert missing.status_code == 404


async def test_FR013_a_left_for_person_reading_is_resolved_once(env: Env) -> None:
    async with env.sessions() as session:
        for title in ("Engineer", "Engineer."):
            await JobsRepo(session).add(
                company_name="Acme",
                title=title,
                first_seen_at=NOW,
                last_seen_at=NOW,
                description="d",
                state="explore",
            )
        await session.commit()
    await read(env, "m1")
    [reading] = await items(env)
    assert reading["change"] == "left_for_person"
    assert len(reading["candidates"]) == 2  # type: ignore[arg-type]

    bad = await env.client.post(f"{URL}/{reading['id']}/resolve", json={})
    stranger = await env.client.post(
        f"{URL}/{reading['id']}/resolve", json={"job_id": "01900000-0000-7000-8000-000000000000"}
    )
    chosen = await env.client.post(
        f"{URL}/{reading['id']}/resolve",
        json={"job_id": reading["candidates"][1]["id"]},  # type: ignore[index]
    )
    again = await env.client.post(f"{URL}/{reading['id']}/resolve", json={"add_as_new": True})

    assert bad.status_code == 422
    assert (stranger.status_code, stranger.json()["reason"]) == (422, "not_a_candidate")
    assert chosen.status_code == 200
    assert (again.status_code, again.json()["reason"]) == (409, "already_resolved")
    async with env.sessions() as session:
        row = await session.get(JobRow, chosen.json()["job_id"])
        assert row is not None
        assert row.state == "applied"


async def test_EC_an_email_the_tables_refuse_skips_only_itself(env: Env) -> None:
    from hiretitan.mail_wiring import _record_application_email
    from hiretitan.search.domain.normalize import canonical_url

    link = "https://boards.example.com/acme/jobs/1"
    async with env.sessions() as session:  # a staged job already holds the link
        await JobsRepo(session).add(
            company_name="Acme",
            title="Engineer",
            first_seen_at=NOW,
            last_seen_at=NOW,
            description="d",
            state="staged",
            canonical_url=canonical_url(link),
        )
        await session.commit()
    clash = ConfirmationJob(
        "Acme", "Engineer", None, date(2026, 11, 27), "other", "other_site", link=link
    )
    good = ConfirmationJob("Initech", "Engineer", None, date(2026, 11, 27), "linkedin", "linkedin")
    emails = [
        ReadEmail(mid, "jobs-noreply@linkedin.com", NOW, "read", "x", [], [], job)
        for mid, job in (("m1", clash), ("m2", good))
    ]
    async with env.sessions() as session:
        changed = [
            await _record_application_email(session, e, None, NOW)  # type: ignore[arg-type]
            for e in emails
        ]
        await session.commit()

    assert changed == [0, 1]
    assert [i["company"] for i in await items(env)] == ["Initech"]
