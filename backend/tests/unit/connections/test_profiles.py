"""005 T004: profile-link slugs and exact names for matching acceptances (FR-011, R2)."""

from __future__ import annotations

import pytest

from hiretitan.connections.domain.profiles import profile_slug, same_name


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/in/priya-sharma-123",
        "https://linkedin.com/in/priya-sharma-123/",
        "http://in.linkedin.com/in/Priya-Sharma-123",
        "https://uk.linkedin.com/comm/in/priya-sharma-123?midToken=x&trk=y",
        "linkedin.com/in/priya-sharma-123",
        "https://www.linkedin.com/in/priya-sharma-123/details/experience/",
        "https://www.linkedin.com/in/priya%2Dsharma%2D123#top",
    ],
)
def test_R2_profile_links_give_one_slug(url: str) -> None:
    assert profile_slug(url) == "priya-sharma-123"


def test_R2_percent_encoded_letters_are_decoded() -> None:
    assert profile_slug("https://www.linkedin.com/in/j%C3%BCrgen") == "jürgen"


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "https://www.linkedin.com/company/acme",
        "https://www.linkedin.com/comm/mynetwork/discovery-see-all",
        "https://www.linkedin.com/comm/messaging/compose/abc",
        "https://www.linkedin.com/in/",
        "https://www.linkedin.com/send-invite/abc",
        "https://notlinkedin.com/in/priya",
        "https://linkedin.com.evil.example/in/priya",
        "ftp://www.linkedin.com/in/priya",
        "https://www.linkedin.com/in/" + "a" * 101,
        "javascript:alert(1)",
    ],
)
def test_R2_other_links_give_no_slug(url: str | None) -> None:
    assert profile_slug(url) is None


def test_FR011_names_match_exactly_after_normalising() -> None:
    assert same_name("Priya  Sharma", " priya sharma ")
    full_width = "".join(chr(ord(c) + 0xFEE0) for c in "PRIYA")
    assert same_name(f"{full_width} Sharma", "priya sharma")  # NFKC
    assert same_name("STRASSE", "straße")  # case-fold
    assert not same_name("Priya S.", "Priya Sharma")
    assert not same_name("Priya Sharma", "Priya Sharmaa")
    assert not same_name("", "")
