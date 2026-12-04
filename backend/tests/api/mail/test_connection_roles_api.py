"""005 T027: connecting, showing and disconnecting the job-search and the LinkedIn Gmail account
(FR-021..FR-026, US5 AS1, AS4, AS5; research R6). Fake Google, real DB, synthetic addresses."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.api.mail.test_connection_api import Env, build, save_credentials

from hiretitan.mail.infra.repos import ConnectionRepo

JOB_ADDRESS = "jobseeker@example.invalid"
LINKEDIN_ADDRESS = "social@example.invalid"
JOB_TOKEN = "1//0g-synthetic-job-search-token-0002"
LINKEDIN_TOKEN = "1//0g-synthetic-linkedin-token-0003"


@pytest.fixture
async def env(sessions: async_sessionmaker[AsyncSession], tmp_path: Path) -> AsyncIterator[Env]:
    made = build(sessions, tmp_path, {})
    await save_credentials(made)
    yield made
    await made.client.aclose()


async def connect(
    env: Env, role: str | None, *, address: str, token: str, code: str = "the-code"
) -> httpx.Response:
    env.google.address, env.google.refresh_token = address, token
    url = "/api/v1/mail/connect" + (f"?role={role}" if role else "")
    started = await env.client.post(url)
    assert started.status_code == 200, started.text
    state = parse_qs(urlsplit(started.json()["authorize_url"]).query)["state"][0]
    # the redirect carries no role: the one-time state remembers it (R6)
    return await env.client.get(
        "/api/v1/mail/google/callback", params={"code": code, "state": state}
    )


async def accounts(env: Env) -> dict[str, dict]:  # type: ignore[type-arg]
    body = (await env.client.get("/api/v1/mail/connection")).json()
    return {a["role"]: a for a in body["accounts"]}


async def test_FR021_by_default_linkedin_mail_comes_from_the_job_search_account(env: Env) -> None:
    shown = await accounts(env)

    assert shown["job_search"]["state"] == "not_connected"
    assert shown["linkedin"] == {
        "role": "linkedin",
        "state": "same_as_job_search",
        "address": None,
        "connected_at": None,
        "last_error": None,
    }


async def test_US5_AS1_a_different_linkedin_account_is_connected_on_its_own(env: Env) -> None:
    await connect(env, None, address=JOB_ADDRESS, token=JOB_TOKEN)

    done = await connect(env, "linkedin", address=LINKEDIN_ADDRESS, token=LINKEDIN_TOKEN)

    assert done.headers["location"] == "/settings?gmail=connected"
    shown = await accounts(env)
    assert (shown["job_search"]["state"], shown["job_search"]["address"]) == (
        "connected",
        JOB_ADDRESS,
    )
    assert (shown["linkedin"]["state"], shown["linkedin"]["address"]) == (
        "connected",
        LINKEDIN_ADDRESS,
    )
    assert shown["linkedin"]["connected_at"] is not None
    assert env.secrets.read("job_search").refresh_token == JOB_TOKEN
    assert env.secrets.read("linkedin").refresh_token == LINKEDIN_TOKEN


async def test_FR021_the_top_level_fields_stay_the_job_search_accounts(env: Env) -> None:
    await connect(env, None, address=JOB_ADDRESS, token=JOB_TOKEN)
    await connect(env, "linkedin", address=LINKEDIN_ADDRESS, token=LINKEDIN_TOKEN)

    body = (await env.client.get("/api/v1/mail/connection")).json()

    assert (body["state"], body["address"]) == ("connected", JOB_ADDRESS)


async def test_US5_AS4_the_same_address_is_forgotten_not_revoked(env: Env) -> None:
    await connect(env, None, address=JOB_ADDRESS, token=JOB_TOKEN)
    env.google.calls.clear()

    done = await connect(env, "linkedin", address=JOB_ADDRESS, token=LINKEDIN_TOKEN)

    assert done.headers["location"] == "/settings?gmail=error&reason=same_account"
    assert (await accounts(env))["linkedin"]["state"] == "same_as_job_search"
    assert env.secrets.read("linkedin").refresh_token is None
    # revoking a token for the same Google user and client can end the job-search grant too
    assert "revoke" not in env.google.calls
    assert env.google.revoked == []
    assert env.secrets.read("job_search").refresh_token == JOB_TOKEN


async def test_EC_a_linkedin_account_without_a_job_search_account(env: Env) -> None:
    done = await connect(env, "linkedin", address=LINKEDIN_ADDRESS, token=LINKEDIN_TOKEN)

    assert done.headers["location"] == "/settings?gmail=connected"
    shown = await accounts(env)
    assert shown["job_search"]["state"] == "not_connected"
    assert shown["linkedin"]["state"] == "connected"


async def test_US5_AS5_disconnect_linkedin_leaves_the_job_search_account(env: Env) -> None:
    await connect(env, None, address=JOB_ADDRESS, token=JOB_TOKEN)
    await connect(env, "linkedin", address=LINKEDIN_ADDRESS, token=LINKEDIN_TOKEN)

    gone = await env.client.delete("/api/v1/mail/connection?role=linkedin")

    assert gone.status_code == 200
    assert gone.json() == {"revoked": True}
    assert env.google.revoked == [LINKEDIN_TOKEN]  # only that account's access is handed back
    shown = await accounts(env)
    assert shown["linkedin"]["state"] == "same_as_job_search"  # a Disconnect goes back (FR-025)
    assert shown["job_search"]["state"] == "connected"
    assert env.secrets.read("linkedin").refresh_token is None
    assert env.secrets.read("job_search").refresh_token == JOB_TOKEN


async def test_FR025_disconnect_job_search_leaves_the_linkedin_account(env: Env) -> None:
    await connect(env, None, address=JOB_ADDRESS, token=JOB_TOKEN)
    await connect(env, "linkedin", address=LINKEDIN_ADDRESS, token=LINKEDIN_TOKEN)

    await env.client.delete("/api/v1/mail/connection")

    assert env.google.revoked == [JOB_TOKEN]
    shown = await accounts(env)
    assert shown["job_search"]["state"] == "not_connected"
    assert shown["linkedin"]["state"] == "connected"
    assert env.secrets.read("linkedin").refresh_token == LINKEDIN_TOKEN


async def test_FR022_reconnecting_linkedin_hands_back_only_its_own_old_token(env: Env) -> None:
    await connect(env, None, address=JOB_ADDRESS, token=JOB_TOKEN)
    await connect(env, "linkedin", address=LINKEDIN_ADDRESS, token=LINKEDIN_TOKEN)

    await connect(env, "linkedin", address=LINKEDIN_ADDRESS, token="1//0g-synthetic-new-0004")

    assert env.google.revoked == [LINKEDIN_TOKEN]
    assert env.secrets.read("linkedin").refresh_token == "1//0g-synthetic-new-0004"
    assert env.secrets.read("job_search").refresh_token == JOB_TOKEN


async def test_FR026_a_refused_sign_in_for_linkedin_keeps_what_was_there(env: Env) -> None:
    started = await env.client.post("/api/v1/mail/connect?role=linkedin")
    state = parse_qs(urlsplit(started.json()["authorize_url"]).query)["state"][0]

    refused = await env.client.get(
        "/api/v1/mail/google/callback", params={"error": "access_denied", "state": state}
    )

    assert refused.headers["location"] == "/settings?gmail=error&reason=denied"
    assert (await accounts(env))["linkedin"]["state"] == "same_as_job_search"


async def test_FR021_an_unknown_role_is_refused(env: Env) -> None:
    assert (await env.client.post("/api/v1/mail/connect?role=work")).status_code == 422
    assert (await env.client.delete("/api/v1/mail/connection?role=work")).status_code == 422


async def test_FR024_a_failed_linkedin_account_is_the_only_one_marked_reconnect(env: Env) -> None:
    await connect(env, None, address=JOB_ADDRESS, token=JOB_TOKEN)
    await connect(env, "linkedin", address=LINKEDIN_ADDRESS, token=LINKEDIN_TOKEN)

    await env.service.mark_needs_reconnect("Gmail access has ended.", "linkedin")

    shown = await accounts(env)
    assert shown["linkedin"]["state"] == "needs_reconnect"
    assert shown["linkedin"]["last_error"] == "Gmail access has ended."
    assert shown["job_search"]["state"] == "connected"
    async with env.sessions() as session:
        assert (await ConnectionRepo(session).get("job_search")) is not None
