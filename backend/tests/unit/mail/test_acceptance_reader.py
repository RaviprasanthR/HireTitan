"""T013 (005 R1): the fixed reader for LinkedIn acceptance emails (FR-010, FR-012, FR-013)."""

from __future__ import annotations

from pathlib import Path

from hiretitan.mail.domain.acceptances import Acceptance, is_acceptance, read_acceptance
from hiretitan.mail.domain.mime import flatten_message

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "mail" / "acceptances"


def _load(name: str) -> tuple[str, str, bytes]:
    raw = (FIXTURES / f"{name}.eml").read_bytes()
    text = raw.decode("utf-8")
    header = {
        k: v.strip()
        for k, v in (
            line.split(":", 1) for line in text.split("\n\n", 1)[0].splitlines() if ":" in line
        )
    }
    return header["From"], header["Subject"], raw


def _read(name: str) -> tuple[bool, Acceptance | None]:
    sender, subject, raw = _load(name)
    flat = flatten_message(raw)
    return is_acceptance(sender, subject, flat), read_acceptance(sender, subject, flat)


def test_FR012_full_layout_gives_name_headline_and_first_profile_link() -> None:
    accepted, read = _read("accept-01")
    assert accepted
    assert read is not None
    assert read.name == "Dana Fernandes"
    assert read.headline == "Staff Engineer at Acme Corp"
    assert "/comm/in/dana-fernandes-4b3c2d" in read.profile_link


def test_FR012_suggestions_block_is_never_read() -> None:
    _, read = _read("accept-01")
    assert read is not None
    blob = f"{read.name} {read.headline} {read.profile_link}".lower()
    for stranger in ("anil menon", "priya rao", "anil-menon", "priya-rao", "initech", "globex"):
        assert stranger not in blob


def test_FR013_missing_header_falls_back_to_the_subject() -> None:
    accepted, read = _read("accept-no-header")
    assert accepted
    assert read is not None
    assert read.name == "Dana Fernandes"


def test_FR013_invitation_received_is_not_an_acceptance() -> None:
    accepted, read = _read("invitation-received")
    assert not accepted
    assert read is None


def test_FR012_text_only_email_is_an_acceptance_that_cannot_be_read() -> None:
    accepted, read = _read("accept-text-only")
    assert accepted
    assert read is None  # the plain-text part has no name and no link; nothing is guessed


def test_FR012_a_name_that_differs_from_the_sender_is_not_read() -> None:
    accepted, read = _read("accept-name-mismatch")
    assert accepted
    assert read is None


def test_FR013_mail_from_another_sender_is_never_an_acceptance() -> None:
    _, subject, raw = _load("accept-01")
    flat = flatten_message(raw)
    assert not is_acceptance("Dana via LinkedIn <jobs-noreply@linkedin.com>", subject, flat)
    assert read_acceptance("Dana <someone@example.invalid>", subject, flat) is None


def test_FR012_headline_is_cut_to_300_characters_and_kept_as_text() -> None:
    sender, subject, raw = _load("accept-01")
    long = raw.replace(b"Staff Engineer at Acme Corp", b"x" * 500)
    read = read_acceptance(sender, subject, flatten_message(long))
    assert read is not None
    assert len(read.headline or "") == 300
