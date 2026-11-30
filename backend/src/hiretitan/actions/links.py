"""Mikasa reads a job link the person pasted (feature 004 US5, contracts/actions.md).

The same reader as "Read the link" in the Add a job dialog. The model sees only bounded,
screened fields; it then offers ``add_job`` with them, or asks for the description.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from hiretitan.actions.spec import ActionContext, ActionError, ActionSpec, ReadResult
from hiretitan.actions.text import bounded


class LinkArgs(BaseModel):
    url: str = Field(max_length=2000, description="The link as pasted")


async def read_job_link(ctx: ActionContext, args: LinkArgs) -> ReadResult | ActionError:
    if ctx.services.read_link is None:
        return ActionError("unavailable", "Links cannot be read here. Ask for the description.")
    result = await ctx.services.read_link(args.url)
    if result.job is None:
        item = {"status": result.status, "reason": result.reason, "message": result.message}
        return ReadResult(items=[item], total=1)
    job = result.job
    title, place, excerpt = (
        bounded(job.title),
        bounded(job.place, 80),
        bounded(job.description, 300),
    )
    item = {
        "status": "read",
        "url": job.url,
        "title": title.text or None,
        "place": place.text or None,
        "excerpt": excerpt.text,
        "flagged": title.flagged or excerpt.flagged or bool(job.signals),
    }
    return ReadResult(items=[item], total=1)


READS: tuple[ActionSpec, ...] = (
    ActionSpec(
        name="read_job_link",
        description="Read a pasted job link: title and place for add_job, or why it can't be read.",
        args=LinkArgs,
        kind="read",
        handler=read_job_link,
        mirrors=("POST /jobs/from-link",),
    ),
)
