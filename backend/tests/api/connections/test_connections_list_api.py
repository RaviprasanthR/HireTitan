"""005 T024: GET /connections, every recorded request across jobs (FR-018, FR-020; US4 AS1-AS3).
Real PostgreSQL through the app, synthetic data."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete
from tests.api.connections.conftest import Env

from hiretitan.search.infra.models import ContactRow, JobRow


async def add(env: Env, job_id: UUID, name: str, sent_on: str) -> str:
    response = await env.client.post(
        f"/api/v1/jobs/{job_id}/connections",
        json={"new_contact": {"name": name, "role": "Recruiter"}, "sent_on": sent_on},
    )
    assert response.status_code == 201
    return str(response.json()["id"])


async def listed(env: Env, query: str = "") -> list[dict]:  # type: ignore[type-arg]
    response = await env.client.get(f"/api/v1/connections{query}")
    assert response.status_code == 200
    return response.json()  # type: ignore[no-any-return]


async def test_US4_AS1_every_request_newest_first_with_its_columns(env: Env) -> None:
    old = await add(env, env.job_id, "Asha Iyer", "2026-11-20")
    new = await add(env, env.other_job_id, "Ben Okafor", "2026-12-01")
    await env.client.post(f"/api/v1/connections/{old}/status", json={"status": "accepted"})

    rows = await listed(env)
    assert [r["id"] for r in rows] == [new, old]
    first = rows[0]
    assert first["contact"]["name"] == "Ben Okafor"
    assert first["contact"]["role"] == "Recruiter"
    assert first["job"]["title"] == "Platform Engineer"
    assert first["job"]["company"] == "Acme"
    assert (first["sent_on"], first["status"], first["days_since_change"]) == (
        "2026-12-01",
        "pending",
        2,
    )
    assert (rows[1]["status"], rows[1]["last_change_on"]) == ("accepted", "2026-12-03")


async def test_US4_AS2_the_status_filter(env: Env) -> None:
    pending = await add(env, env.job_id, "Asha Iyer", "2026-11-20")
    accepted = await add(env, env.other_job_id, "Ben Okafor", "2026-12-01")
    await env.client.post(f"/api/v1/connections/{accepted}/status", json={"status": "accepted"})

    assert [r["id"] for r in await listed(env, "?status=pending")] == [pending]
    assert [r["id"] for r in await listed(env, "?status=accepted")] == [accepted]
    assert await listed(env, "?status=gave_up") == []
    bad = await env.client.get("/api/v1/connections?status=sent")
    assert bad.status_code == 422


async def test_US4_AS3_a_deleted_job_takes_its_requests_away(env: Env) -> None:
    await add(env, env.job_id, "Asha Iyer", "2026-11-20")
    kept = await add(env, env.other_job_id, "Ben Okafor", "2026-12-01")
    async with env.sessions() as session:  # deleting a job leaves a tombstone first (Undo)
        job = await session.get_one(JobRow, env.job_id)
        job.state, job.inquired_on, job.inquired_via = "deleted", None, None
        await session.commit()
    assert [r["id"] for r in await listed(env)] == [kept]

    async with env.sessions() as session:
        await session.execute(delete(JobRow).where(JobRow.id == env.job_id))
        await session.commit()
    assert [r["id"] for r in await listed(env)] == [kept]


async def test_FR020_a_deleted_contact_leaves_the_request_with_its_name(env: Env) -> None:
    request_id = await add(env, env.job_id, "Asha Iyer", "2026-11-20")
    async with env.sessions() as session:
        await session.execute(delete(ContactRow).where(ContactRow.name == "Asha Iyer"))
        await session.commit()

    [row] = await listed(env)
    assert row["id"] == request_id
    assert (row["contact"], row["contact_name"]) == (None, "Asha Iyer")
