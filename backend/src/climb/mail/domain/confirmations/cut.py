"""Keep only the job part of a confirmation (004 FR-011, research R3). Pure.

Application tracking systems often repeat the person's application below the job: name, email,
phone, resume file name, answers to screening questions. Everything from the first line that
starts such a block is dropped, before any reader, store or AI sees the text. A confirmation never
needs more than its first lines, so the rest is dropped too.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final

MAX_LINES: Final = 40
_PRIVATE_START: Final = re.compile(
    r"^(?:here['’]s a copy|a copy of your application|your application data"  # noqa: RUF001 - real emails use this character
    r"|personal (?:information|details)|(?:your )?answers\b|questions? and answers"
    r"|profile$|details$|attachments?$)",
    re.IGNORECASE,
)
# a bare label ("Email", "Phone:"), or a label with a personal value: an address, a number, a file.
# A job title such as "Email Marketing Manager" is not one.
_PRIVATE_FIELD: Final = re.compile(
    r"^(?:full name|name|e-?mail|phone|mobile|resume|cv|cover letter)\s*"
    r"(?::.*|\S+@\S+|[+\d][\d\s()-]{5,}|\S+\.(?:pdf|docx?|txt|rtf))?$",
    re.IGNORECASE,
)


def cut(lines: Sequence[str]) -> list[str]:
    kept: list[str] = []
    for line in lines[:MAX_LINES]:
        clean = line.strip()
        if _PRIVATE_START.match(clean) or _PRIVATE_FIELD.match(clean):
            break
        kept.append(line)
    return kept
