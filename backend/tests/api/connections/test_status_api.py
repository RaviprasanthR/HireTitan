"""005 T021: POST /connections/{id}/status, /keep-waiting and /undo (FR-006, FR-007, FR-009, FR-015;
US3 AS2-AS4). Real PostgreSQL through the app, synthetic data."""

from __future__ import annotations

from datetime import timedelta

from tests.api.connections.conftest import NOW, Env


async def test_FR009_mark_accepted_by_hand(env: Env) -> None:
    request_id = await env.record(env.job_id, f"contact:{env.contact_id}")
    response = await env.client.post(
        f"/api/v1/connections/{request_id}/status", json={"status": "accepted"}
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["accepted_on"]) == ("accepted", NOW.date().isoformat())
    assert [n["kind"] for n in await env.notices()] == ["accepted"]


async def test_FR007_a_refused_change_is_409_not_allowed(env: Env) -> None:
    request_id = await env.record(env.job_id, f"contact:{env.contact_id}")
    url = f"/api/v1/connections/{request_id}/status"
    assert (await env.client.post(url, json={"status": "gave_up"})).status_code == 200
    refused = await env.client.post(url, json={"status": "accepted"})
    assert refused.status_code == 409
    assert refused.json()["reason"] == "not_allowed"


async def test_FR009_only_accepted_or_gave_up_can_be_set(env: Env) -> None:
    request_id = await env.record(env.job_id, f"contact:{env.contact_id}")
    response = await env.client.post(
        f"/api/v1/connections/{request_id}/status", json={"status": "messaged"}
    )
    assert response.status_code == 422


async def test_unknown_request_is_404(env: Env) -> None:
    response = await env.client.post(
        "/api/v1/connections/00000000-0000-0000-0000-000000000000/status",
        json={"status": "accepted"},
    )
    assert response.status_code == 404


async def test_US3_AS2_keep_waiting(env: Env) -> None:
    request_id = await env.record(env.job_id, f"contact:{env.contact_id}")
    response = await env.client.post(f"/api/v1/connections/{request_id}/keep-waiting")
    assert response.status_code == 200
    assert response.json()["status"] == "pending"


async def test_SC008_undo_and_its_refusals(env: Env) -> None:
    request_id = await env.record(env.job_id, f"contact:{env.contact_id}")
    undo = f"/api/v1/connections/{request_id}/undo"
    nothing = await env.client.post(undo)
    assert (nothing.status_code, nothing.json()["reason"]) == (409, "nothing_to_undo")

    await env.client.post(f"/api/v1/connections/{request_id}/status", json={"status": "gave_up"})
    done = await env.client.post(undo)
    assert done.status_code == 200
    assert (done.json()["status"], done.json()["closed_on"]) == ("pending", None)

    await env.client.post(f"/api/v1/connections/{request_id}/status", json={"status": "gave_up"})
    env.clock.advance(timedelta(days=8))
    late = await env.client.post(undo)
    assert (late.status_code, late.json()["reason"]) == (409, "undo_expired")
