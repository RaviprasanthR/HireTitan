"""The one source tag a job row shows (feature 004, FR-017 and FR-017a). Pure.

How the person applied or reached out wins over where the job was found: a job found by a search
and applied to on LinkedIn shows LinkedIn.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

SOURCE_TAGS: Final = (
    "linkedin",
    "wellfound",
    "indeed",
    "naukri",
    "other_site",
    "company_site",
    "email_alert",
    "email",
    "pasted",
    "search",
)
_BY_INQUIRY: Final = {
    "email": "email",
    "linkedin_message": "linkedin",
    "connection_request": "linkedin",
}
_BY_KIND: Final = {
    "email_alert": "email_alert",
    "paste": "pasted",
    "pasted_link": "pasted",
    "email_confirmation": "other_site",
}


def source_tag(applied_via: str | None, inquired_via: str | None, kinds: Sequence[str]) -> str:
    if applied_via is not None and applied_via in SOURCE_TAGS:
        return applied_via
    if inquired_via in _BY_INQUIRY:
        return _BY_INQUIRY[inquired_via]
    for kind in kinds:  # the first source that says more than "a search found it"
        if kind in _BY_KIND:
            return _BY_KIND[kind]
    return "search"
