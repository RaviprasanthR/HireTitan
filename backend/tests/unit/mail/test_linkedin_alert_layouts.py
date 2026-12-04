"""005 T029 (R10): the two LinkedIn alert layouts Ravi's real mail uses, as synthetic fixtures.

The job-alert digest (``SAVEDSEARCH``, ``email_job_alert_digest_01``) has the title link, then a
muted "Company · Place" line. The job suggestions (``JOBS-TO-MBR``,
``email_jobs_facet_suggestions``) put two job cards side by side, each card one link around a
nested table (title, then "Company · Place"). Each card must give one job with its own title,
company and place, with no AI fill-in."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from hiretitan.mail.domain.mime import _flatten_html, flatten_message
from hiretitan.mail.domain.readers import read_alert
from hiretitan.mail.workflow.check import read_email

ALERTS = Path(__file__).resolve().parents[2] / "fixtures" / "mail" / "alerts"
WHEN = datetime(2026, 11, 17, 2, 30, tzinfo=UTC)


def jobs_of(name: str) -> list[tuple[str, str | None, str | None]]:
    flat = flatten_message((ALERTS / name).read_bytes())
    return [(j.title, j.company, j.location) for j in read_alert("linkedin", flat, WHEN)]


def test_R10_the_digest_gives_title_company_and_place_for_every_card() -> None:
    assert jobs_of("linkedin-digest-01.eml") == [
        ("Senior Backend Engineer", "Northwind Labs", "Chennai, Tamil Nadu, India (Hybrid)"),
        ("Platform Engineer - Payments", "Contoso Systems", "Bengaluru, Karnataka, India"),
        ("Python Developer", "Fabrikam Works", "India (Remote)"),
    ]


def test_R10_side_by_side_suggestions_are_never_merged_into_one_job() -> None:
    assert jobs_of("linkedin-suggestions-01.eml") == [
        ("Staff Software Engineer", "Wingtip Toys", "Pune, Maharashtra, India"),
        ("Java Backend Developer", "Tailspin Digital", "Chennai, Tamil Nadu, India (On-site)"),
        ("Data Platform Engineer", "Adventure Works", "India (Remote)"),
        ("QA Automation Lead", "Litware Cloud", "Hyderabad, Telangana, India (Hybrid)"),
    ]


def test_R10_both_layouts_are_read_by_the_fixed_reader_with_no_ai() -> None:
    for name, count in (("linkedin-digest-01.eml", 3), ("linkedin-suggestions-01.eml", 4)):
        raw = (ALERTS / name).read_bytes()
        email = read_email(name, "jobalerts-noreply@linkedin.com", WHEN, raw, "linkedin")
        assert (email.outcome, email.reader, len(email.jobs)) == ("read", "linkedin", count)
        assert all(job.company and job.location for job in email.jobs)  # nothing left for the AI
        assert email.confirmation is None  # an alert, never an application (004 FR-006)


def test_R10_an_anchor_around_a_nested_table_does_not_swallow_the_next_link() -> None:
    """The flattener closed the outer table cell when the inner table's cell opened, which ended
    the link early and left it open for the next card's text."""
    flat = _flatten_html(
        "<table><tr><td>"
        '<a href="https://example.invalid/a"><table><tr><td><div>One</div></td></tr></table></a>'
        '<a href="https://example.invalid/b"><table><tr><td><div>Two</div></td></tr></table></a>'
        "</td></tr></table>"
    )
    assert [(link.text, link.href) for link in flat.links] == [
        ("One", "https://example.invalid/a"),
        ("Two", "https://example.invalid/b"),
    ]
