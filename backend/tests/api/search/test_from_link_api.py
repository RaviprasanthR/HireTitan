"""004 T030: `POST /jobs/from-link` (contracts/rest-api.md, "Jobs"; FR-027, FR-028, SC-008).
The link reader is scripted here; it is tested on its own in tests/integration/search."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.api_main import create_app
from hiretitan.platform.clock import FakeClock
from hiretitan.platform.config.settings import Settings
from hiretitan.search.api.jobs import SearchJobsApiDeps, create_search_jobs_router
from hiretitan.search.infra.link_reader import PASTE, LinkJob, LinkRead
from hiretitan.search_wiring import SqlResumeLookup

NOW = datetime(2026, 11, 28, 9, tzinfo=UTC)
Reader = Callable[[str], Awaitable[LinkRead]]


async def read_ok(url: str) -> LinkRead:
    return LinkRead("read", LinkJob("We build APIs in Python.", url, "Backend Engineer"))


async def broken(url: str) -> LinkRead:
    raise RuntimeError("the reader fell over")


@pytest.fixture
def client_for(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> Callable[[Reader | None], Awaitable[httpx.AsyncClient]]:
    async def make(reader: Reader | None) -> httpx.AsyncClient:
        deps = SearchJobsApiDeps(
            sessions=sessions,
            queue=None,  # type: ignore[arg-type]
            clock=FakeClock(NOW),
            resume_lookup=SqlResumeLookup,
            read_link=reader,
        )
        app = create_app(
            Settings(), frontend_dist=tmp_path / "none", routers=[create_search_jobs_router(deps)]
        )
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    return make


@pytest.fixture
async def ok_client(
    client_for: Callable[..., Awaitable[httpx.AsyncClient]],
) -> AsyncIterator[httpx.AsyncClient]:
    async with await client_for(read_ok) as client:
        yield client


async def test_FR027_a_read_link_returns_the_job_to_add(ok_client: httpx.AsyncClient) -> None:
    response = await ok_client.post("/api/v1/jobs/from-link", json={"url": "https://a.example/j/1"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "read"
    assert data["job"]["title"] == "Backend Engineer"
    assert data["job"]["url"] == "https://a.example/j/1"


async def test_FR028_a_failing_reader_is_never_a_5xx(
    client_for: Callable[..., Awaitable[httpx.AsyncClient]],
) -> None:
    async with await client_for(broken) as client:
        response = await client.post("/api/v1/jobs/from-link", json={"url": "https://a.example/"})
    assert response.status_code == 200
    assert response.json()["status"] == "paste_needed"
    assert response.json()["message"].endswith(PASTE)


async def test_SC008_a_forbidden_site_asks_for_a_paste_through_the_real_guard(
    client_for: Callable[..., Awaitable[httpx.AsyncClient]], tmp_path: Path
) -> None:
    from hiretitan.search.infra.careers_page.fetcher import CareersPageFetcher
    from hiretitan.search.infra.descriptions.reader import DescriptionReader
    from hiretitan.search.infra.link_reader import LinkReader

    pages = CareersPageFetcher(tmp_path)
    reader = LinkReader(pages, DescriptionReader(pages))
    async with await client_for(reader.read) as client:
        response = await client.post(
            "/api/v1/jobs/from-link", json={"url": "https://www.naukri.com/job-listings-1"}
        )
    assert response.json()["reason"] == "forbidden_site"
