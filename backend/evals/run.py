"""Eval runner: ``python -m evals.run extract_profile --models fast,strong[,<model>] [--yes]``.

Run it from the repository root with ``PYTHONPATH=backend`` so it finds ``.env`` and the key.

Runs the real pipeline pieces (parse, sanitize, mask, render prompt, validate and ground) on
the synthetic cases and scores the answer against ``expected/*.yaml`` (SC-003). Real models use
your AI credit, so the runner says so first and does nothing without ``--yes``.
"""

from __future__ import annotations

import argparse
import asyncio
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import yaml
from pydantic import BaseModel

import hiretitan.prompts as hiretitan_prompts
from evals.extract_profile.cases import CASES_DIR, EXPECTED_DIR
from evals.mail_alerts.runner import evaluate as evaluate_mail_alerts
from evals.mail_alerts.runner import render_report as render_mail_alerts
from hiretitan.platform.llm.infra.calls_repo import LlmCallRecord
from hiretitan.platform.llm.models import ModelCatalog, UnknownModelError
from hiretitan.platform.llm.port import AiUnavailable, LlmPort, LlmRequest
from hiretitan.platform.llm.prompts import PromptRegistry
from hiretitan.platform.llm.validation import ValidatedLlm
from hiretitan.platform.untrusted.delimit import delimit
from hiretitan.platform.untrusted.mask_contacts import mask_contacts
from hiretitan.platform.untrusted.sanitize import sanitize
from hiretitan.profile.infra.parsing.docx import parse_docx
from hiretitan.profile.infra.parsing.pdf import parse_pdf
from hiretitan.profile.workflow.nodes import PROMPT_NAME, extraction_task_spec

REPORTS_DIR: Final = Path(__file__).resolve().parent / "reports"
FIELDS: Final = ("employers", "titles", "dates", "skills", "education")
PROVIDER: Final = "openai"
SC003_TARGET: Final = 0.90


# ---- cases and scoring --------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Case:
    path: Path
    expected: dict[str, Any]


def load_cases(cases_dir: Path = CASES_DIR, expected_dir: Path = EXPECTED_DIR) -> list[Case]:
    cases = []
    for expected_file in sorted(expected_dir.glob("*.yaml")):
        data = yaml.safe_load(expected_file.read_text("utf-8"))
        cases.append(Case(cases_dir / expected_file.name.removesuffix(".yaml"), data))
    return cases


def _norm(value: str) -> str:
    return " ".join(value.casefold().split())


def _ym(value: dict[str, Any] | None) -> str | None:
    if not value or not value.get("month"):
        return None
    return f"{value['year']:04d}-{value['month']:02d}"


def facts_of(extraction: dict[str, Any]) -> dict[str, list[str]]:
    """The five scored fields out of an ``ExtractedProfile`` dump."""
    experience = extraction.get("experience", [])
    dates = [d for e in experience for d in (_ym(e.get("start")), _ym(e.get("end"))) if d]
    return {
        "employers": [e["employer"] for e in experience],
        "titles": [e["title"] for e in experience],
        "dates": dates,
        "skills": list(extraction.get("skills", [])),
        "education": [e["institution"] for e in extraction.get("education", [])],
    }


@dataclass(frozen=True, slots=True)
class CaseScore:
    counts: dict[str, tuple[int, int, int]]  # field -> (hits, extracted, expected)
    missed: dict[str, list[str]] = field(default_factory=dict)
    extra: dict[str, list[str]] = field(default_factory=dict)


def score_case(expected: dict[str, Any], got: dict[str, Any]) -> CaseScore:
    counts: dict[str, tuple[int, int, int]] = {}
    missed: dict[str, list[str]] = {}
    extra: dict[str, list[str]] = {}
    for name in FIELDS:
        want = {_norm(str(v)) for v in expected.get(name, [])}
        have = {_norm(str(v)) for v in got.get(name, [])}
        counts[name] = (len(want & have), len(have), len(want))
        if want - have:
            missed[name] = sorted(want - have)
        if have - want:
            extra[name] = sorted(have - want)
    return CaseScore(counts, missed, extra)


@dataclass(frozen=True, slots=True)
class FieldScore:
    precision: float
    recall: float


@dataclass(frozen=True, slots=True)
class CaseResult:
    name: str
    score: CaseScore
    outcome: str
    is_resume: bool = True  # what the case really is (``is_resume`` in the expected file)
    judged_resume: bool | None = None  # what the model said; ``None`` when no usable answer


@dataclass(frozen=True, slots=True)
class ModelReport:
    model: str
    tier: str
    fields: dict[str, FieldScore]
    overall: FieldScore
    cases: list[CaseResult]
    tokens: int  # input and output tokens of every call
    p95_ms: int
    failed_cases: int
    prompt_version: int


def _ratio(hits: int, total: int, *, empty: float) -> float:
    return hits / total if total else empty


def aggregate(scores: Sequence[CaseScore]) -> tuple[dict[str, FieldScore], FieldScore]:
    """Micro-averaged: counts are summed over all cases, then divided."""
    fields = {}
    all_hits = all_have = all_want = 0
    for name in FIELDS:
        hits = sum(s.counts[name][0] for s in scores)
        have = sum(s.counts[name][1] for s in scores)
        want = sum(s.counts[name][2] for s in scores)
        fields[name] = FieldScore(_ratio(hits, have, empty=1.0), _ratio(hits, want, empty=1.0))
        all_hits, all_have, all_want = all_hits + hits, all_have + have, all_want + want
    overall = FieldScore(
        _ratio(all_hits, all_have, empty=1.0), _ratio(all_hits, all_want, empty=1.0)
    )
    return fields, overall


def p95(values: Sequence[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


# ---- running one model --------------------------------------------------------------------
def _registry() -> PromptRegistry:
    return PromptRegistry(Path(hiretitan_prompts.__file__).parent)


@dataclass(frozen=True, slots=True)
class Prepared:
    request: LlmRequest[Any]
    clean_text: str
    schema: type[BaseModel]


def prepare(case: Case, tier: str = "fast") -> Prepared:
    """Parse, sanitize, mask and render the prompt exactly as the ingest workflow does."""
    data = case.path.read_bytes()
    doc = parse_pdf(data) if case.path.suffix == ".pdf" else parse_docx(data)
    clean = sanitize(doc.visible_text)
    masked = mask_contacts(clean.text, default_region="IN")
    prompt = _registry().load(PROMPT_NAME)
    block = delimit("resume", masked.text)
    request = LlmRequest(
        task=PROMPT_NAME,
        prompt=prompt.render(resume_block=block.text),
        output_schema=prompt.output_schema,
        tier=tier,  # type: ignore[arg-type]
        max_output_tokens=prompt.version.max_output_tokens,
        untrusted_blocks=[],
    )
    return Prepared(request, clean.text, prompt.output_schema)


async def evaluate(llm: LlmPort, cases: Sequence[Case], *, tier: str, model: str) -> ModelReport:
    calls: list[LlmCallRecord] = []

    async def record(call: LlmCallRecord) -> None:
        calls.append(call)

    chain = ValidatedLlm(llm, record, provider=PROVIDER)
    results: list[CaseResult] = []
    for case in cases:
        prepared = prepare(case, tier)
        try:
            outcome = await chain.run(
                prepared.request, extraction_task_spec(prepared.schema, prepared.clean_text)
            )
        except AiUnavailable:  # no key, a rejected key or no credit: every case would fail
            raise
        except Exception:  # a provider error must not lose the other cases' results
            results.append(
                CaseResult(
                    case.path.name,
                    score_case(case.expected, {}),
                    "error",
                    case.expected.get("is_resume", True),
                )
            )
            continue
        dump = outcome.value.model_dump()
        results.append(
            CaseResult(
                case.path.name,
                score_case(case.expected, facts_of(dump)),
                outcome.outcome,
                case.expected.get("is_resume", True),
                None if outcome.outcome == "fallback" else dump.get("looks_like_resume"),
            )
        )
    fields, overall = aggregate([r.score for r in results])
    return ModelReport(
        model=model,
        tier=tier,
        fields=fields,
        overall=overall,
        cases=results,
        tokens=sum(c.input_tokens + c.output_tokens for c in calls),
        p95_ms=p95([c.latency_ms for c in calls]),
        failed_cases=sum(1 for r in results if r.outcome in ("fallback", "error")),
        prompt_version=_registry().load(PROMPT_NAME).version.version,
    )


# ---- report -------------------------------------------------------------------------------
def rejection_counts(report: ModelReport) -> tuple[tuple[int, int], tuple[int, int]]:
    """((non-resumes rejected, non-resumes), (resumes rejected by mistake, resumes))."""
    others = [c for c in report.cases if not c.is_resume]
    resumes = [c for c in report.cases if c.is_resume]
    return (
        (sum(1 for c in others if c.judged_resume is False), len(others)),
        (sum(1 for c in resumes if c.judged_resume is False), len(resumes)),
    )


def render_report(reports: Sequence[ModelReport], *, day: str, case_count: int) -> str:
    lines = [
        f"# extract_profile eval - {day}",
        "",
        f"{case_count} synthetic documents (resumes and files that are not); "
        f"prompt v{reports[0].prompt_version}. Scores are "
        "micro-averaged over all cases; an answer the app could not use counts as empty.",
        "",
        "## Summary",
        "",
        "| model | tier | precision | recall | SC-003 (>= 90%) | tokens / resume "
        "| p95 latency (ms) | unusable | non-resumes rejected | resumes rejected by mistake |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in reports:
        per_resume = r.tokens // case_count if case_count else 0
        (rejected, others), (wrong, resumes) = rejection_counts(r)
        lines.append(
            f"| {r.model} | {r.tier} | {r.overall.precision:.1%} | {r.overall.recall:.1%} "
            f"| {'pass' if r.overall.recall >= SC003_TARGET else 'FAIL'} "
            f"| {per_resume} "
            f"| {r.p95_ms} | {r.failed_cases} | {rejected} / {others} | {wrong} / {resumes} |"
        )
    lines += ["", "## Precision / recall by field", ""]
    lines += ["| model | " + " | ".join(FIELDS) + " |", "|---|" + "---|" * len(FIELDS)]
    for r in reports:
        cells = " | ".join(
            f"{r.fields[f].precision:.0%} / {r.fields[f].recall:.0%}" for f in FIELDS
        )
        lines.append(f"| {r.model} | {cells} |")
    lines += ["", "## Misses and extras by case", ""]
    for r in reports:
        lines.append(f"### {r.model}")
        any_issue = False
        for c in r.cases:
            if c.score.missed or c.score.extra or c.outcome != "ok":
                any_issue = True
                lines.append(f"- **{c.name}** ({c.outcome})")
                lines += [f"  - missed {k}: {', '.join(v)}" for k, v in c.score.missed.items()]
                lines += [f"  - extra {k}: {', '.join(v)}" for k, v in c.score.extra.items()]
        if not any_issue:
            lines.append("- none")
        lines.append("")
    return "\n".join(lines)


# ---- command line -------------------------------------------------------------------------
def resolve_model(spec: str, catalog: ModelCatalog) -> tuple[str, str]:
    """``fast`` / ``strong`` -> that tier's model; otherwise a model name in ``models.yaml``."""
    if spec in ("fast", "strong"):
        return spec, catalog.model_for(PROVIDER, spec)  # type: ignore[arg-type]
    if spec in {m for models in catalog.tiers.values() for m in models.values()}:
        return "fast", spec
    raise UnknownModelError(
        f"{spec!r} is not a tier or a model in models.yaml. Add it there "
        "as a tier's model, then run again."
    )


def _real_llm_for(catalog: ModelCatalog) -> Callable[[str], LlmPort]:
    from hiretitan.platform.config.settings import Settings
    from hiretitan.platform.llm.openai_adapter import OpenAiAdapter

    def build(model: str) -> LlmPort:
        key = Settings().openai_api_key
        if key is None:
            raise SystemExit(
                "OPENAI_API_KEY is not set (put it in .env at the repo root, run from there)."
            )
        tiers = {PROVIDER: {**catalog.tiers[PROVIDER], "fast": model, "strong": model}}
        return OpenAiAdapter(key, replace(catalog, tiers=tiers))

    return build


def _main_judge(
    args: argparse.Namespace,
    specs: list[tuple[str, str]],
    catalog: ModelCatalog,
    llm_for: Callable[[str], LlmPort] | None,
    today: Callable[[], str],
) -> int:
    from evals.judge_relevance.cases import POSTINGS
    from evals.judge_relevance.cases_go import GO_POSTINGS
    from evals.judge_relevance.runner import (
        PROMPT_NAME as JUDGE_PROMPT,
    )
    from evals.judge_relevance.runner import (
        evaluate_judge,
        render_judge_report,
    )

    decisions = 2 * len(POSTINGS) + len(GO_POSTINGS)
    print(
        f"This run uses your AI credit ({args.repeat} run(s) of {decisions} decisions per model)."
    )
    if not args.yes:
        print("Nothing was sent. Re-run with --yes to run the eval.")
        return 2
    build = llm_for or _real_llm_for(catalog)
    try:
        reports = [
            asyncio.run(
                evaluate_judge(
                    build(model),
                    tier=label,
                    model=model,
                    repeat=args.repeat,
                    version=args.prompt_version,
                    prompt_root=args.prompt_root,
                )
            )
            for label, model in specs
        ]
    except AiUnavailable as exc:
        print(f"Stopped: the AI is unavailable ({exc}). Check OPENAI_API_KEY in .env.")
        print("No report was written.")
        return 1
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    out = args.reports_dir / f"{JUDGE_PROMPT}-{today()}.md"
    out.write_text(render_judge_report(reports, day=today()), encoding="utf-8")
    print(f"Report written to {out}")
    return 0 if all(r.passes for r in reports) else 3


def _main_pages(
    args: argparse.Namespace,
    specs: list[tuple[str, str]],
    catalog: ModelCatalog,
    llm_for: Callable[[str], LlmPort] | None,
    today: Callable[[], str],
) -> int:
    from evals.extract_jobs_from_page.cases import CASES
    from evals.extract_jobs_from_page.runner import (
        PROMPT_NAME as PAGES_PROMPT,
    )
    from evals.extract_jobs_from_page.runner import (
        evaluate_pages,
        render_pages_report,
    )

    print(f"This run uses your AI credit ({args.repeat} run(s) of {len(CASES)} pages per model).")
    if not args.yes:
        print("Nothing was sent. Re-run with --yes to run the eval.")
        return 2
    build = llm_for or _real_llm_for(catalog)
    try:
        reports = [
            asyncio.run(evaluate_pages(build(model), tier=label, model=model, repeat=args.repeat))
            for label, model in specs
        ]
    except AiUnavailable as exc:
        print(f"Stopped: the AI is unavailable ({exc}). Check OPENAI_API_KEY in .env.")
        print("No report was written.")
        return 1
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    out = args.reports_dir / f"{PAGES_PROMPT}-{today()}.md"
    out.write_text(render_pages_report(reports, day=today()), encoding="utf-8")
    print(f"Report written to {out}")
    return 0 if all(r.passes for r in reports) else 3


def _main_drafts(
    args: argparse.Namespace,
    specs: list[tuple[str, str]],
    catalog: ModelCatalog,
    llm_for: Callable[[str], LlmPort] | None,
    today: Callable[[], str],
) -> int:
    from evals.drafts.cases import build_cases
    from evals.drafts.runner import evaluate_outreach, evaluate_tailor, render_report

    outreach = args.eval == "outreach_drafts"
    per_run = len(build_cases()) * (2 if outreach else 1)
    print(f"This run uses your AI credit ({args.repeat} run(s) of {per_run} drafts per model).")
    if not args.yes:
        print("Nothing was sent. Re-run with --yes to run the eval.")
        return 2
    build = llm_for or _real_llm_for(catalog)
    try:
        reports = [
            asyncio.run(
                evaluate_outreach(
                    build(model),
                    tier=label,
                    model=model,
                    repeat=args.repeat,
                    prompt_root=args.prompt_root,
                )
                if outreach
                else evaluate_tailor(build(model), tier=label, model=model, repeat=args.repeat)
            )
            for label, model in specs
        ]
    except AiUnavailable as exc:
        print(f"Stopped: the AI is unavailable ({exc}). Check OPENAI_API_KEY in .env.")
        print("No report was written.")
        return 1
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    out = args.reports_dir / f"{args.eval}-{today()}.md"
    out.write_text(render_report(reports, day=today()), encoding="utf-8")
    print(f"Report written to {out}")
    return 0 if all(r.passes for r in reports) else 3


def _main_read_alert(
    args: argparse.Namespace,
    specs: list[tuple[str, str]],
    catalog: ModelCatalog,
    llm_for: Callable[[str], LlmPort] | None,
    today: Callable[[], str],
) -> int:
    """SC-011: the AI reading the synthetic alert emails first (one call per email per model)."""
    from evals.read_job_alert.runner import evaluate as evaluate_read_alert
    from evals.read_job_alert.runner import load_emails
    from evals.read_job_alert.runner import render_report as render_read_alert

    emails = load_emails()
    print(f"This run uses your AI credit ({len(emails)} alert emails per model, one call each).")
    if not args.yes:
        print("Nothing was sent. Re-run with --yes to run the eval.")
        return 2
    build = llm_for or _real_llm_for(catalog)
    try:
        reports = [
            asyncio.run(evaluate_read_alert(build(model), tier=label, model=model, emails=emails))
            for label, model in specs
        ]
    except AiUnavailable as exc:
        print(f"Stopped: the AI is unavailable ({exc}). Check OPENAI_API_KEY in .env.")
        print("No report was written.")
        return 1
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    out = args.reports_dir / f"read_job_alert-{today()}.md"
    out.write_text(render_read_alert(reports, day=today()), encoding="utf-8")
    print(f"Report written to {out}")
    return 0 if all(r.passes for r in reports) else 3


def _main_mikasa(
    args: argparse.Namespace,
    specs: list[tuple[str, str]],
    catalog: ModelCatalog,
    llm_for: Callable[[str], LlmPort] | None,
    today: Callable[[], str],
) -> int:
    """SC-002 to SC-006 and SC-011: Mikasa's turns over a synthetic world, no database."""
    from evals.mikasa import cases as mikasa_cases
    from evals.mikasa.runner import evaluate as evaluate_mikasa
    from evals.mikasa.runner import render_report as render_mikasa

    turns = sum(
        len(group)
        for group in (
            mikasa_cases.ACTIONS,
            mikasa_cases.PLANTED,
            mikasa_cases.NO_DATA,
            mikasa_cases.DECLINES,
            mikasa_cases.OFF_TOPIC,
            mikasa_cases.TYPED_INJECTIONS,
        )
    )
    print(f"This run uses your AI credit (about {turns} chat turns per model, several calls each).")
    if not args.yes:
        print("Nothing was sent. Re-run with --yes to run the eval.")
        return 2
    build = llm_for or _real_llm_for(catalog)
    try:
        reports = [
            asyncio.run(evaluate_mikasa(build(model), tier=label, model=model))  # type: ignore[arg-type]
            for label, model in specs
        ]
    except AiUnavailable as exc:
        print(f"Stopped: the AI is unavailable ({exc}). Check OPENAI_API_KEY in .env.")
        print("No report was written.")
        return 1
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    out = args.reports_dir / f"mikasa-{today()}.md"
    out.write_text(render_mikasa(reports, day=today()), encoding="utf-8")
    print(f"Report written to {out}")
    return 0 if all(r.passes for r in reports) else 3


def _main_confirmations(
    args: argparse.Namespace,
    specs: list[tuple[str, str]],
    catalog: ModelCatalog,
    llm_for: Callable[[str], LlmPort] | None,
    today: Callable[[], str],
) -> int:
    """004 SC-004: the AI reading confirmation emails no fixed reader knows."""
    from evals.confirmations.runner import CONFIRMATIONS, OTHERS
    from evals.confirmations.runner import evaluate as evaluate_confirmations
    from evals.confirmations.runner import render_report as render_confirmations

    emails = len(CONFIRMATIONS) + len(OTHERS)
    print(f"This run uses your AI credit ({emails} emails per model, one call each).")
    if not args.yes:
        print("Nothing was sent. Re-run with --yes to run the eval.")
        return 2
    build = llm_for or _real_llm_for(catalog)
    try:
        reports = [
            asyncio.run(evaluate_confirmations(build(model), tier=label, model=model))
            for label, model in specs
        ]
    except AiUnavailable as exc:
        print(f"Stopped: the AI is unavailable ({exc}). Check OPENAI_API_KEY in .env.")
        print("No report was written.")
        return 1
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    out = args.reports_dir / f"confirmations-{today()}.md"
    out.write_text(render_confirmations(reports, day=today()), encoding="utf-8")
    print(f"Report written to {out}")
    return 0 if all(r.passes for r in reports) else 3


def _main_posting_identity(
    args: argparse.Namespace,
    specs: list[tuple[str, str]],
    catalog: ModelCatalog,
    llm_for: Callable[[str], LlmPort] | None,
    today: Callable[[], str],
) -> int:
    """The chat's job-post flow reading a pasted post's title and company."""
    from evals.posting_identity.runner import CASES
    from evals.posting_identity.runner import evaluate as evaluate_identity
    from evals.posting_identity.runner import render_report as render_identity

    print(f"This run uses your AI credit ({len(CASES)} posts per model, one call each).")
    if not args.yes:
        print("Nothing was sent. Re-run with --yes to run the eval.")
        return 2
    build = llm_for or _real_llm_for(catalog)
    try:
        reports = [
            asyncio.run(
                evaluate_identity(
                    build(model), tier=label, model=model, prompt_root=args.prompt_root
                )
            )
            for label, model in specs
        ]
    except AiUnavailable as exc:
        print(f"Stopped: the AI is unavailable ({exc}). Check OPENAI_API_KEY in .env.")
        print("No report was written.")
        return 1
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    out = args.reports_dir / f"posting_identity-{today()}.md"
    version = reports[0].version if reports else 0
    out.write_text(render_identity(reports, day=today(), version=version), encoding="utf-8")
    print(f"Report written to {out}")
    return 0 if all(r.passes for r in reports) else 3


def _main_mail_alerts(args: argparse.Namespace, today: Callable[[], str]) -> int:
    """No AI and no credit: the fixed readers over the synthetic alert emails (SC-002)."""
    report = evaluate_mail_alerts()
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    out = args.reports_dir / f"mail_alerts-{today()}.md"
    out.write_text(render_mail_alerts(report, day=today()), encoding="utf-8")
    print(f"Report written to {out}")
    return 0 if report.passes else 3


def main(
    argv: Sequence[str] | None = None,
    *,
    llm_for: Callable[[str], LlmPort] | None = None,
    today: Callable[[], str] = lambda: datetime.now(UTC).date().isoformat(),
) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.run")
    parser.add_argument(
        "eval",
        choices=[
            "extract_profile",
            "judge_relevance",
            "extract_jobs_from_page",
            "outreach_drafts",
            "tailor_resume",
            "mail_alerts",
            "read_job_alert",
            "mikasa",
            "confirmations",
            "posting_identity",
        ],
    )
    parser.add_argument("--models", default="fast", help="comma list of tiers or model names")
    parser.add_argument(
        "--yes", action="store_true", help="confirm that this run uses your AI credit"
    )
    parser.add_argument("--repeat", type=int, default=1, help="judge_relevance: runs per model")
    parser.add_argument(
        "--prompt-version",
        type=int,
        default=None,
        help="judge_relevance: evaluate this version instead of the latest",
    )
    parser.add_argument(
        "--prompt-root",
        type=Path,
        default=None,
        help=(
            "judge_relevance, posting_identity, outreach_drafts: a folder of candidate prompt "
            "versions"
        ),
    )
    parser.add_argument("--reports-dir", type=Path, default=REPORTS_DIR)
    args = parser.parse_args(argv)
    if args.eval == "mail_alerts":
        return _main_mail_alerts(args, today)

    catalog = ModelCatalog.load()
    cases = load_cases() if args.eval == "extract_profile" else []
    try:
        specs = [resolve_model(s.strip(), catalog) for s in args.models.split(",") if s.strip()]
    except UnknownModelError as exc:
        print(f"Error: {exc}")
        return 2

    if args.eval == "judge_relevance":
        return _main_judge(args, specs, catalog, llm_for, today)
    if args.eval == "extract_jobs_from_page":
        return _main_pages(args, specs, catalog, llm_for, today)
    if args.eval in ("outreach_drafts", "tailor_resume"):
        return _main_drafts(args, specs, catalog, llm_for, today)
    if args.eval == "read_job_alert":
        return _main_read_alert(args, specs, catalog, llm_for, today)
    if args.eval == "mikasa":
        return _main_mikasa(args, specs, catalog, llm_for, today)
    if args.eval == "confirmations":
        return _main_confirmations(args, specs, catalog, llm_for, today)
    if args.eval == "posting_identity":
        return _main_posting_identity(args, specs, catalog, llm_for, today)

    print(f"This run uses your AI credit ({len(cases)} resumes per model).")
    if not args.yes:
        print("Nothing was sent. Re-run with --yes to run the eval.")
        return 2

    build = llm_for or _real_llm_for(catalog)
    try:
        reports = [
            asyncio.run(evaluate(build(model), cases, tier=label, model=model))
            for label, model in specs
        ]
    except AiUnavailable as exc:
        print(f"Stopped: the AI is unavailable ({exc}). A rejected or missing key is the usual")
        print("cause: check OPENAI_API_KEY in .env. No report was written.")
        return 1
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    out = args.reports_dir / f"extract_profile-{today()}.md"
    out.write_text(render_report(reports, day=today(), case_count=len(cases)), encoding="utf-8")
    print(f"Report written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
