"""The mail check: read the last 24 hours of alert mail from the enabled senders, once each, and
hand the jobs to the search module (feature 002c, US2; research R2, R8, R13).

A check is a search run in the mode ``mail_alerts``. This workflow lists the matching messages
(at most 200, FR-012), skips those already read (FR-011), reads the rest in batches of 20, and for
each batch records the emails and stores their jobs in one transaction. Stop is looked for between
batches and once more at the end (FR-010). It ends with the counts, which add up (FR-026).

Untrusted mail (constitution III): the email is flattened in memory, screened, and dropped; no
subject, snippet or body is stored (FR-016). With an AI set up, the AI reads each alert first and
the fixed readers are the fallback (FR-013b, amended 2026-11-24).

Whatever goes wrong, the check ends: Gmail refusing or not answering ends it with a reason, and
any other error ends it as failed, so a run is never left "running" and the next check can start.
"""

from __future__ import annotations

import asyncio
import logging
import traceback
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, Final, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiretitan.mail.application.alert_prompt import shown_links
from hiretitan.mail.application.ports import (
    AlertBatchSink,
    CheckAbandonedError,
    CheckRuns,
    MailAccessEndedError,
    MailMessageNotFoundError,
    MailReader,
    MailUnavailableError,
    ReadEmail,
)
from hiretitan.mail.domain.acceptances import acceptance_in
from hiretitan.mail.domain.alert_checks import merge
from hiretitan.mail.domain.confirmations.email import confirmation_in
from hiretitan.mail.domain.mime import Flat, UnreadableMessageError, flatten_message
from hiretitan.mail.domain.readers import READERS, read_alert
from hiretitan.mail.domain.senders import build_query, domains_of, site_for_address
from hiretitan.mail.infra.repos import (
    ConnectionRepo,
    MailChecksRepo,
    ReadMessagesRepo,
    SendersRepo,
)
from hiretitan.mail.workflow.ai_read import (
    AI_EMAILS_MAX,
    MailAiDeps,
    MailAiUnavailableError,
    read_confirmation_with_ai,
    read_with_ai,
)
from hiretitan.platform.clock import ClockPort
from hiretitan.platform.runtime.infra.runs_repo import Run
from hiretitan.platform.runtime.runner import WorkflowDef
from hiretitan.platform.untrusted.screen import screen

_log = logging.getLogger(__name__)

MAIL_CHECK_WORKFLOW: Final = "mail_check"
MESSAGES_MAX: Final = 200  # FR-012
BATCH_SIZE: Final = 20
LIST_PAGE: Final = 100
PAGES_MAX: Final = 5
NO_SENDER: Final = "unknown@invalid"
ERROR_MESSAGE: Final = "The check stopped because of an error."

Publish = Callable[[str, dict[str, Any]], Awaitable[None]]


class CheckState(TypedDict, total=False):
    run_id: str


@dataclass(frozen=True)
class CheckDeps:
    sessions: async_sessionmaker[AsyncSession]
    reader: MailReader
    sink: AlertBatchSink
    runs: CheckRuns
    clock: ClockPort
    publish: Publish | None = None
    # told when Gmail refuses the saved access (the connection is then marked "reconnect")
    on_access_ended: Callable[[str], Awaitable[None]] | None = None
    # 005: the LinkedIn Gmail account, when it is a different one (None: LinkedIn mail is read
    # from the job-search account, as before)
    linkedin_reader: MailReader | None = None
    on_linkedin_access_ended: Callable[[str], Awaitable[None]] | None = None
    # reads an email no fixed reader can (FR-013a); None: such an email is only counted
    ai: MailAiDeps | None = None


@dataclass
class _Totals:
    listed: int = 0
    skipped: int = 0
    read: int = 0  # emails read, with jobs or none
    unreadable: int = 0
    more_remaining: bool = False
    emails: list[ReadEmail] = field(default_factory=list)
    batches: int = 0
    run_id: UUID | None = None  # the workflow run, for the AI call records
    ai_asked: int = 0  # emails sent to the AI in this check
    ai_down: bool = False  # the AI could not be asked: do not try again in this check
    sites: frozenset[str] = frozenset()  # built-in sites switched on: their domains count too
    confirmation_senders: frozenset[str] = frozenset()  # addresses of confirmation senders (004)
    connection_senders: frozenset[str] = frozenset()  # addresses that send acceptances (005)
    acceptances: int = 0  # acceptance emails taken so far in this check
    accounts: list[dict[str, Any]] = field(default_factory=list)  # {role, ended} per account read


@dataclass(frozen=True)
class _Account:
    """One Gmail account a check reads, with only the senders that belong to it."""

    role: str
    reader: MailReader
    site_of: dict[str, str]
    sites: frozenset[str]
    not_before: datetime | None
    on_ended: Callable[[str], Awaitable[None]] | None


class _Nothing(Exception):
    """No sender is on: the check ends at once with nothing listed."""


def _where(error: BaseException) -> str:
    """The error's type and the line it came from, never its message: an error raised while
    reading an email can carry the email's text, which must not reach a log line (FR-016)."""
    frames = traceback.extract_tb(error.__traceback__)
    if not frames:
        return type(error).__name__
    last = frames[-1]
    return f"{type(error).__name__} at {Path(last.filename).name}:{last.lineno}"


def _signals(flat: Flat) -> list[dict[str, Any]]:
    """Text in the email that looks like instructions to an AI (FR-014): flagged, never obeyed.

    Only which rule matched, how serious it is and where (visible or hidden) is kept. The email's
    own words are not stored (FR-016), so ``excerpt`` stays empty."""
    visible = screen("\n".join(line.text for line in flat.lines))
    hidden = screen("\n".join(flat.hidden), "hidden")
    return [
        {"rule_id": f.rule_id, "severity": f.severity, "excerpt": "", "location": f.location}
        for f in [*visible, *hidden]
    ]


def read_email_flat(
    message_id: str,
    sender: str,
    received_at: Any,
    raw: bytes,
    site: str,
    listed: bool = True,
    confirmation_sender: bool = False,
    connection_sender: bool = False,
) -> tuple[ReadEmail, Flat | None]:
    """One email in, what the fixed readers made of it, and the flattened email whenever the AI may
    read it too (FR-013b): an email from a listed sender, or site-domain mail in which a reader
    found jobs. A built-in site whose reader finds nothing in a non-empty
    email is counted as unreadable (FR-017); an unlisted sender waits for the AI. An email with no
    trustworthy sender is unreadable and is never read for jobs, by a reader or by the AI."""
    if not sender:
        return ReadEmail(message_id, NO_SENDER, received_at, "unreadable", None, [], []), None
    try:
        flat = flatten_message(raw)
    except UnreadableMessageError:
        return ReadEmail(message_id, sender, received_at, "unreadable", None, [], []), None
    if connection_sender:
        # 005: only an acceptance is read, by a fixed reader with no AI; any other mail from this
        # sender keeps its message id and nothing else (FR-013)
        accepted, acceptance = acceptance_in(raw, flat)
        if acceptance is not None:
            words = acceptance.name + chr(10) + (acceptance.headline or "")
            signals = [
                {
                    "rule_id": f.rule_id,
                    "severity": f.severity,
                    "excerpt": "",
                    "location": f.location,
                }
                for f in screen(words)
            ]
            email = ReadEmail(message_id, sender, received_at, "read", "acceptance", [], signals)
            return replace(email, acceptance=acceptance, connection=True), None
        outcome, reader = ("unreadable", None) if accepted else ("no_jobs", "ignored")
        return ReadEmail(
            message_id, sender, received_at, outcome, reader, [], [], connection=True
        ), None
    signals = _signals(flat)
    _kind, confirmation = confirmation_in(raw, flat, site, received_at)
    if confirmation is not None:  # an application, read with no AI (004 FR-004)
        reader = f"confirmation:{confirmation.platform}"
        email = ReadEmail(message_id, sender, received_at, "read", reader, [], signals)
        return replace(email, confirmation=confirmation), None
    if confirmation_sender and _kind != "alert":
        # a confirmation sender's email no fixed reader knows: the AI says what it is (FR-007)
        return ReadEmail(message_id, sender, received_at, "needs_ai", PENDING, [], signals), flat
    jobs = read_alert(site, flat, received_at)
    if jobs:
        return ReadEmail(message_id, sender, received_at, "read", site, jobs, signals), flat
    if not listed:
        # mail from a site's domain, from an address not on the list: only an alert is kept; a
        # receipt, a message or a newsletter is dropped quietly (no AI, not "could not read")
        return ReadEmail(message_id, sender, received_at, "no_jobs", "domain", [], signals), None
    if not flat.lines and not flat.links:
        return ReadEmail(message_id, sender, received_at, "no_jobs", None, [], signals), None
    outcome = "unreadable" if site in READERS else "needs_ai"
    return ReadEmail(message_id, sender, received_at, outcome, None, [], signals), flat


def read_email(message_id: str, sender: str, received_at: Any, raw: bytes, site: str) -> ReadEmail:
    """``read_email_flat`` without the flattened email: what the fixed readers made of it."""
    return read_email_flat(message_id, sender, received_at, raw, site)[0]


async def _ask_ai(
    deps: CheckDeps, totals: _Totals, email: ReadEmail, flat: Flat, site: str
) -> ReadEmail:
    """The AI reads the email first (FR-013b); the fixed readers' result is the fallback. It never
    fails the check. With no AI set up the email stays as the fixed readers left it. An AI that
    cannot be asked is not asked again in this check: an email the readers read keeps their jobs,
    one they could not read waits for the next check (``needs_ai``). An unusable or empty answer
    leaves the readers' jobs; with none, the email is final (``unreadable`` or ``no_jobs``)."""
    if deps.ai is None or totals.run_id is None:
        return email
    fixed = email.jobs
    if not shown_links(flat):  # a job is named by its link: with none there is nothing to ask
        return email if fixed else replace(email, outcome="unreadable")
    if totals.ai_down or totals.ai_asked >= AI_EMAILS_MAX:
        return email if fixed else replace(email, outcome="needs_ai")
    totals.ai_asked += 1
    try:
        jobs = await read_with_ai(
            deps.ai, flat, site=site, alert_date=email.received_at, run_id=totals.run_id
        )
    except MailAiUnavailableError:
        totals.ai_down = True
        _log.info("The AI could not be asked; the fixed readers' reading is used.")
        return email if fixed else replace(email, outcome="needs_ai")
    except Exception as error:
        # only the kind of error is logged: a provider's message can quote what it was sent
        _log.warning("The AI could not read one email (%s).", type(error).__name__)
        return email if fixed else replace(email, outcome="needs_ai")
    if not jobs:
        if fixed:
            return email
        if jobs is None:
            return replace(email, outcome="unreadable")
        return replace(email, outcome="no_jobs", reader="ai")
    merged = merge(jobs, fixed)
    reader = "ai" if len(merged) == len(jobs) else f"ai+{email.reader}"
    return replace(email, outcome="read", reader=reader, jobs=merged)


PENDING: Final = "confirmation_pending"


async def _ask_confirmation_ai(
    deps: CheckDeps, totals: _Totals, email: ReadEmail, raw: bytes, flat: Flat, site: str
) -> ReadEmail:
    """A confirmation sender's email no fixed reader knows (004 FR-007..FR-009). Only the cut
    opening lines go to the AI. A confirmation becomes an application; an alert goes on to the
    alert readers; unsure or no usable answer never marks a job applied; with no AI, or an AI that
    cannot be asked, the email waits for the next check."""
    waiting = replace(email, outcome="needs_ai", reader=None)
    if deps.ai is None or totals.run_id is None:
        return waiting
    if totals.ai_down or totals.ai_asked >= AI_EMAILS_MAX:
        return waiting
    totals.ai_asked += 1
    try:
        kind, job = await read_confirmation_with_ai(
            deps.ai, raw, flat, site=site, received=email.received_at, run_id=totals.run_id
        )
    except MailAiUnavailableError:
        totals.ai_down = True
        return waiting
    except Exception as error:
        _log.warning("The AI could not read one email (%s).", type(error).__name__)
        return waiting
    if kind == "confirmation" and job is not None:
        return replace(email, outcome="read", reader="confirmation:ai", confirmation=job)
    if kind == "alert":
        return await _ask_ai(deps, totals, replace(email, reader=None), flat, site)
    return replace(email, outcome="read", reader="confirmation:ai", application_kind="unsure")


async def _publish(deps: CheckDeps, name: str, data: dict[str, Any]) -> None:
    """An event only refreshes the page: failing to send one never fails or repeats a check."""
    if deps.publish is None:
        return
    try:
        await deps.publish(name, data)
    except Exception:
        _log.warning("Could not publish %s.", name, exc_info=True)


async def _flush(deps: CheckDeps, state: _Totals, search_run_id: UUID, check_id: UUID) -> None:
    """Record the emails read so far, with their jobs, in one transaction; then the totals."""
    if not state.emails:
        return
    state.batches += 1
    counts = await deps.sink.store(
        search_run_id=search_run_id,
        mail_check_id=check_id,
        batch_no=state.batches,
        emails=state.emails,
        now=deps.clock.now(),
    )
    state.emails = []
    state.acceptances += counts.acceptances
    async with deps.sessions() as session:
        await MailChecksRepo(session).set_counts(
            check_id,
            listed=state.listed,
            skipped=state.skipped,
            read=state.read,
            unreadable=state.unreadable,
            more_remaining=state.more_remaining,
            acceptances=state.acceptances,
        )
        await session.commit()
    await _publish(
        deps,
        "search.batch_done",
        {
            "search_run_id": str(search_run_id),
            "emails_read": state.read,
            "emails_listed": state.listed,
            "added": counts.new,
        },
    )


async def _list_ids(reader: MailReader, query: str, totals: _Totals) -> list[str]:
    """The ids to look at: at most 200, in order, each once (a page can repeat an id when mail
    arrives meanwhile), and never more than a few pages (a broken answer cannot loop forever)."""
    ids: list[str] = []
    token: str | None = None
    for _page in range(PAGES_MAX):
        page = await reader.list_ids(query, page_token=token, max_results=LIST_PAGE)
        ids = list(dict.fromkeys([*ids, *page.ids]))
        token = page.next_page_token
        if token is None or len(ids) >= MESSAGES_MAX:
            break
    totals.more_remaining |= token is not None or len(ids) > MESSAGES_MAX
    return ids[:MESSAGES_MAX]


async def _read_one(
    deps: CheckDeps,
    reader: MailReader,
    totals: _Totals,
    message_id: str,
    site_of: dict[str, str],
    now: Any,
) -> None:
    """Fetch and read one email. Only Gmail refusing or not answering stops the check; anything
    that goes wrong with this one email only makes it "could not be read"."""
    try:
        raw = await reader.get_raw(message_id)
    except MailMessageNotFoundError:
        totals.unreadable += 1  # deleted since it was listed
        return
    except (MailAccessEndedError, MailUnavailableError):
        raise
    except UnreadableMessageError:
        totals.unreadable += 1
        totals.emails.append(ReadEmail(message_id, NO_SENDER, now, "unreadable", None, [], []))
        return
    except Exception as error:
        _log.warning("One email could not be fetched (%s).", _where(error))
        totals.unreadable += 1
        return
    listed = raw.sender in site_of
    site = site_of[raw.sender] if listed else site_for_address(raw.sender, totals.sites)
    if site is None:
        # Gmail matched the message by a display name or an alias, not by a listed address or a
        # site's own domain: no reader and no AI looks at it, however it is dressed
        totals.unreadable += 1
        sender = raw.sender or NO_SENDER
        totals.emails.append(ReadEmail(message_id, sender, now, "unreadable", None, [], []))
        return
    try:
        # parsing up to 2 MB must not hold the worker's event loop
        email, flat = await asyncio.to_thread(
            read_email_flat,
            message_id,
            raw.sender,
            raw.received_at,
            raw.raw,
            site,
            listed,
            raw.sender in totals.confirmation_senders,
            raw.sender in totals.connection_senders,
        )
        if flat is not None and email.reader == PENDING:
            email = await _ask_confirmation_ai(deps, totals, email, raw.raw, flat, site)
        elif flat is not None:
            email = await _ask_ai(deps, totals, email, flat, site)
    except Exception as error:
        _log.warning("One email could not be read (%s).", _where(error))
        email = ReadEmail(
            message_id, raw.sender or NO_SENDER, raw.received_at, "unreadable", None, [], []
        )
    totals.emails.append(email)
    if email.outcome in ("read", "no_jobs"):
        totals.read += 1
    else:
        totals.unreadable += 1


async def _finish(
    deps: CheckDeps,
    totals: _Totals,
    search_run_id: UUID,
    check_id: UUID,
    ended: str,
    outcome: str,
    message: str | None,
) -> None:
    async with deps.sessions() as session:
        await MailChecksRepo(session).finish(
            check_id,
            listed=totals.listed,
            skipped=totals.skipped,
            read=totals.read,
            unreadable=totals.unreadable,
            more_remaining=totals.more_remaining,
            acceptances=totals.acceptances,
            ended=ended,
            accounts=totals.accounts,
        )
        await session.commit()
    await deps.runs.finish(search_run_id, outcome=outcome, message=message, now=deps.clock.now())
    await _publish(
        deps,
        "search.finished",
        {"search_run_id": str(search_run_id), "outcome": outcome, "stop_message": message},
    )


async def run_check(deps: CheckDeps, state: CheckState) -> CheckState:
    workflow_run_id = UUID(state["run_id"])
    started = await deps.runs.locate(workflow_run_id)
    if started is None:
        return {}
    search_run_id, check_id = started.search_run_id, started.mail_check_id
    now = deps.clock.now()
    totals = _Totals(run_id=workflow_run_id)
    ended, outcome, message = "finished", "finished", None

    try:
        async with deps.sessions() as session:
            senders = [s for s in await SendersRepo(session).list_all() if s.enabled]
            totals.confirmation_senders = frozenset(
                s.address for s in senders if s.purpose == "application_update"
            )
            totals.connection_senders = frozenset(
                s.address for s in senders if s.purpose == "connection_update"
            )
            links = ConnectionRepo(session)
            job_row, linkedin_row = await links.get(), await links.get("linkedin")
            await links.mark_check_started(now)
            await session.commit()
        if job_row is None and linkedin_row is None:
            raise CheckAbandonedError  # Disconnect or Delete all came first
        accounts = _accounts(deps, senders, job_row, linkedin_row)
        if not accounts:
            raise _Nothing
        for account in accounts:
            result = await _read_account(deps, totals, account, search_run_id, check_id, now)
            totals.accounts.append({"role": account.role, "ended": result})
            if result == "stopped":
                ended, outcome = "stopped", "stopped_by_user"
                break
        else:
            failed = next((a["ended"] for a in totals.accounts if a["ended"] != "finished"), None)
            if failed is not None:
                ended, outcome, message = failed, "failed", _FAILURES[failed]
    except _Nothing:
        pass
    except CheckAbandonedError:
        # Disconnect or Delete all while reading: what was read is dropped, nothing more is read
        ended, outcome, message = "stopped", "stopped_by_user", None
        totals.emails = []
        totals.read = totals.unreadable = 0
    try:
        await _flush(deps, totals, search_run_id, check_id)
    except Exception as error:
        _log.error("The last emails of a mail check could not be stored (%s).", _where(error))
        ended, outcome, message = "failed", "failed", ERROR_MESSAGE
    await _finish(deps, totals, search_run_id, check_id, ended, outcome, message)
    return {}


_FAILURES: Final = {
    "access_ended": "Gmail access has ended.",
    "gmail_unavailable": "Gmail did not answer.",
    "failed": ERROR_MESSAGE,
}


def _accounts(deps: CheckDeps, senders: list[Any], job: Any, linkedin: Any) -> list[_Account]:
    """The accounts this check reads. A LinkedIn account of its own takes the LinkedIn senders
    away from the job-search account, and is read only while it works and only for mail from after
    it was connected (FR-023, FR-024, R6)."""
    own = linkedin is not None
    wanted: list[tuple[str, MailReader, list[Any], Any, Any]] = []
    if job is not None and job.state == "connected":
        mine = [s for s in senders if not (own and s.site == "linkedin")]
        wanted.append(("job_search", deps.reader, mine, None, deps.on_access_ended))
    if own and linkedin.state == "connected" and deps.linkedin_reader is not None:
        theirs = [s for s in senders if s.site == "linkedin"]
        wanted.append(
            (
                "linkedin",
                deps.linkedin_reader,
                theirs,
                linkedin.connected_at,
                deps.on_linkedin_access_ended,
            )
        )
    return [
        _Account(
            role,
            reader,
            {s.address: s.site for s in chosen},
            frozenset(s.site for s in chosen if s.built_in),
            not_before,
            on_ended,
        )
        for role, reader, chosen, not_before, on_ended in wanted
        if chosen
    ]


async def _read_account(
    deps: CheckDeps,
    totals: _Totals,
    account: _Account,
    search_run_id: UUID,
    check_id: UUID,
    now: Any,
) -> str:
    """One account's mail: how it ended. Only Gmail refusing or not answering stops it, and only
    this account (FR-024); Disconnect or Delete all (CheckAbandonedError) stops the whole check."""
    totals.sites = account.sites
    try:
        query = build_query(
            sorted(account.site_of), now, domains_of(account.sites), not_before=account.not_before
        )
        ids = await _list_ids(account.reader, query, totals)
        totals.listed += len(ids)
        async with deps.sessions() as session:
            done = await ReadMessagesRepo(session).already_read(ids)
        totals.skipped += len(done)
        wanted = [i for i in ids if i not in done]

        for number, message_id in enumerate(wanted):
            if number % BATCH_SIZE == 0:  # a new batch: store the last one, then look for Stop
                await _flush(deps, totals, search_run_id, check_id)
                if await deps.runs.stop_requested(search_run_id):
                    totals.more_remaining = True
                    return "stopped"
            await _read_one(deps, account.reader, totals, message_id, account.site_of, now)
        await _flush(deps, totals, search_run_id, check_id)
        if await deps.runs.stop_requested(search_run_id):  # Stop during the last batch
            return "stopped"
        return "finished"
    except MailAccessEndedError as error:
        _log.warning("A mail check ended for one account: Gmail access has ended.")
        if account.on_ended is not None:
            await account.on_ended(str(error))
        return "access_ended"
    except MailUnavailableError:
        _log.warning("A mail check ended for one account: Gmail did not answer.")
        return "gmail_unavailable"
    except CheckAbandonedError:
        raise
    except Exception as error:
        # whatever else went wrong: this account's check ends as failed (never retried into the
        # same failure) and the next one can start
        _log.error("A mail check failed (%s).", _where(error))
        return "failed"


def mail_check_workflow(deps: CheckDeps) -> WorkflowDef:
    def build(saver: BaseCheckpointSaver[Any]) -> Any:
        graph = StateGraph(CheckState)
        graph.add_node("check", partial(run_check, deps))
        graph.add_edge(START, "check")
        graph.add_edge("check", END)
        return graph.compile(checkpointer=saver)

    def initial_input(run: Run) -> dict[str, Any]:
        return {"run_id": str(run.id)}

    async def on_failed(run: Run) -> None:
        """The runner gave up on this run: end its check as failed so it is never left running."""
        started = await deps.runs.locate(run.id)
        if started is None:
            return
        async with deps.sessions() as session:
            check = await MailChecksRepo(session).get(started.mail_check_id)
            if check is not None and check.ended is None:
                await MailChecksRepo(session).mark_failed(started.mail_check_id)
                await session.commit()
        await deps.runs.finish(
            started.search_run_id, outcome="failed", message=ERROR_MESSAGE, now=deps.clock.now()
        )

    return WorkflowDef(build=build, initial_input=initial_input, on_failed=on_failed)
