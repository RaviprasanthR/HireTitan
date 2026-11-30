"""The posting_identity eval harness with a scripted AI (no key, no credit)."""

from __future__ import annotations

from pathlib import Path

import pytest
from evals.posting_identity.runner import CASES, evaluate, render_report
from evals.run import main

from hiretitan.platform.llm.fake import FakeLlm

TASK = "extract_posting_identity"


def scripted(*, invent_on: str | None = None) -> FakeLlm:
    steps: list[object] = [
        {"title": c.title, "company": "Evil Corp" if c.name == invent_on else c.company}
        for c in CASES
    ]
    return FakeLlm(by_task={TASK: steps})


def test_the_set_covers_agencies_and_posts_with_no_company() -> None:
    assert len(CASES) >= 10
    assert sum(1 for c in CASES if c.company == "") >= 2
    assert sum(1 for c in CASES if c.name.startswith("agency")) >= 3


def test_the_set_covers_hiring_banners() -> None:
    # 004: a "We're hiring!" headline is not a title; a post for many roles names none
    banners = {c.name: c for c in CASES if c.name.startswith("banner")}
    assert banners["banner-many-roles"].title == ""
    assert banners["banner-many-roles"].company
    assert banners["banner-one-role"].title


def test_004_candidate_v3_says_a_headline_is_not_a_title() -> None:
    from evals.posting_identity.runner import CANDIDATES

    from hiretitan.platform.llm.prompts import PromptRegistry

    v3 = PromptRegistry(CANDIDATES).load(TASK)
    assert v3.version.version == 3
    assert "headline" in v3.system
    assert "several" in v3.system


async def test_a_well_behaved_ai_passes() -> None:
    report = await evaluate(scripted(), tier="fast", model="fake")

    assert (report.right, report.invented) == (len(CASES), 0)
    assert report.passes


async def test_a_company_invented_for_a_post_that_names_none_fails() -> None:
    report = await evaluate(scripted(invent_on="no-company"), tier="fast", model="fake")

    assert report.invented == 1
    assert not report.passes
    assert "FAIL" in render_report([report], day="2026-11-29", version=2)


async def test_names_match_ignoring_case_spaces_and_punctuation() -> None:
    steps = [{"title": c.title, "company": c.company.upper().replace(" ", "")} for c in CASES]
    report = await evaluate(FakeLlm(by_task={TASK: steps}), tier="fast", model="fake")

    assert report.right == len(CASES)


def test_run_needs_yes_and_writes_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["posting_identity", "--reports-dir", str(tmp_path)]
    assert main(args, llm_for=lambda m: scripted()) == 2
    assert "Re-run with --yes" in capsys.readouterr().out

    code = main(
        [*args, "--yes"],
        llm_for=lambda m: scripted(),
        today=lambda: "2026-11-29",
    )

    assert code == 0
    report = (tmp_path / "posting_identity-2026-11-29.md").read_text("utf-8")
    assert "v2" in report  # the active version since the 2026-11-29 report passed
