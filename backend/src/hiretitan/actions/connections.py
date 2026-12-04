"""Mikasa records a LinkedIn connection request the person sent (feature 005, contracts/actions.md).

The same use case as "Record a connection request" on the job page. HireTitan never sends a
request or a message (constitution I); this only notes that the person did. Undo removes the
request with its outreach record (004 undo).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from hiretitan.actions.outreach import RECORD, _current, undo_record
from hiretitan.actions.refs import Ref
from hiretitan.actions.spec import ActionContext, ActionError, ActionSpec, Applied, ChangeView
from hiretitan.connections.application.requests import (
    RequestError,
    record_request,
    set_status,
    undo,
)
from hiretitan.connections_wiring import SqlNoticeStore, SqlRequestStore
from hiretitan.drafts.application.sent import NewContact, status_after
from hiretitan.drafts_wiring import SqlSentStore


class ConnectionRequestArgs(BaseModel):
    job: str = Field(description="The job, like job:<id>")
    contact: str | None = Field(None, description="Who it went to, like contact:<id>")
    new_contact_name: str | None = Field(
        None, max_length=120, description="Someone not yet a contact: their name"
    )
    new_contact_role: str | None = Field(None, max_length=120)
    new_contact_linkedin: str | None = Field(None, max_length=500, description="Profile link")
    add_company: bool = Field(
        False, description="Only after the person said yes: add the job's company to the list"
    )
    sent_on: date | None = Field(None, description="The day it was sent, if not today")


def _refusal(error: RequestError) -> ActionError:
    if error.reason == "same_name_contact" and error.ref is not None:
        return ActionError(
            error.reason,
            f"{Ref('contact', error.ref)} has that name at the company. Ask whether it is them.",
        )
    return ActionError(error.reason, str(error))


async def record_connection_request(
    ctx: ActionContext, args: ConnectionRequestArgs
) -> Applied | ActionError:
    job_id = Ref.parse(args.job, expect="job").id
    sent = SqlSentStore(ctx.session)
    before = await sent.job_status(job_id)
    if before is None:
        return ActionError("not_found", "That job is not in HireTitan.")
    try:
        done = await record_request(
            sent,
            SqlRequestStore(ctx.session),
            job_id,
            contact_id=Ref.parse(args.contact, expect="contact").id if args.contact else None,
            new_contact=NewContact(
                args.new_contact_name, args.new_contact_role, args.new_contact_linkedin
            )
            if args.new_contact_name
            else None,
            add_company=args.add_company,
            sent_on=args.sent_on,
            today=ctx.now.date(),
            now=ctx.now,
            recorded_by="mikasa",
        )
    except RequestError as error:
        return _refusal(error)
    day = args.sent_on or ctx.now.date()
    return Applied(
        "job",
        job_id,
        before,
        status_after(before, "connection_request", None, day),
        f"Recorded your connection request of {day.isoformat()} as Pending.",
        [str(Ref("job", job_id))],
        created_rows=[f"{RECORD}:{done.record_id}"],
    )


class ConnectionStatusArgs(BaseModel):
    connection: str = Field(description="The request, like connection:<id> from get_job")
    status: Literal["accepted", "gave_up"]


LABEL = {"accepted": "Accepted", "gave_up": "Gave up"}


async def set_connection_status(
    ctx: ActionContext, args: ConnectionStatusArgs
) -> Applied | ActionError:
    request_id = Ref.parse(args.connection, expect="connection").id
    store = SqlNoticeStore(ctx.session)
    before = await store.dates_of(request_id)
    if before is None:
        return ActionError("not_found", "That connection request is not in HireTitan.")
    try:
        view = await set_status(store, request_id, args.status, ctx.now)
    except RequestError as error:
        return ActionError(error.reason, str(error))
    return Applied(
        "connection",
        request_id,
        {"status": before.status},
        {"status": view.status},
        f"Marked the connection request {LABEL[args.status]}.",
        [str(Ref("job", view.job_id))],
    )


async def _status(ctx: ActionContext, request_id: UUID) -> Mapping[str, Any] | None:
    found = await SqlNoticeStore(ctx.session).dates_of(request_id)
    return None if found is None else {"status": found.status}


async def _undo_status(ctx: ActionContext, change: ChangeView) -> None:
    await undo(SqlNoticeStore(ctx.session), change.target_id, ctx.now)


CHANGES: tuple[ActionSpec, ...] = (
    ActionSpec(
        name="record_connection_request",
        description=(
            "Record a LinkedIn connection request the person sent for a job (HireTitan never "
            "sends). It starts as Pending."
        ),
        args=ConnectionRequestArgs,
        kind="small",
        handler=record_connection_request,
        undo=undo_record,
        current=_current,
        invalidate=("jobs", "pipeline", "connections"),
        mirrors=("POST /jobs/{job_id}/connections",),
    ),
    ActionSpec(
        name="set_connection_status",
        description=(
            "Mark a recorded LinkedIn connection request Accepted or Gave up, as the person says. "
            "Get its connection ref from get_job."
        ),
        args=ConnectionStatusArgs,
        kind="small",
        handler=set_connection_status,
        undo=_undo_status,
        current=_status,
        invalidate=("jobs", "pipeline", "connections"),
        mirrors=("POST /connections/{request_id}/status",),
    ),
)
