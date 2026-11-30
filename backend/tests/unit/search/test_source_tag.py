"""004 T004 (FR-017): one source tag per job, from how it was applied to or found."""

from __future__ import annotations

import pytest

from hiretitan.search.domain.source_tag import SOURCE_TAGS, source_tag


@pytest.mark.parametrize(
    ("applied_via", "inquired_via", "kinds", "tag"),
    [
        ("linkedin", None, ["email_confirmation"], "linkedin"),
        ("wellfound", None, ["email_confirmation"], "wellfound"),
        ("company_site", None, ["email_confirmation"], "company_site"),
        ("email", None, ["paste"], "email"),
        (None, "connection_request", ["company_board"], "linkedin"),
        (None, "linkedin_message", ["paste"], "linkedin"),
        (None, "email", ["paste"], "email"),
        (None, None, ["company_board"], "search"),
        (None, None, ["careers_page"], "search"),
        (None, None, ["email_alert", "company_board"], "email_alert"),
        (None, None, ["paste"], "pasted"),
        (None, None, ["pasted_link"], "pasted"),
        (None, None, [], "search"),
    ],
)
def test_FR017_source_tag(
    applied_via: str | None, inquired_via: str | None, kinds: list[str], tag: str
) -> None:
    assert source_tag(applied_via, inquired_via, kinds) == tag
    assert tag in SOURCE_TAGS
