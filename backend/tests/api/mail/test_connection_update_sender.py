"""T014 (005 FR-013): invitations@linkedin.com is a built-in connection_update sender."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.api_main import create_app
from hiretitan.mail.api.senders import MailSendersApiDeps, create_senders_router
from hiretitan.mail.infra.repos import SendersRepo
from hiretitan.mail.infra.seed import load_seed
from hiretitan.mail_wiring import seed_mail_senders
from hiretitan.platform.config.settings import Settings

SEED = Path(__file__).resolve().parents[3] / "seed" / "mail_senders.yaml"
ADDRESS = "invitations@linkedin.com"


def test_FR013_seed_lists_the_sender_as_connection_update() -> None:
    mine = [s for s in load_seed(SEED) if s.address == ADDRESS]
    assert [(s.site, s.purpose) for s in mine] == [("linkedin", "connection_update")]


@dataclass
class Env:
    client: httpx.AsyncClient
    sessions: async_sessionmaker[AsyncSession]


@pytest.fixture
async def env(sessions: async_sessionmaker[AsyncSession], tmp_path: Path) -> AsyncIterator[Env]:
    await seed_mail_senders(sessions, SEED)
    app = create_app(
        Settings(),
        frontend_dist=tmp_path / "none",
        routers=[create_senders_router(MailSendersApiDeps(sessions=sessions))],
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield Env(client, sessions)


async def test_FR013_sender_is_listed_built_in_and_on(env: Env) -> None:
    items = (await env.client.get("/api/v1/mail/senders")).json()["items"]
    mine = [i for i in items if i["address"] == ADDRESS]
    assert len(mine) == 1
    assert mine[0]["purpose"] == "connection_update"
    assert mine[0]["site"] == "linkedin"
    assert mine[0]["built_in"] is True
    assert mine[0]["enabled"] is True


async def test_FR013_the_sender_never_joins_the_job_alert_or_confirmation_lists(env: Env) -> None:
    async with env.sessions() as session:
        repo = SendersRepo(session)
        assert ADDRESS not in await repo.enabled_addresses("job_alert")
        assert ADDRESS not in await repo.enabled_addresses("application_update")
        assert ADDRESS in await repo.enabled_addresses("connection_update")
