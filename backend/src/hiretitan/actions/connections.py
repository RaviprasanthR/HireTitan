"""Mikasa records a LinkedIn connection request the person sent (feature 005, contracts/actions.md).

The same use case as "Record a connection request" on the job page. HireTitan never sends a
request or a message (constitution I); this only notes that the person did. Undo removes the
request with its outreach record (004 undo).
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from hiretitan.actions.outreach import RECORD, _current, undo_record
from hiretitan.actions.refs import Ref
from hiretitan.actions.spec import ActionContext, ActionError, ActionSpec, Applied
from hiretitan.connections.application.requests import RequestError, record_request
from hiretitan.connections_wiring import SqlRequestStore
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
)
