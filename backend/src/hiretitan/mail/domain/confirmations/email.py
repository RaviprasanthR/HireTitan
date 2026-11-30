"""One email in: is it a confirmation, and what job does a fixed reader find in it (004 T011)?
Pure apart from parsing the subject header. Only the cut lines are ever looked at (FR-011)."""

from __future__ import annotations

from datetime import datetime
from email import policy
from email.parser import BytesParser

from hiretitan.mail.domain.confirmations.classify import Kind, classify
from hiretitan.mail.domain.confirmations.cut import cut
from hiretitan.mail.domain.confirmations.readers import ConfirmationJob, read_confirmation
from hiretitan.mail.domain.mime import Flat, clean

SUBJECT_MAX = 300


def subject_of(raw: bytes) -> str:
    try:
        header = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)["subject"]
    except Exception:  # a hostile header must not crash a check
        return ""
    return clean(str(header or ""))[:SUBJECT_MAX]


def confirmation_in(
    raw: bytes, flat: Flat, site: str, received: datetime
) -> tuple[Kind, ConfirmationJob | None]:
    subject = subject_of(raw)
    lines = cut([line.text for line in flat.lines])
    kind = classify(subject, lines)
    if kind != "confirmation":
        return kind, None
    links = [link for link in flat.links if link.line < len(lines)]
    return kind, read_confirmation(site, subject, lines, links, received)
