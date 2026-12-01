"""004 T019: the confirmations eval harness with a scripted AI (no key, no credit)."""

from __future__ import annotations

from pathlib import Path

import pytest
from evals.confirmations.runner import CONFIRMATIONS, OTHERS, evaluate, render_report
from evals.run import main

from hiretitan.platform.llm.fake import FakeLlm

TASK = "read_application_email"


def scripted(*, wrong_on: str | None = None) -> FakeLlm:
    steps: list[object] = [
        {"kind": "confirmation", "company": c.company, "title": c.title} for c in CONFIRMATIONS
    ]
    steps += [
        {"kind": "confirmation", "company": "Nakatomi"} if c.name == wrong_on else {"kind": "alert"}
        for c in OTHERS
    ]
    return FakeLlm(by_task={TASK: steps})


def test_T019_the_set_is_large_enough() -> None:
    assert len(CONFIRMATIONS) >= 10
    assert len(OTHERS) >= 10


async def test_SC004_a_well_behaved_ai_passes() -> None:
    report = await evaluate(scripted(), tier="fast", model="fake")

    assert (report.right, report.false_confirmations) == (len(CONFIRMATIONS), 0)
    assert report.passes


async def test_SC004_one_recommendation_called_a_confirmation_fails() -> None:
    report = await evaluate(scripted(wrong_on="indeed-match"), tier="fast", model="fake")

    assert report.false_confirmations == 1
    assert not report.passes
    assert "FAIL" in render_report([report], day="2026-11-28")


def test_run_confirmations_needs_yes_and_writes_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(["confirmations", "--reports-dir", str(tmp_path)], llm_for=lambda m: scripted()) == 2
    )
    assert "Re-run with --yes" in capsys.readouterr().out

    code = main(
        ["confirmations", "--yes", "--reports-dir", str(tmp_path)],
        llm_for=lambda m: scripted(),
        today=lambda: "2026-11-28",
    )

    assert code == 0
    assert (tmp_path / "confirmations-2026-11-28.md").exists()
