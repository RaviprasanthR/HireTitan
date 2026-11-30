"""004 T028 (FR-028, FR-028a): a pasted link is checked before anything is requested."""

from __future__ import annotations

import pytest

from hiretitan.search.domain.link_safety import check_link

OK = [
    "https://boards.greenhouse.io/acme/jobs/123",
    "https://jobs.lever.co/acme/abc",
    "http://careers.acme.example/jobs/42",
]
REFUSED = [
    ("file:///etc/passwd", "not_web_link"),
    ("javascript:alert(1)", "not_web_link"),
    ("ftp://acme.example/job", "not_web_link"),
    ("https://user:secret@acme.example/job", "has_credentials"),
    ("https://www.linkedin.com/jobs/view/123", "forbidden_site"),
    ("https://in.linkedin.com/jobs/view/123", "forbidden_site"),
    ("https://www.naukri.com/job-listings-1", "forbidden_site"),
    ("https://in.indeed.com/viewjob?jk=1", "forbidden_site"),
    ("https://www.indeed.co.uk/viewjob?jk=1", "forbidden_site"),
    ("https://wellfound.com/jobs/1", "forbidden_site"),
    ("https://angel.co/company/x/jobs/1", "forbidden_site"),
    ("https://cutshort.io/job/1", "forbidden_site"),
    ("https://www.instahyre.com/job-1", "forbidden_site"),
    ("https://www.foundit.in/job/1", "forbidden_site"),
    ("https://www.glassdoor.co.in/job-listing/1", "forbidden_site"),
    ("not a link", "not_web_link"),
    ("https://", "not_web_link"),
]


@pytest.mark.parametrize("url", OK)
def test_FR027_permitted_links_pass(url: str) -> None:
    assert check_link(url) is None


@pytest.mark.parametrize(("url", "reason"), REFUSED)
def test_FR028_refused_before_any_request(url: str, reason: str) -> None:
    refusal = check_link(url)
    assert refusal is not None
    assert refusal.reason == reason
    assert refusal.message


def test_FR028_a_look_alike_host_is_not_a_forbidden_site() -> None:
    assert check_link("https://notlinkedin.example/jobs/1") is None
    assert check_link("https://linkedin.com.evil.example/x") is None
