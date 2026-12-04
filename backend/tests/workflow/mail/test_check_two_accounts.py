# ruff: noqa: F811  (the imported `env` fixture is the one the tests below ask for)
"""005 T028: one mail check reads the job-search Gmail account and, when there is one, a separate
LinkedIn account, each with its own query (FR-023, FR-024, SC-005, SC-006, US5 AS2, AS3; research
R6; clarification "only mail after it is connected"). Fake Gmail over synthetic mail, real DB."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from tests.workflow.mail.test_check import NOW, Env, WatchedGmail, env, the_check  # noqa: F401

from hiretitan.mail.application.ports import MailAccessEndedError, MailRole
from hiretitan.mail.infra.repos import ConnectionRepo
from hiretitan.search.infra.models import JobRow

LINKEDIN_ADDRESS = "social@example.invalid"


class TwoAccounts:
    def __init__(self, env: Env, tmp_path: Path) -> None:
        self.env = env
        folder = tmp_path / "linkedin-gmail"
        (folder / "messages").mkdir(parents=True)
        (folder / "profile.json").write_text(json.dumps({"address": LINKEDIN_ADDRESS}), "utf-8")
        self.folder = folder
        self.gmail = WatchedGmail(folder)
        self.ended: list[str] = []

    async def connect(
        self, role: MailRole = "linkedin", *, at: object = NOW - timedelta(days=3)
    ) -> None:
        async def linkedin_ended(message: str) -> None:
            self.ended.append(message)

        self.env.deps = replace(
            self.env.deps, linkedin_reader=self.gmail, on_linkedin_access_ended=linkedin_ended
        )
        async with self.env.sessions() as session:
            await ConnectionRepo(session).connect(LINKEDIN_ADDRESS, at, role)  # type: ignore[arg-type]
            await session.commit()

    def add(self, *names: str, as_sender: str | None = None) -> None:
        """Fixture emails into the LinkedIn account's mailbox."""
        main = self.env.mailbox
        self.env.mailbox = self.folder
        try:
            self.env.add(*names, as_sender=as_sender)
        finally:
            self.env.mailbox = main


@pytest.fixture
async def two(env: Env, tmp_path: Path) -> TwoAccounts:
    both = TwoAccounts(env, tmp_path)
    await both.connect()
    return both


async def titles(env: Env) -> list[str]:
    async with env.sessions() as session:
        return [j.title for j in await session.scalars(select(JobRow))]


async def test_FR023_each_account_has_its_own_query(env: Env, two: TwoAccounts) -> None:
    await env.check()

    (job_query,) = env.gmail.queries
    (linkedin_query,) = two.gmail.queries
    assert "linkedin.com" not in job_query  # the job-search query leaves LinkedIn out
    assert "naukri.com" in job_query
    assert "naukri" not in linkedin_query  # the LinkedIn query has only LinkedIn's senders
    assert "jobs-noreply@linkedin.com" in linkedin_query
    assert "invitations@linkedin.com" in linkedin_query
    assert "linkedin.com" in linkedin_query.replace("@linkedin.com", "")  # and the domain


async def test_SC005_each_mail_is_read_only_from_its_own_account(
    env: Env, two: TwoAccounts
) -> None:
    env.add("naukri-01")  # Naukri mail in the job-search inbox: read
    env.add("linkedin-01")  # LinkedIn mail in the job-search inbox: never looked at
    two.add("linkedin-01")  # LinkedIn mail in the LinkedIn inbox: read
    two.add("naukri-01")  # Naukri mail in the LinkedIn inbox: never looked at

    run_id = await env.check()

    assert env.gmail.fetched == ["naukri-01"]
    assert two.gmail.fetched == ["linkedin-01"]
    assert len(await titles(env)) == 6 + 3  # naukri-01 has 6 jobs and linkedin-01 has 3
    check = await the_check(env, run_id)
    assert (check.emails_listed, check.emails_read, check.ended) == (2, 2, "finished")
    assert check.accounts == [
        {"role": "job_search", "ended": "finished"},
        {"role": "linkedin", "ended": "finished"},
    ]


async def test_FR024_a_failing_account_marks_only_itself_and_the_other_is_still_read(
    env: Env,
    two: TwoAccounts,
) -> None:
    env.add("naukri-01")
    two.add("linkedin-01")
    two.gmail.fail_on = {1: MailAccessEndedError("revoked")}

    run_id = await env.check()

    assert two.ended == ["revoked"]  # only the LinkedIn connection is told
    assert env.access_ended == []
    assert len(await titles(env)) == 6  # the job-search account was read as usual
    check = await the_check(env, run_id)
    assert check.accounts == [
        {"role": "job_search", "ended": "finished"},
        {"role": "linkedin", "ended": "access_ended"},
    ]
    assert check.ended == "access_ended"


async def test_US5_AS3_a_linkedin_account_that_needs_reconnecting_is_not_read(
    env: Env,
    two: TwoAccounts,
) -> None:
    two.add("linkedin-01")
    env.add("naukri-01")
    async with env.sessions() as session:
        await ConnectionRepo(session).set_state("needs_reconnect", "ended", "linkedin")
        await session.commit()

    run_id = await env.check()

    assert two.gmail.queries == []  # not asked until it is reconnected
    (job_query,) = env.gmail.queries
    assert "linkedin.com" not in job_query  # and LinkedIn mail is not looked for in the other one
    assert len(await titles(env)) == 6
    check = await the_check(env, run_id)
    assert check.accounts == [{"role": "job_search", "ended": "finished"}]


async def test_clarification_only_mail_after_the_account_was_connected(
    env: Env,
    tmp_path: Path,
) -> None:
    both = TwoAccounts(env, tmp_path)
    connected = NOW - timedelta(hours=1)  # 11:00; "-01" fixtures are from 08:00 the same day
    await both.connect(at=connected)
    both.add("linkedin-01", as_sender="jobalerts-noreply@linkedin.com")

    await env.check()

    (query,) = both.gmail.queries
    assert f"after:{int(connected.timestamp())}" in query
    assert both.gmail.fetched == []  # older than the connection: not read


async def test_EC_a_linkedin_account_without_a_job_search_account(
    env: Env, two: TwoAccounts
) -> None:
    two.add("linkedin-01")
    async with env.sessions() as session:
        await ConnectionRepo(session).remove("job_search")
        await session.commit()

    run_id = await env.check()

    assert env.gmail.queries == []  # no job-search account to read
    assert two.gmail.fetched == ["linkedin-01"]
    assert len(await titles(env)) == 3
    check = await the_check(env, run_id)
    assert (check.ended, check.accounts) == (
        "finished",
        [{"role": "linkedin", "ended": "finished"}],
    )


async def test_FR024_the_run_details_say_which_account_failed(env: Env, two: TwoAccounts) -> None:
    from hiretitan.mail_wiring import mail_run_details

    env.add("naukri-01")
    two.add("linkedin-01")
    two.gmail.fail_on = {1: MailAccessEndedError("revoked")}

    run_id = await env.check()

    async with env.sessions() as session:
        details = await mail_run_details(session, run_id)
    assert details is not None
    assert [(a.role, a.ended) for a in details.accounts] == [
        ("job_search", "finished"),
        ("linkedin", "access_ended"),
    ]
