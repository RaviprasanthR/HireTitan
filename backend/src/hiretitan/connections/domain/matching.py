"""Which Pending requests an acceptance email belongs to (FR-011, research R2). Pure.

By profile slug first. A name is compared only for contacts with no profile link, and exactly:
"Priya R." is not "Priya Rao".
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from hiretitan.connections.domain.profiles import profile_slug, same_name


@dataclass(frozen=True, slots=True)
class Candidate:
    request_id: UUID
    contact_name: str  # copied at recording, so it survives a deleted contact (FR-020)
    contact_link: str | None


def matching_requests(slug: str | None, name: str, candidates: list[Candidate]) -> list[UUID]:
    if slug is not None:
        by_slug = [c.request_id for c in candidates if profile_slug(c.contact_link) == slug]
        if by_slug:
            return by_slug
    return [
        c.request_id
        for c in candidates
        if profile_slug(c.contact_link) is None and same_name(c.contact_name, name)
    ]
