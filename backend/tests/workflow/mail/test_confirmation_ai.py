"""004 T017: a confirmation sender's email no fixed reader knows (FR-007, FR-008, FR-009; US2
AS2-AS4). Fake Gmail, real PostgreSQL, a scripted fake AI. Synthetic emails only."""

from __future__ import annotations

from sqlalchemy import select
from tests.workflow.mail.test_ai_fallback import with_ai
from tests.workflow.mail.test_check import Env

from hiretitan.mail.infra.models import ApplicationReadingRow, MailReadMessageRow
from hiretitan.mail.infra.repos import SendersRepo
from hiretitan.platform.llm.fake import FakeLlm
from hiretitan.platform.llm.port import AiUnavailable
from hiretitan.search.infra.models import JobRow

TASK = "read_application_email"
ATS = "no-reply@ats.example.invalid"


def email(env: Env, name: str, subject: str, body: str) -> None:
    text = (
        f"From: Hiring <{ATS}>\nTo: jobseeker@example.invalid\nSubject: {subject}\n"
        "Date: Tue, 17 Nov 2026 08:00:00 +0530\nMIME-Version: 1.0\n"
        'Content-Type: text/plain; charset="utf-8"\n\n' + body + "\n"
    )
    (env.mailbox / "messages" / f"{name}.eml").write_text(text, "utf-8")


async def add_sender(env: Env) -> None:
    async with env.sessions() as session:
        await SendersRepo(session).add_custom(ATS, "application_update")
        await session.commit()


async def state(env: Env) -> tuple[list[JobRow], list[ApplicationReadingRow]]:
    async with env.sessions() as session:
        return (
            list(await session.scalars(select(JobRow))),
            list(await session.scalars(select(ApplicationReadingRow))),
        )


async def test_US2_AS2_the_ai_reads_an_unknown_confirmation(env: Env) -> None:
    llm = FakeLlm(
        by_task={
            TASK: [
                {
                    "kind": "confirmation",
                    "company": "Umbrella",
                    "title": "Data Analyst",
                    "place": "Pune",
                }
            ]
        }
    )
    with_ai(env, llm)
    await add_sender(env)
    email(env, "u1", "Your application to Umbrella", "We got it: Data Analyst, Pune. Good luck!")

    await env.check()

    jobs, readings = await state(env)
    assert [(j.company_name, j.title, j.state, j.applied_via) for j in jobs] == [
        ("Umbrella", "Data Analyst", "applied", "other_site")
    ]
    assert [(r.kind, r.read_by, r.change) for r in readings] == [("confirmation", "ai", "created")]
    sent = "\n".join(str(c) for c in llm.calls)
    assert "Good luck" in sent  # the cut opening lines were the AI's input


async def test_US2_AS3_unsure_never_marks_a_job_applied(env: Env) -> None:
    with_ai(env, FakeLlm(by_task={TASK: [{"kind": "unsure"}]}))
    await add_sender(env)
    email(env, "u2", "About your application", "Unfortunately we will not move forward.")

    await env.check()

    jobs, readings = await state(env)
    assert jobs == []
    assert [(r.kind, r.change) for r in readings] == [("unsure", "none")]


async def test_US2_AS4_with_no_ai_the_email_waits(env: Env) -> None:
    await add_sender(env)
    email(env, "u3", "Your application to Umbrella", "We got it: Data Analyst.")

    await env.check()

    jobs, readings = await state(env)
    assert (jobs, readings) == ([], [])
    async with env.sessions() as session:
        outcomes = list(await session.scalars(select(MailReadMessageRow.outcome)))
    assert outcomes == ["needs_ai"]


async def test_FR009_an_ai_that_cannot_be_asked_leaves_it_waiting(env: Env) -> None:
    with_ai(env, FakeLlm(by_task={TASK: [AiUnavailable("key_missing")]}))
    await add_sender(env)
    email(env, "u4", "Your application to Umbrella", "We got it: Data Analyst.")

    await env.check()

    jobs, _readings = await state(env)
    assert jobs == []
