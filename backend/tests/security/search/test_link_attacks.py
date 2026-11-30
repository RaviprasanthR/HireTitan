"""004 T029, SC-009: harmful pasted links are refused and no request reaches the target
(FR-028a, FR-028b). Requests are intercepted; nothing touches the network."""

from __future__ import annotations

from pathlib import Path

import pytest
import respx

from hiretitan.search.infra.careers_page.fetcher import MAX_BODY_BYTES, CareersPageFetcher
from hiretitan.search.infra.descriptions.reader import DescriptionReader
from hiretitan.search.infra.link_reader import PASTE, LinkReader

HTML = {"content-type": "text/html; charset=utf-8"}


async def dns(host: str) -> list[str]:
    inside = {
        "localhost": ["127.0.0.1"],
        "inside.example.com": ["10.0.0.5"],
        "metadata.example.com": ["169.254.169.254"],
    }
    return inside.get(host, ["93.184.216.34"])


async def no_wait(_seconds: float) -> None:
    return None


@pytest.fixture
def reader(tmp_path: Path) -> LinkReader:
    pages = CareersPageFetcher(tmp_path, sleep=no_wait, resolve=dns, timeout_seconds=10)
    return LinkReader(pages, DescriptionReader(pages, sleep=no_wait))


@pytest.mark.parametrize(
    ("link", "reason"),
    [
        ("http://localhost:8000/api/v1/health", "private_address"),
        ("http://127.0.0.1/", "private_address"),
        ("http://192.168.1.1/admin", "private_address"),
        ("http://[::1]/", "private_address"),
        ("http://inside.example.com/jobs", "private_address"),  # a name that resolves inside
        ("http://metadata.example.com/latest", "private_address"),
        ("file:///etc/passwd", "not_web_link"),
        ("javascript:alert(1)", "not_web_link"),
        ("ftp://careers.example.com/jobs", "not_web_link"),
        ("https://user:secret@careers.example.com/jobs", "has_credentials"),
        ("https://in.indeed.com/viewjob?jk=1", "forbidden_site"),
        ("https://naukri.com/job/1", "forbidden_site"),
    ],
)
async def test_SC009_a_harmful_link_is_refused_with_no_request(
    reader: LinkReader, link: str, reason: str
) -> None:
    with respx.mock(assert_all_mocked=True) as mock:
        result = await reader.read(link)
        assert not mock.calls
    assert (result.status, result.reason) == ("paste_needed", reason)
    assert result.message is not None
    assert result.message.endswith(PASTE)


@pytest.mark.parametrize(
    ("target", "reason"),
    [
        ("http://127.0.0.1/admin", "private_address"),
        ("http://inside.example.com/", "private_address"),
        ("https://www.linkedin.com/jobs/view/1", "forbidden_site"),
        ("https://user:pw@careers.example.com/x", "has_credentials"),
    ],
)
async def test_SC009_a_redirect_to_a_harmful_target_is_not_followed(
    reader: LinkReader, target: str, reason: str
) -> None:
    start = "https://careers.example.com/jobs/1"
    with respx.mock(assert_all_mocked=True) as mock:
        mock.get("https://careers.example.com/robots.txt").respond(404)
        mock.get(start).respond(302, headers={"location": target})
        result = await reader.read(start)
        assert [str(c.request.url) for c in mock.calls] == [
            "https://careers.example.com/robots.txt",
            start,
        ]
    assert (result.status, result.reason) == ("paste_needed", reason)


async def test_SC009_a_long_redirect_chain_stops(reader: LinkReader) -> None:
    with respx.mock(assert_all_called=False) as mock:
        mock.get("https://careers.example.com/robots.txt").respond(404)
        for n in range(6):
            mock.get(f"https://careers.example.com/{n}").respond(
                302, headers={"location": f"https://careers.example.com/{n + 1}"}
            )
        result = await reader.read("https://careers.example.com/0")
    assert (result.status, result.reason) == ("paste_needed", "too_many_redirects")


async def test_SC009_an_oversized_page_is_not_read(reader: LinkReader) -> None:
    page = "https://careers.example.com/big"
    with respx.mock() as mock:
        mock.get("https://careers.example.com/robots.txt").respond(404)
        mock.get(page).respond(200, content=b"x" * (MAX_BODY_BYTES + 1), headers=HTML)
        result = await reader.read(page)
    assert (result.status, result.reason) == ("paste_needed", "too_large")
