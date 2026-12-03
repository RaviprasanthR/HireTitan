"""004 T021: recording sent drafts over the API (FR-020, FR-025, FR-026). Nothing is sent."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.api_main import create_app
from hiretitan.drafts.api.drafts import DraftsApiDeps, create_drafts_router
from hiretitan.drafts.infra.models import OutreachDraftRow
from hiretitan.drafts_wiring import SqlContacts, SqlJobs, SqlProfileFacts, SqlSentStore
from hiretitan.platform.clock import FakeClock
from hiretitan.platform.config.settings import Settings
from hiretitan.search.infra.repos import JobsRepo

NOW = datetime(2026, 11, 28, 9, tzinfo=UTC)


class _Queue:
    async def enqueue(self, run_id: UUID, resume: object = None) -> None:
        raise AssertionError("recording a sent draft starts no run")


@dataclass
class Env:
    client: httpx.AsyncClient
    job_id: UUID
    draft_id: UUID


@pytest.fixture
async def env(sessions: async_sessionmaker[AsyncSession], tmp_path: Path) -> AsyncIterator[Env]:
    async with sessions() as session:
        job = await JobsRepo(session).add(
            company_name="Acme",
            title="Backend Engineer",
            first_seen_at=NOW,
            last_seen_at=NOW,
            description="d",
            state="explore",
        )
        draft = OutreachDraftRow(
            job_id=job.id,
            kind="email",
            recipient_name="Priya Rao",
            recipient_kind="recruiter",
            recipient_key="priya rao",
            status="ready",
            text="Hi Priya",
        )
        session.add(draft)
        await session.commit()
        job_id, draft_id = job.id, draft.id
    deps = DraftsApiDeps(
        sessions=sessions,
        queue=_Queue(),  # type: ignore[arg-type]
        jobs=SqlJobs(sessions),
        profile=SqlProfileFacts(sessions),
        contacts=SqlContacts(sessions),
        sent=SqlSentStore,
        clock=FakeClock(NOW),
    )
    app = create_app(
        Settings(), frontend_dist=tmp_path / "none", routers=[create_drafts_router(deps)]
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield Env(client, job_id, draft_id)


async def drafts(env: Env) -> list[dict[str, object]]:
    return (await env.client.get(f"/api/v1/jobs/{env.job_id}/drafts")).json()["drafts"]  # type: ignore[no-any-return]


async def test_FR026_mark_as_sent_needs_a_purpose_for_an_email(env: Env) -> None:
    missing = await env.client.post(f"/api/v1/drafts/{env.draft_id}/sent", json={})
    done = await env.client.post(
        f"/api/v1/drafts/{env.draft_id}/sent", json={"purpose": "application"}
    )

    assert (missing.status_code, missing.json()["reason"]) == (422, "purpose_needed")
    assert done.status_code == 201
    assert done.json()["job_state"] == "applied"
    [draft] = await drafts(env)
    assert (draft["sent_on"], draft["ask_sent"]) == ("2026-11-28", False)
    outreach = (await env.client.get(f"/api/v1/jobs/{env.job_id}/outreach")).json()["items"]
    assert [(o["channel"], o["purpose"]) for o in outreach] == [("email", "application")]


async def test_FR020_the_question_is_asked_once(env: Env) -> None:
    [draft] = await drafts(env)
    assert draft["ask_sent"] is True

    dismissed = await env.client.post(f"/api/v1/drafts/{env.draft_id}/sent/ask-dismissed")

    assert dismissed.status_code == 204
    [draft] = await drafts(env)
    assert (draft["ask_sent"], draft["sent_on"]) == (False, None)


async def written_at(
    sessions: async_sessionmaker[AsyncSession], draft_id: UUID, at: datetime
) -> None:
    async with sessions() as session:
        await session.execute(
            update(OutreachDraftRow).where(OutreachDraftRow.id == draft_id).values(updated_at=at)
        )
        await session.commit()


async def test_FR020_a_new_mikasa_conversation_asks_about_settled_drafts(
    env: Env, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await written_at(sessions, env.draft_id, NOW - timedelta(minutes=5))
    fresh = (await env.client.get("/api/v1/outreach/to-ask")).json()["items"]
    await written_at(sessions, env.draft_id, NOW - timedelta(hours=1))
    settled = (await env.client.get("/api/v1/outreach/to-ask")).json()["items"]
    await env.client.post(f"/api/v1/drafts/{env.draft_id}/sent/ask-dismissed")
    dismissed = (await env.client.get("/api/v1/outreach/to-ask")).json()["items"]

    assert fresh == []
    assert [
        (i["job_title"], i["kind"], i["recipient_name"], i["recipient_contact_id"]) for i in settled
    ] == [("Backend Engineer", "email", "Priya Rao", None)]  # a typed name: no contact yet
    assert dismissed == []


async def test_FR025_undo_over_the_api(env: Env) -> None:
    done = (
        await env.client.post(f"/api/v1/drafts/{env.draft_id}/sent", json={"purpose": "question"})
    ).json()

    undone = await env.client.post(f"/api/v1/outreach/{done['record_id']}/undo")
    missing = await env.client.post("/api/v1/outreach/00000000-0000-7000-8000-000000000000/undo")

    assert undone.status_code == 204
    assert missing.status_code == 404
    [draft] = await drafts(env)
    assert draft["sent_on"] is None


async def test_R5_a_linkedin_message_is_recorded_by_hand_with_no_draft(env: Env) -> None:
    done = await env.client.post(
        f"/api/v1/jobs/{env.job_id}/outreach",
        json={"channel": "linkedin_message", "sent_on": "2026-11-27"},
    )

    assert done.status_code == 201
    assert set(done.json()) == {"record_id", "job_state", "undo_until"}
    outreach = (await env.client.get(f"/api/v1/jobs/{env.job_id}/outreach")).json()["items"]
    assert [(o["channel"], o["draft_id"], o["sent_on"]) for o in outreach] == [
        ("linkedin_message", None, "2026-11-27")
    ]


async def test_R5_only_a_linkedin_message_can_be_recorded_this_way(env: Env) -> None:
    done = await env.client.post(
        f"/api/v1/jobs/{env.job_id}/outreach", json={"channel": "email", "sent_on": "2026-11-27"}
    )
    assert done.status_code == 422


async def test_R5_a_future_date_is_refused(env: Env) -> None:
    done = await env.client.post(
        f"/api/v1/jobs/{env.job_id}/outreach",
        json={"channel": "linkedin_message", "sent_on": "2026-12-25"},
    )
    assert done.status_code == 422
