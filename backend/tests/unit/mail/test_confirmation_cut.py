"""004 T007 (FR-011): the person's own application data never leaves the cut. Synthetic only."""

from __future__ import annotations

from hiretitan.mail.domain.confirmations.cut import cut

WORKABLE = [
    "Acme",
    "Your application for the Backend Engineer job was submitted successfully.",
    "Here's a copy of your application data for safekeeping.",
    "Personal information",
    "Name Jane Doe",
    "Email jane.doe@example.com",
    "Profile",
    "Resume jane_doe_backend.pdf",
    "Details",
    "Answers",
    "What's your current salary? (in lakhs per annum)",
    "15",
    "How many days is your notice period?",
    "0",
    "Withdraw this application",
]


def test_FR011_everything_after_the_job_heading_is_cut() -> None:
    kept = cut(WORKABLE)

    assert kept == WORKABLE[:2]
    joined = " ".join(kept)
    for private in ("Jane Doe", "jane.doe@example.com", "jane_doe_backend.pdf", "salary", "notice"):
        assert private not in joined


def test_FR011_curly_apostrophe_and_other_markers() -> None:
    lines = ["Thanks for applying", "Here’s a copy of your application", "Phone +91 90000 00000"]  # noqa: RUF001 - real emails use this character
    assert cut(lines) == ["Thanks for applying"]
    assert cut(["Job: Data Engineer", "Your answers", "42"]) == ["Job: Data Engineer"]


def test_FR011_a_mail_without_markers_is_kept_up_to_the_limit() -> None:
    lines = [f"line {i}" for i in range(100)]
    assert cut(lines) == lines[:40]


def test_FR011_a_job_title_that_starts_with_a_label_word_is_kept() -> None:
    lines = ["Email Marketing Manager", "Acme · Pune", "Email jane@example.com", "x"]
    assert cut(lines) == ["Email Marketing Manager", "Acme · Pune"]
    assert cut(["Resume Parsing Engineer", "Phone: +91 90000 00000"]) == ["Resume Parsing Engineer"]
