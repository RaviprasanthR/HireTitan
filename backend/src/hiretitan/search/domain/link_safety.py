"""Is a pasted job link one HireTitan may read at all (feature 004, FR-028, FR-028a)? Pure.

Checked before any request, and again for every redirect: only plain web links, no user name or
password in the address, and never a site whose terms forbid automated reading (constitution
VII). Private and local addresses are refused by the fetcher, which resolves the name first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlsplit

# hosts (and their sub-domains) that must never be requested; ``*`` stands for any country ending
FORBIDDEN: Final = (
    "linkedin.com",
    "naukri.com",
    "indeed.*",
    "wellfound.com",
    "angel.co",
    "cutshort.io",
    "instahyre.com",
    "foundit.in",
    "glassdoor.*",
)
_COUNTRY_END: Final = r"(?:com|co\.[a-z]{2}|[a-z]{2}|com\.[a-z]{2})"


def _pattern(entry: str) -> re.Pattern[str]:
    base = re.escape(entry.removesuffix(".*"))
    end = r"\." + _COUNTRY_END if entry.endswith(".*") else ""
    return re.compile(rf"(?:^|\.){base}{end}$")


_FORBIDDEN: Final = tuple(_pattern(entry) for entry in FORBIDDEN)


@dataclass(frozen=True, slots=True)
class Refusal:
    reason: str
    message: str


def forbidden_host(host: str) -> bool:
    clean = host.lower().rstrip(".")
    return any(p.search(clean) for p in _FORBIDDEN)


def check_link(url: str) -> Refusal | None:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return Refusal("not_web_link", "That is not a web link.")
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return Refusal("not_web_link", "Only web links (http or https) can be read.")
    if parts.username or parts.password:
        return Refusal("has_credentials", "A link with a user name or password is not read.")
    if forbidden_host(parts.hostname):
        site = parts.hostname.lower().removeprefix("www.")
        return Refusal("forbidden_site", f"I can't read links from {site}.")
    return None
