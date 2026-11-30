"""Mikasa records a draft the person sent themselves (feature 004, FR-020..FR-023).

The same use case as "Mark as sent" on the draft page (FR-026): an email is an application or a
question, a referral message a LinkedIn message, a connection request a connection request.
HireTitan never sends anything; this only notes that the person did (constitution I).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from hiretitan.actions.refs import Ref
from hiretitan.actions.spec import ActionContext, ActionError, ActionSpec, Applied, ChangeView
from hiretitan.drafts.application.sent import (
    NewContact,
    SentError,
    record_sent,
    status_after,
    undo_sent,
)
from hiretitan.drafts_wiring import SqlSentStore

RECORD = "outreach_record"


class SentDraftArgs(BaseModel):
    draft: str = Field(description="The draft's ref, like draft:<id>")
    purpose: Literal["application", "question"] | None = Field(
        None, description="For an email only: was it an application or a question?"
    )
    contact: str | None = Field(None, description="The contact it went to, like contact:<id>")
    new_contact_name: str | None = Field(
        None, max_length=120, description="Someone not yet a contact: their name"
    )
    new_contact_role: str | None = Field(None, max_length=120)
    new_contact_linkedin: str | None = Field(None, max_length=500, description="Profile link")
    add_company: bool = Field(
        False, description="Only after the person said yes: add the job's company to the list"
    )
    sent_on: date | None = Field(None, description="The day it was sent, if not today")


async def _current(ctx: ActionContext, job_id: UUID) -> Mapping[str, Any] | None:
    return await SqlSentStore(ctx.session).job_status(job_id)


async def record_sent_draft(ctx: ActionContext, args: SentDraftArgs) -> Applied | ActionError:
    store = SqlSentStore(ctx.session)
    draft = await store.draft(Ref.parse(args.draft, expect="draft").id)
    if draft is None:
        return ActionError("not_found", "That draft is not in HireTitan.")
    before = await store.job_status(draft.job_id)
    if before is None:
        return ActionError("not_found", "That job is not in HireTitan.")
    contact = Ref.parse(args.contact, expect="contact").id if args.contact else None
    try:
        done = await record_sent(
            store,
            draft.id,
            purpose=args.purpose,
            contact_id=contact,
            sent_on=args.sent_on,
            today=ctx.now.date(),
            now=ctx.now,
            recorded_by="mikasa",
            new_contact=NewContact(
                args.new_contact_name, args.new_contact_role, args.new_contact_linkedin
            )
            if args.new_contact_name
            else None,
            add_company=args.add_company,
        )
    except SentError as error:
        return ActionError(error.reason, str(error))
    record = await store.record(done.record_id)
    assert record is not None
    after = status_after(before, record.channel, record.purpose, record.sent_on)
    return Applied(
        "job",
        draft.job_id,
        before,
        after,
        f"Recorded that you sent it on {record.sent_on.isoformat()}.",
        [str(Ref("job", draft.job_id))],
        created_rows=[f"{RECORD}:{done.record_id}"],
    )


async def undo_record(ctx: ActionContext, change: ChangeView) -> None:
    for row in change.created_rows:
        if row.startswith(f"{RECORD}:"):
            await undo_sent(SqlSentStore(ctx.session), UUID(row.split(":", 1)[1]), ctx.now)


CHANGES: tuple[ActionSpec, ...] = (
    ActionSpec(
        name="record_sent_draft",
        description=(
            "Record that the person sent a draft themselves (HireTitan never sends). For an "
            "email say whether it was an application or a question."
        ),
        args=SentDraftArgs,
        kind="small",
        handler=record_sent_draft,
        undo=undo_record,
        current=_current,
        invalidate=("jobs", "pipeline", "drafts"),
        mirrors=("POST /drafts/{draft_id}/sent",),
    ),
)
