"""004 T008 (FR-004, FR-005): the fixed readers for the built-in confirmation senders.

Synthetic emails shaped like the real formats (Jane Doe, Acme); never a real email."""

from __future__ import annotations

from datetime import UTC, date, datetime

from hiretitan.mail.domain.confirmations.readers import read_confirmation
from hiretitan.mail.domain.mime import Link

RECEIVED = datetime(2026, 11, 27, 17, 27, tzinfo=UTC)

LINKEDIN = [
    "LinkedIn",
    "Jane Doe",
    "Your application was sent to Acme",
    "Acme",
    "Software Engineer",
    "Acme · India (Remote)",
    "Applied on November 27, 2026",
]
WELLFOUND = [
    "Your application has been submitted!",
    "If there's a match, we will make an email introduction.",
    "Senior Engineer — Trading Systems",
    "Acme · Tampa · Remote",
    "₹1500-2500K",
    "You applied today",
    "You should hear back in 1-2 weeks",
]
WORKABLE = [
    "Acme",
    "Your application for the Backend Engineer job was submitted successfully.",
]


def test_US1_AS1_linkedin() -> None:
    link = Link("Software Engineer", "https://www.linkedin.com/comm/jobs/view/4123456789/?trk=x", 4)
    job = read_confirmation(
        "linkedin", "Jane, your application was sent to Acme", LINKEDIN, [link], RECEIVED
    )

    assert job is not None
    assert (job.company, job.title, job.place) == ("Acme", "Software Engineer", "India (Remote)")
    assert job.applied_on == date(2026, 11, 27)
    assert (job.platform, job.applied_via) == ("linkedin", "linkedin")
    assert job.platform_job_id == "4123456789"


def test_US1_AS3_wellfound_keeps_the_dash_and_the_pay_and_uses_the_received_date() -> None:
    job = read_confirmation(
        "wellfound", "Application to Acme successfully submitted", WELLFOUND, [], RECEIVED
    )

    assert job is not None
    assert job.title == "Senior Engineer — Trading Systems"
    assert (job.company, job.place) == ("Acme", "Tampa · Remote")
    assert job.pay_text == "₹1500-2500K"
    assert job.applied_on == RECEIVED.date()  # "You applied today" (FR-005)
    assert job.applied_via == "wellfound"


def test_US1_AS4_workable_is_the_company_site() -> None:
    job = read_confirmation("workable", "Thanks for applying to Acme", WORKABLE, [], RECEIVED)

    assert job is not None
    assert (job.company, job.title, job.place) == ("Acme", "Backend Engineer", None)
    assert job.applied_on == RECEIVED.date()
    assert (job.platform, job.applied_via) == ("workable", "company_site")


GREENHOUSE = [
    "Hey Jane!",
    "Thank you for applying for the Senior Engineer, Software role at Acme!",
    "Our recruitment team is reviewing all applications.",
]
ASHBY = [
    "Hi Jane,",
    "Thanks for spending some of yours on applying to Acme.",
    "Your application for Senior Software Engineer - Developer Tools & AI is in.",
]


def test_FR002_greenhouse_is_the_company_site() -> None:
    job = read_confirmation("greenhouse", "Acme - Thank You for Applying", GREENHOUSE, [], RECEIVED)

    assert job is not None
    assert (job.company, job.title, job.place) == ("Acme", "Senior Engineer, Software", None)
    assert job.applied_on == RECEIVED.date()
    assert (job.platform, job.applied_via) == ("greenhouse", "company_site")


def test_FR002_ashby_takes_the_role_and_company_from_the_subject() -> None:
    subject = (
        "We've got your application for Senior Software Engineer - Developer Tools & AI "
        "role at Acme"
    )
    job = read_confirmation("ashby", subject, ASHBY, [], RECEIVED)

    assert job is not None
    assert (job.company, job.title) == ("Acme", "Senior Software Engineer - Developer Tools & AI")
    assert (job.platform, job.applied_via) == ("ashby", "company_site")


def test_FR004_a_layout_the_reader_does_not_know_is_not_guessed() -> None:
    assert read_confirmation("greenhouse", "Thank you", GREENHOUSE, [], RECEIVED) is None
    assert read_confirmation("ashby", "Your application", ASHBY, [], RECEIVED) is None
    assert read_confirmation("linkedin", "Your application was sent", ["Hi"], [], RECEIVED) is None
    assert read_confirmation("wellfound", "Hello", WELLFOUND, [], RECEIVED) is None
    assert read_confirmation("other", "Thanks for applying to Acme", WORKABLE, [], RECEIVED) is None
