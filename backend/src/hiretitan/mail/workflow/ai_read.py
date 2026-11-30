"""Reading an alert email with the AI when no fixed reader can (feature 002c, FR-013a, FR-014).

The email is untrusted: its words and its numbered links go to the AI inside marked data blocks,
and the AI answers with a title, a company, a place and the *number* of a link. The answer is
checked against the email (``mail.domain.alert_checks``), so nothing the AI invents, and no address
it makes up, can reach a job. Only the email's own links are ever used, and none is ever opened.

* ``AiUnavailable`` (no key, a rejected key, out of credit, over budget) and a temporary provider
  error are raised as ``MailAiUnavailableError``: the email waits for the next check (``needs_ai``).
* An answer that stays unusable after the repair attempts gives ``None``: the email is counted as
  one that could not be read.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.mail.application.alert_prompt import render_alert_prompt, shown_links
from hiretitan.mail.domain.alert_checks import Proposed, accept
from hiretitan.mail.domain.alerts import AlertJob
from hiretitan.mail.domain.confirmations.classify import Kind
from hiretitan.mail.domain.confirmations.cut import cut
from hiretitan.mail.domain.confirmations.email import subject_of
from hiretitan.mail.domain.confirmations.readers import (
    COMPANY_MAX,
    PLACE_MAX,
    TITLE_MAX,
    VIA_OF_PLATFORM,
    ConfirmationJob,
)
from hiretitan.mail.domain.mime import Flat
from hiretitan.platform.llm.infra.calls_repo import CallsRepo, LlmCallRecord
from hiretitan.platform.llm.port import AiUnavailable, LlmPort, LlmRequest, RetryableLlmError
from hiretitan.platform.llm.prompts import PromptRegistry
from hiretitan.platform.llm.validation import TaskSpec, ValidatedLlm
from hiretitan.platform.untrusted.delimit import delimit
from hiretitan.prompts.read_application_email.v1.checks import rule_errors as confirmation_rules
from hiretitan.prompts.read_job_alert.v1.checks import rule_errors

PROMPT_NAME: Final = "read_job_alert"
AI_EMAILS_MAX: Final = 50  # emails sent to the AI in one check: the cost has a ceiling (FR-013b)


class MailAiUnavailableError(Exception):
    """The AI cannot be asked right now; the email is kept for the next check."""


@dataclass(frozen=True)
class MailAiDeps:
    sessions: async_sessionmaker[AsyncSession]
    llm: LlmPort
    prompts: PromptRegistry
    provider: str = "openai"


async def ask_alert_ai(
    llm: LlmPort,
    record: Callable[[LlmCallRecord], Awaitable[None]],
    prompts: PromptRegistry,
    flat: Flat,
    *,
    site: str,
    alert_date: datetime,
    run_id: UUID | None = None,
    provider: str = "openai",
    tier: str = "fast",
) -> list[AlertJob] | None:
    """The AI's reading of one email, checked against the email (also run by the eval): the jobs
    it backs up, or ``None`` with no usable answer. ``AiUnavailable`` and provider errors pass."""
    prompt = prompts.load(PROMPT_NAME)
    schema: type[BaseModel] = prompt.output_schema
    shown = len(shown_links(flat))
    request = LlmRequest(
        task=PROMPT_NAME,
        prompt=render_alert_prompt(prompt, flat),
        output_schema=schema,
        tier=tier,  # type: ignore[arg-type]
        max_output_tokens=prompt.version.max_output_tokens,
    )
    chain = ValidatedLlm(llm, record, provider=provider)
    answered = await chain.run(
        request,
        TaskSpec(fallback=lambda: schema.model_validate({"jobs": []}), rules=rule_errors(shown)),
        run_id=run_id,
    )
    if answered.outcome == "fallback":
        return None
    jobs: list[Any] = answered.value.jobs
    proposed = [Proposed(j.title, j.company, j.location, j.link_index) for j in jobs]
    return accept(proposed, flat, site=site, alert_date=alert_date, shown=shown)


async def read_with_ai(
    deps: MailAiDeps, flat: Flat, *, site: str, alert_date: datetime, run_id: UUID
) -> list[AlertJob] | None:
    """The jobs the email backs up (possibly none), or ``None`` when there was no usable answer.
    Raises ``MailAiUnavailableError`` when the AI cannot be asked."""

    async def record(call: LlmCallRecord) -> None:
        async with deps.sessions() as session:
            await CallsRepo(session).record(call)
            await session.commit()

    try:
        return await ask_alert_ai(
            deps.llm,
            record,
            deps.prompts,
            flat,
            site=site,
            alert_date=alert_date,
            run_id=run_id,
            provider=deps.provider,
        )
    except (AiUnavailable, RetryableLlmError) as error:
        raise MailAiUnavailableError(str(error)) from error


CONFIRMATION_PROMPT: Final = "read_application_email"


async def ask_confirmation_ai(
    llm: LlmPort,
    record: Callable[[LlmCallRecord], Awaitable[None]],
    prompts: PromptRegistry,
    raw: bytes,
    flat: Flat,
    *,
    site: str,
    received: datetime,
    run_id: UUID | None = None,
    provider: str = "openai",
    tier: str = "fast",
) -> tuple[Kind | str, ConfirmationJob | None]:
    """Is this email a confirmation, and of which job (004 FR-007, research R4)? Only the subject
    and the cut opening lines are sent (FR-011). No usable answer counts as ``unsure``."""
    prompt = prompts.load(CONFIRMATION_PROMPT)
    schema: type[BaseModel] = prompt.output_schema
    text = "\n".join([subject_of(raw), *cut([line.text for line in flat.lines])])
    request = LlmRequest(
        task=CONFIRMATION_PROMPT,
        prompt=prompt.render(email_block=delimit("email_text", text).text),
        output_schema=schema,
        tier=tier,  # type: ignore[arg-type]
        max_output_tokens=prompt.version.max_output_tokens,
    )
    chain = ValidatedLlm(llm, record, provider=provider)
    answered = await chain.run(
        request,
        TaskSpec(
            fallback=lambda: schema.model_validate({"kind": "unsure"}),
            rules=confirmation_rules(text),
        ),
        run_id=run_id,
    )
    out: Any = answered.value
    if answered.outcome == "fallback" or out.kind != "confirmation" or not out.company:
        return ("unsure" if answered.outcome == "fallback" else out.kind), None
    job = ConfirmationJob(
        company=out.company[:COMPANY_MAX],
        title=(out.title or None) and out.title[:TITLE_MAX],
        place=(out.place or None) and out.place[:PLACE_MAX],
        applied_on=out.applied_on or received.date(),
        platform=site,
        applied_via=VIA_OF_PLATFORM.get(site, "other_site"),
        read_by="ai",
    )
    return "confirmation", job


async def read_confirmation_with_ai(
    deps: MailAiDeps, raw: bytes, flat: Flat, *, site: str, received: datetime, run_id: UUID
) -> tuple[Kind | str, ConfirmationJob | None]:
    async def record(call: LlmCallRecord) -> None:
        async with deps.sessions() as session:
            await CallsRepo(session).record(call)
            await session.commit()

    try:
        return await ask_confirmation_ai(
            deps.llm,
            record,
            deps.prompts,
            raw,
            flat,
            site=site,
            received=received,
            run_id=run_id,
            provider=deps.provider,
        )
    except (AiUnavailable, RetryableLlmError) as error:
        raise MailAiUnavailableError(str(error)) from error
