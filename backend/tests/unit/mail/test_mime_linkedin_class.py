"""T012 (005 R1): flatten_message exposes only X-LinkedIn-Class, at most 40 characters."""

from __future__ import annotations

from hiretitan.mail.domain.mime import flatten_message


def _raw(headers: str, body: str = "<p>Hello</p>") -> bytes:
    return (
        "From: Jane Doe via LinkedIn <invitations@linkedin.com>\r\n"
        "Subject: Jane accepted your invitation\r\n"
        f"{headers}"
        "MIME-Version: 1.0\r\n"
        "Content-Type: text/html; charset=utf-8\r\n\r\n"
        f"{body}"
    ).encode()


def test_R1_class_header_value_is_exposed() -> None:
    flat = flatten_message(_raw("X-LinkedIn-Class: INVITE-ACCEPT\r\n"))
    assert flat.linkedin_class == "INVITE-ACCEPT"


def test_R1_header_name_is_case_insensitive_and_value_is_trimmed() -> None:
    flat = flatten_message(_raw("x-linkedin-class:   INVITE-ACCEPT  \r\n"))
    assert flat.linkedin_class == "INVITE-ACCEPT"


def test_R1_missing_header_is_none() -> None:
    assert flatten_message(_raw("")).linkedin_class is None


def test_R1_value_is_cut_to_40_characters() -> None:
    flat = flatten_message(_raw(f"X-LinkedIn-Class: {'A' * 90}\r\n"))
    assert flat.linkedin_class == "A" * 40


def test_R1_no_other_header_is_exposed() -> None:
    flat = flatten_message(_raw("X-LinkedIn-Template: email_accept_invite_single_01\r\n"))
    assert flat.linkedin_class is None


def test_R1_a_message_without_a_body_still_carries_the_class() -> None:
    raw = (
        b"From: a@b.c\r\nX-LinkedIn-Class: INVITE-ACCEPT\r\n"
        b"Content-Type: application/pdf\r\n\r\n%PDF"
    )
    assert flatten_message(raw).linkedin_class == "INVITE-ACCEPT"
