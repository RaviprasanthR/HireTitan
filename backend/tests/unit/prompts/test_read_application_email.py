"""004 T016 (FR-007): the read_application_email v1 prompt, its schema and its answer rules."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from hiretitan.platform.llm.prompts import PromptRegistry
from hiretitan.prompts.read_application_email.v1.checks import rule_errors
from hiretitan.prompts.read_application_email.v1.schema import Output

PROMPTS = Path(__file__).resolve().parents[3] / "src" / "hiretitan" / "prompts"
EMAIL = (
    "Subject: Your application to Umbrella\n"
    "Hello, we received your application for Data Analyst in Pune on 2026-11-25."
)


def test_registry_loads_the_agreed_settings() -> None:
    version = PromptRegistry(PROMPTS).load("read_application_email").version
    assert (version.name, version.version, version.tier) == ("read_application_email", 1, "fast")


def test_FR007_schema_is_strict() -> None:
    assert Output.model_validate({"kind": "unsure"}).company is None
    with pytest.raises(ValidationError):
        Output.model_validate({"kind": "maybe"})
    with pytest.raises(ValidationError):
        Output.model_validate({"kind": "alert", "salary": "15"})  # nothing extra


def test_FR007_values_must_be_words_of_the_email() -> None:
    check = rule_errors(EMAIL)
    good = Output(
        kind="confirmation",
        company="Umbrella",
        title="Data Analyst",
        place="Pune",
        applied_on=date(2026, 11, 25),
    )
    assert check(good) == []
    invented = Output(kind="confirmation", company="Umbrella Corp", title="Senior Data Analyst")
    assert len(check(invented)) == 2
    assert check(Output(kind="confirmation", title="Data Analyst")) != []  # no company
    wrong_day = Output(kind="confirmation", company="Umbrella", applied_on=date(2026, 11, 26))
    assert check(wrong_day) != []


def test_FR007_an_alert_or_unsure_answer_carries_nothing_else() -> None:
    check = rule_errors(EMAIL)
    assert check(Output(kind="alert")) == []
    assert check(Output(kind="unsure", company="Umbrella")) != []
