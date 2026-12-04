"""004 T006 (FR-006, SC-002): only wording that says an application was made is a confirmation.

Synthetic subjects and opening lines only (no real email)."""

from __future__ import annotations

import pytest

from hiretitan.mail.domain.confirmations.classify import classify

CONFIRMATIONS = [
    ("Jane, your application was sent to Acme", ["Your application was sent to Acme"]),
    ("Application to Acme successfully submitted", ["Your application has been submitted!"]),
    (
        "Thanks for applying to Acme",
        ["Your application for the Backend Engineer job was submitted successfully."],
    ),
    ("We received your application", ["Thank you for applying to Initech."]),
    (
        "Application received: Data Engineer",
        ["We have received your application for Data Engineer."],
    ),
    ("Your application to Globex", ["You applied to Senior Engineer at Globex."]),
    # LinkedIn adds "next steps" with similar jobs after the confirmation; they do not overrule it
    (
        "Jane, your application was sent to Acme",
        [
            "Your application was sent to Acme",
            "Software Engineer",
            "Acme · India (Remote)",
            "Applied on November 27, 2026",
            "Now, take these next steps for more success",
            "View similar jobs you may be interested in",
        ],
    ),
    (  # Greenhouse
        "Acme - Thank You for Applying",
        ["Hey Jane!", "Thank you for applying for the Backend Engineer role at Acme!"],
    ),
    (  # Ashby
        "We've got your application for Backend Engineer role at Acme",
        [
            "Hi Jane,",
            "Applying for jobs takes time and effort, so thanks for spending some of yours.",
            "Your application for Backend Engineer is in.",
        ],
    ),
]

ALERTS = [
    (
        "Associate Staff Engineer @ Acme",
        ["Your experience could be a strong match for this role.", "Apply now"],
    ),
    ("30+ new jobs for Backend Engineer", ["Jobs you may be interested in"]),
    ("Backend Engineer at Acme and 9 more jobs", ["Recommended for you"]),
    ("Jane, new jobs match your preferences", ["Apply now to be one of the first applicants"]),
    ("Software Engineer: Acme is hiring", ["Be an early applicant", "View job"]),
    ("Your job alert for Python developer", ["12 new jobs in Pune"]),
    (
        "Jobs similar to the ones you applied to",
        ["Since you applied to Backend Engineer, you may like these"],
    ),
    ("Don't miss these jobs", ["Recommended jobs based on your profile"]),
    ("Top jobs for you this week", ["Apply today"]),
    ("A recruiter viewed your profile", ["See who's looking"]),
    ("Acme is looking for Data Engineers", ["Apply now"]),
    ("5 companies are hiring for your role", ["Explore jobs"]),
    (
        "Complete your application",
        ["You started applying to Backend Engineer at Acme. Finish it now."],
    ),
    ("Your saved job is closing soon", ["Apply before it closes"]),
    ("New match: Platform Engineer at Initech", ["This job could be a match for you"]),
    ("Weekly digest", ["Jobs you may be interested in", "Apply now"]),
    ("Update on your application", ["Unfortunately, we have decided not to move forward."]),
    ("Interview invitation: Acme", ["We would like to invite you to an interview."]),
    ("Your application was withdrawn", ["You withdrew your application to Acme."]),
    ("Invitation to apply", ["We think you'd be a great fit. Apply now"]),
    ("Jane, are you still looking?", ["Recommended for you"]),
    # invitation wording before the confirmation line still wins (FR-006)
    (
        "Jane, your application was sent to Acme",
        ["Jobs you may be interested in", "Your application was sent to Acme"],
    ),
    ("Your application was sent to Acme. Apply now to more", ["Your application was sent"]),
]


@pytest.mark.parametrize(("subject", "lines"), CONFIRMATIONS)
def test_FR006_confirmations(subject: str, lines: list[str]) -> None:
    assert classify(subject, lines) == "confirmation"


@pytest.mark.parametrize(("subject", "lines"), ALERTS)
def test_FR006_SC002_alerts_and_other_mail_are_never_confirmations(
    subject: str, lines: list[str]
) -> None:
    assert classify(subject, lines) != "confirmation"


def test_SC002_the_set_is_large_enough() -> None:
    assert len(ALERTS) >= 20


def test_FR006_invitation_wording_wins() -> None:
    assert classify("Your application was sent to Acme", ["Apply now to 5 similar jobs"]) == "alert"
