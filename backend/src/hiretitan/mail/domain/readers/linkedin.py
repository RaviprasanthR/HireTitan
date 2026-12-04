"""LinkedIn job alerts, in the layouts Ravi's real mail uses (005 R10), and the older one.

- Digest (``SAVEDSEARCH``): the title link, then a small-print "Company · Place" line.
- Suggestions (``JOBS-TO-MBR``): one link around the whole card, its first line the title and the
  next the small-print "Company · Place", so the link's own words run title and company together.
- Older layout: the title link, then the company line, then the place line.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from hiretitan.mail.domain.alerts import AlertJob
from hiretitan.mail.domain.mime import Flat, Link
from hiretitan.mail.domain.readers.common import at, read_cards

DOT = " · "


def _assign(lines: list[str], _link: Link) -> tuple[str | None, str | None]:
    return at(lines, 0), at(lines, 1)


def _dotted(lines: list[str], _link: Link) -> tuple[str | None, str | None]:
    """ "Company · Place" on the first line after the title; nothing guessed without the dot."""
    company, dot, place = (at(lines, 0) or "").partition(DOT.strip())
    return (company.strip() or None, place.strip() or None) if dot else (None, None)


def _titled(flat: Flat) -> Flat:
    """A link around a whole card has the card's words; the title is its first line."""
    links = []
    for link in flat.links:
        first = flat.lines[link.line].text if link.line < len(flat.lines) else ""
        nxt = flat.lines[link.line + 1].text if link.line + 1 < len(flat.lines) else ""
        card = DOT.strip() in nxt and link.text == first + nxt
        links.append(replace(link, text=first) if card else link)
    return replace(flat, links=links)


def read(flat: Flat, alert_date: datetime) -> list[AlertJob]:
    flat = _titled(flat)
    older = {j.posting_id: j for j in read_cards("linkedin", flat, alert_date, _assign)}
    jobs = read_cards("linkedin", flat, alert_date, _dotted, muted_too=True)
    return [j if j.company or j.posting_id not in older else older[j.posting_id] for j in jobs]
