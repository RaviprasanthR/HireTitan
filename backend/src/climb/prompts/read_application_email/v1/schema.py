"""Output schema for ``read_application_email`` v1 (feature 004, research R4)."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints


class ReadApplicationEmailOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["confirmation", "alert", "unsure"]
    company: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None
    title: Annotated[str, StringConstraints(min_length=1, max_length=200)] | None = None
    place: Annotated[str, StringConstraints(min_length=1, max_length=200)] | None = None
    applied_on: date | None = None


# The prompt registry loads the model named ``Output``.
Output = ReadApplicationEmailOutput
