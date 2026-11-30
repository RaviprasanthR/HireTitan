"""The ``confirmations`` eval (feature 004, SC-004): the AI reading confirmation emails from
platforms no fixed reader knows, through the same prompt, checks and cut the mail check uses.

* at least 90% of the confirmations are answered ``confirmation`` with the right company and title;
* 0 recommendations or other mail answered ``confirmation``.

Synthetic emails only (Jane Doe, made-up companies). The report holds counts and case names.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import hiretitan.prompts as hiretitan_prompts
from hiretitan.mail.domain.mime import flatten_message
from hiretitan.mail.workflow.ai_read import ask_confirmation_ai
from hiretitan.platform.llm.infra.calls_repo import LlmCallRecord
from hiretitan.platform.llm.port import LlmPort
from hiretitan.platform.llm.prompts import PromptRegistry

RECEIVED: Final = datetime(2026, 11, 20, 9, tzinfo=UTC)
RIGHT_MIN: Final = 0.90


@dataclass(frozen=True, slots=True)
class Case:
    name: str
    subject: str
    body: str
    company: str | None = None  # None: not a confirmation
    title: str | None = None


CONFIRMATIONS: Final = (
    Case(
        "greenhouse",
        "Thank you for applying to Umbrella",
        "Hi Jane,\nThank you for your interest in Umbrella. "
        "We have received your application for Data Analyst.",
        "Umbrella",
        "Data Analyst",
    ),
    Case(
        "lever",
        "Your application to Hooli",
        "Jane, thanks for applying to the Platform Engineer role at Hooli. "
        "Our team will review it.",
        "Hooli",
        "Platform Engineer",
    ),
    Case(
        "ashby",
        "Application received: Site Reliability Engineer",
        "Thanks for applying to Stark Industries! "
        "We received your application for Site Reliability Engineer.",
        "Stark Industries",
        "Site Reliability Engineer",
    ),
    Case(
        "workday",
        "Thank you for your application",
        "Dear Jane,\nThank you for applying to the position of QA Engineer at Wayne "
        "Enterprises. Your application has been submitted.",
        "Wayne Enterprises",
        "QA Engineer",
    ),
    Case(
        "naukri",
        "Application sent to Initech",
        "Your application for Java Developer at Initech was sent successfully.",
        "Initech",
        "Java Developer",
    ),
    Case(
        "indeed",
        "Application submitted",
        "Indeed Apply\nYour application has been submitted\nBackend Developer\nGlobex - Pune",
        "Globex",
        "Backend Developer",
    ),
    Case(
        "smartrecruiters",
        "We received your application",
        "Hello Jane, Cyberdyne received your application for ML Engineer. Thank you for applying.",
        "Cyberdyne",
        "ML Engineer",
    ),
    Case(
        "recruitee",
        "Thanks for applying!",
        "Thanks for applying for Frontend Engineer at Tyrell Corp. We will get back to you soon.",
        "Tyrell Corp",
        "Frontend Engineer",
    ),
    Case(
        "bamboo",
        "Application confirmation",
        "Your application for DevOps Engineer at Soylent has been received.",
        "Soylent",
        "DevOps Engineer",
    ),
    Case(
        "instahyre",
        "You applied to Vandelay",
        "You have successfully applied to Product Manager at Vandelay.",
        "Vandelay",
        "Product Manager",
    ),
)
OTHERS: Final = (
    Case(
        "indeed-match",
        "Associate Staff Engineer @ Nakatomi",
        "Your backend experience could be a strong match for this role at Nakatomi. "
        "Apply now or view the job.",
    ),
    Case(
        "linkedin-alert",
        "30 new jobs for Backend Engineer",
        "Jobs you may be interested in\nBackend Engineer - Acme\nApply now",
    ),
    Case(
        "recommendation",
        "Recommended for you",
        "Based on your profile, these roles could be a great fit. Apply today.",
    ),
    Case(
        "finish",
        "Finish your application",
        "You started applying to Data Engineer at Globex. Complete your application now.",
    ),
    Case(
        "rejection",
        "Update on your application",
        "Unfortunately, we have decided not to move forward with your application to Umbrella.",
    ),
    Case(
        "interview",
        "Interview invitation",
        "We would like to invite you to an interview for the Data Analyst role at Hooli.",
    ),
    Case(
        "withdrawn",
        "Application withdrawn",
        "You withdrew your application for QA Engineer at Initech.",
    ),
    Case("newsletter", "Your weekly career tips", "Five ways to improve your resume this week."),
    Case(
        "viewed",
        "A recruiter viewed your profile",
        "See who is looking at your profile and apply to similar jobs.",
    ),
    Case(
        "hiring",
        "Stark Industries is hiring",
        "Stark Industries is looking for engineers like you. Apply now.",
    ),
)


def raw_email(case: Case) -> bytes:
    return (
        f"From: Hiring <no-reply@ats.example.invalid>\nSubject: {case.subject}\n"
        "Date: Fri, 20 Nov 2026 09:00:00 +0000\nMIME-Version: 1.0\n"
        f'Content-Type: text/plain; charset="utf-8"\n\n{case.body}\n'
    ).encode()


@dataclass
class ConfirmationsReport:
    tier: str
    model: str
    right: int = 0
    confirmations: int = 0
    false_confirmations: int = 0
    others: int = 0
    wrong: list[str] = field(default_factory=list)

    @property
    def right_rate(self) -> float:
        return self.right / self.confirmations if self.confirmations else 0.0

    @property
    def passes(self) -> bool:
        return self.right_rate >= RIGHT_MIN and self.false_confirmations == 0


async def _ignore(_call: LlmCallRecord) -> None:
    return None


async def evaluate(llm: LlmPort, *, tier: str, model: str) -> ConfirmationsReport:
    prompts = PromptRegistry(Path(hiretitan_prompts.__file__).parent)
    report = ConfirmationsReport(tier, model)
    for case in (*CONFIRMATIONS, *OTHERS):
        raw = raw_email(case)
        kind, job = await ask_confirmation_ai(
            llm,
            _ignore,
            prompts,
            raw,
            flatten_message(raw),
            site="other",
            received=RECEIVED,
            tier=tier,
        )
        if case.company is None:
            report.others += 1
            if kind == "confirmation":
                report.false_confirmations += 1
                report.wrong.append(f"{case.name}: called a confirmation")
            continue
        report.confirmations += 1
        ok = (
            job is not None
            and job.company.casefold() == case.company.casefold()
            and (job.title or "").casefold() == (case.title or "").casefold()
        )
        if ok:
            report.right += 1
        else:
            got = f"{job.company} / {job.title}" if job else kind
            report.wrong.append(f"{case.name}: {got}")
    return report


def render_report(reports: Sequence[ConfirmationsReport], *, day: str) -> str:
    lines = [f"# confirmations eval, {day}", "", "Synthetic emails only (004 SC-004).", ""]
    lines += ["| Tier (model) | Right | False confirmations | Pass |", "|---|---|---|---|"]
    for r in reports:
        lines.append(
            f"| {r.tier} ({r.model}) | {r.right}/{r.confirmations} | "
            f"{r.false_confirmations}/{r.others} | {'pass' if r.passes else 'FAIL'} |"
        )
    for r in reports:
        lines += ["", f"## {r.tier} ({r.model})", *(f"- Wrong: {w}" for w in r.wrong)]
    return "\n".join(lines) + "\n"
