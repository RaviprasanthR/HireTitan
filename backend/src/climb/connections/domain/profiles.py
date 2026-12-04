"""Profile-link slugs and exact names: how an acceptance is matched to a request (FR-011, R2)."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import unquote, urlsplit

SLUG_MAX = 100
_HOST = re.compile(r"^(?:[a-z]{2,3}\.)?linkedin\.com$")


def profile_slug(url: str | None) -> str | None:
    """``priya-sharma-123`` from a LinkedIn profile link (``/in/`` or ``/comm/in/``), else None."""
    text = (url or "").strip()
    if not text:
        return None
    if "://" not in text:
        text = f"https://{text}"
    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() not in ("http", "https") or not _HOST.match(host):
        return None
    segments = [s for s in parts.path.split("/") if s]
    if segments[:1] == ["comm"]:
        segments = segments[1:]
    if len(segments) < 2 or segments[0] != "in":
        return None
    slug = unquote(segments[1]).lower()
    if not slug or len(slug) > SLUG_MAX or "/" in slug:
        return None
    return slug


def _name(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def same_name(a: str, b: str) -> bool:
    """Exact after NFKC, case-fold and collapsed spaces; "Priya S." is not "Priya Sharma"."""
    key = _name(a)
    return bool(key) and key == _name(b)
