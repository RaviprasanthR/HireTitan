"""Shared setup for the connection API tests (005): an app with the connections router over real
PostgreSQL, two Acme jobs and one contact. Synthetic data."""

from __future__ import annotations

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
from hiretitan.connections.application.acceptances import AcceptanceReading, take_acceptance
from hiretitan.connections_wiring import SqlNoticeStore, SqlRequestStore
from hiretitan.drafts_wiring import SqlSentStore
from hiretitan.platform.clock import FakeClock
from hiretitan.platform.config.settings import Settings
from hiretitan.search.domain.contacts import ContactFields
from hiretitan.search.infra.repos import CompaniesRepo, ContactsRepo, JobsRepo

NOW = datetime(2026, 12, 3, 9, tzinfo=UTC)
EMAIL_AT = datetime(2026, 12, 2, 8, 30, tzinfo=UTC)


@dataclass
class Env:
    client: httpx.AsyncClient
    sessions: async_sessionmaker[AsyncSession]
    job_id: UUID
    other_job_id: UUID
    contact_id: UUID
    clock: FakeClock

    async def send_acceptance(self, name: str, message_id: str, link: str | None = None) -> None:
        async with self.sessions() as session:
            reading = AcceptanceReading(message_id, None, EMAIL_AT, name, "Staff Engineer", link)
            await take_acceptance(SqlNoticeStore(session), reading, NOW)
            await session.commit()

    async def record(self, job_id: UUID, contact_ref: str) -> UUID:
        response = await self.client.post(
            f"/api/v1/jobs/{job_id}/connections",
            json={"contact_ref": contact_ref, "sent_on": "2026-12-01"},
        )
        assert response.status_code == 201
        return UUID(response.json()["id"])

    async def notices(self) -> list[dict]:  # type: ignore[type-arg]
        response = await self.client.get("/api/v1/connections/notices")
        assert response.status_code == 200
        return response.json()  # type: ignore[no-any-return]


@pytest.fixture
async def env(sessions: async_sessionmaker[AsyncSession], tmp_path: Path) -> AsyncIterator[Env]:
    async with sessions() as session:
        acme = await CompaniesRepo(session).add(name="Acme", origin="user", resolution="verified")
        jobs = JobsRepo(session)
        fields = {
            "company_name": "Acme",
            "company_id": acme.id,
            "first_seen_at": NOW,
            "last_seen_at": NOW,
            "description": "d",
            "state": "explore",
        }
        one = await jobs.add(title="Backend Engineer", **fields)
        two = await jobs.add(title="Platform Engineer", **fields)
        dana = await ContactsRepo(session).add(
            acme.id, ContactFields("Dana Fernandes", role="Staff Engineer"), source="typed"
        )
        await session.commit()
        ids = (one.id, two.id, dana.id)
    clock = FakeClock(NOW)
    deps = ConnectionsApiDeps(
        sessions=sessions,
        sent=SqlSentStore,
        store=SqlRequestStore,
        notices=SqlNoticeStore,
        clock=clock,
    )
    app = create_app(
        Settings(), frontend_dist=tmp_path / "none", routers=[create_connections_router(deps)]
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield Env(client, sessions, *ids, clock)
