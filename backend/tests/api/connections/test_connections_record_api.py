"""005 T008: recording connection requests over the API (FR-001, FR-003, FR-005, FR-019).
Synthetic data; nothing is sent."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.api_main import create_app
from hiretitan.connections.api.connections import ConnectionsApiDeps, create_connections_router
from hiretitan.connections_wiring import SqlNoticeStore, SqlRequestStore
from hiretitan.drafts_wiring import SqlSentStore
from hiretitan.platform.clock import FakeClock
from hiretitan.platform.config.settings import Settings
from hiretitan.search.domain.contacts import ContactFields
from hiretitan.search.infra.repos import CompaniesRepo, ContactsRepo, JobsRepo

NOW = datetime(2026, 12, 1, 9, tzinfo=UTC)


@dataclass
class Env:
    client: httpx.AsyncClient
    job_id: UUID
    contact_id: UUID


@pytest.fixture
async def env(sessions: async_sessionmaker[AsyncSession], tmp_path: Path) -> AsyncIterator[Env]:
    async with sessions() as session:
        acme = await CompaniesRepo(session).add(name="Acme", origin="user", resolution="verified")
        job = await JobsRepo(session).add(
            company_name="Acme",
            company_id=acme.id,
            title="Backend Engineer",
            first_seen_at=NOW,
            last_seen_at=NOW,
            description="d",
            state="explore",
        )
        priya = await ContactsRepo(session).add(
            acme.id,
            ContactFields(
                "Priya Rao", role="Engineering Manager", linkedin_url="https://linkedin.com/in/pr"
            ),
            source="typed",
        )
        await session.commit()
        job_id, contact_id = job.id, priya.id
    deps = ConnectionsApiDeps(
        sessions=sessions,
        sent=SqlSentStore,
        store=SqlRequestStore,
        notices=SqlNoticeStore,
        clock=FakeClock(NOW),
    )
    app = create_app(
        Settings(), frontend_dist=tmp_path / "none", routers=[create_connections_router(deps)]
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield Env(client, job_id, contact_id)


def url(env: Env) -> str:
    return f"/api/v1/jobs/{env.job_id}/connections"


async def test_FR001_FR019_record_a_picked_contact_and_list_it(env: Env) -> None:
    started = time.perf_counter()
    done = await env.client.post(url(env), json={"contact_ref": f"contact:{env.contact_id}"})
    elapsed = time.perf_counter() - started
    assert done.status_code == 201, done.text
    body = done.json()
    assert (body["status"], body["job_state"]) == ("pending", "inquired")
    assert elapsed < 0.3  # plan performance goal: recording answers in under 300 ms

    [item] = (await env.client.get(url(env))).json()
    assert item["id"] == body["id"]
    assert item["job"] == {
        "ref": f"job:{env.job_id}",
        "title": "Backend Engineer",
        "company": "Acme",
    }
    assert item["contact"] == {
        "ref": f"contact:{env.contact_id}",
        "name": "Priya Rao",
        "role": "Engineering Manager",
        "linkedin_url": "https://linkedin.com/in/pr",
    }
    assert (item["contact_name"], item["sent_on"], item["status"]) == (
        "Priya Rao",
        "2026-12-01",
        "pending",
    )
    assert (item["last_change_on"], item["days_since_change"]) == ("2026-12-01", 0)
    assert item["undo_until"] is not None
    assert item["outreach_record_id"]


async def test_FR003_a_second_open_request_is_refused_with_its_id(env: Env) -> None:
    first = await env.client.post(url(env), json={"contact_ref": f"contact:{env.contact_id}"})
    again = await env.client.post(url(env), json={"contact_ref": f"contact:{env.contact_id}"})
    assert again.status_code == 409
    assert (again.json()["reason"], again.json()["id"]) == ("already_recorded", first.json()["id"])


async def test_FR005_new_contacts(env: Env) -> None:
    same = await env.client.post(url(env), json={"new_contact": {"name": "priya rao"}})
    assert same.status_code == 409
    assert same.json()["reason"] == "same_name_contact"
    assert same.json()["contact_ref"] == f"contact:{env.contact_id}"

    new = await env.client.post(
        url(env), json={"new_contact": {"name": "Arjun Mehta", "role": "Recruiter"}}
    )
    assert new.status_code == 201
    names = sorted(i["contact_name"] for i in (await env.client.get(url(env))).json())
    assert names == ["Arjun Mehta"]


@pytest.mark.parametrize(
    ("body", "status", "reason"),
    [
        ({}, 422, "contact_or_new_contact"),
        ({"contact_ref": "contact:x", "new_contact": {"name": "A"}}, 422, "contact_or_new_contact"),
        ({"contact_ref": "job:00000000-0000-0000-0000-000000000001"}, 422, "invalid_ref"),
        ({"new_contact": {"name": "A"}, "sent_on": "2026-12-02"}, 422, "date_in_future"),
    ],
)
async def test_refusals(env: Env, body: dict[str, object], status: int, reason: str) -> None:
    answer = await env.client.post(url(env), json=body)
    assert (answer.status_code, answer.json()["reason"]) == (status, reason)


async def test_an_unknown_job(env: Env) -> None:
    missing = "/api/v1/jobs/00000000-0000-0000-0000-000000000009/connections"
    answer = await env.client.post(missing, json={"new_contact": {"name": "A"}})
    assert answer.status_code == 404
    assert (await env.client.get(missing)).status_code == 404
