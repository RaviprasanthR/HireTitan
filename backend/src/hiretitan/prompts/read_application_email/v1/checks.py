"""Business checks for ``read_application_email`` v1 that the schema cannot express (004 FR-007).

``rule_errors(email_text)`` builds the ``TaskSpec.rules`` callable: a confirmation must name a
company, every value must be words of the email, and the applied date must be one the email gives.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def _dates_in(text: str) -> set[str]:
    return set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text))


def rule_errors(email_text: str, dates: set[str] | None = None) -> Callable[[Any], list[str]]:
    """``dates`` are the days the email names, as YYYY-MM-DD (the caller reads them from the
    email's own wording; ISO dates in the text count too)."""
    words = _words(email_text)
    known_days = (dates or set()) | _dates_in(email_text)

    def check(output: Any) -> list[str]:
        errors: list[str] = []
        if output.kind != "confirmation":
            if any(v is not None for v in (output.company, output.title, output.place)):
                errors.append("For an alert or an unclear email, leave the other fields out.")
            return errors
        if not output.company:
            errors.append("A confirmation must name the company the person applied to.")
        for name in ("company", "title", "place"):
            value = getattr(output, name)
            if value and _words(value) not in words:
                errors.append(f"The {name} {value!r} is not written in the email; use its words.")
        if output.applied_on is not None and output.applied_on.isoformat() not in known_days:
            errors.append(
                "Give an applied date only when the email names that day; else leave it out."
            )
        return errors

    return check
