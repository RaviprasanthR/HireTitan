"""Storage for connection requests (005 data-model.md). Nothing here commits."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from hiretitan.connections.domain.status import RequestDates, change_status, first_reminder
from hiretitan.connections.infra.models import ConnectionRequestRow

OPEN = ("pending", "accepted")


class ConnectionRequestsRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def open_for(self, job_id: UUID, contact_id: UUID) -> ConnectionRequestRow | None:
        return await self._session.scalar(
            select(ConnectionRequestRow).where(
                ConnectionRequestRow.job_id == job_id,
                ConnectionRequestRow.contact_id == contact_id,
                ConnectionRequestRow.status.in_(OPEN),
            )
        )

    async def for_record(self, record_id: UUID) -> ConnectionRequestRow | None:
        return await self._session.scalar(
            select(ConnectionRequestRow).where(ConnectionRequestRow.outreach_record_id == record_id)
        )

    async def for_job(self, job_id: UUID) -> list[ConnectionRequestRow]:
        rows = await self._session.scalars(
            select(ConnectionRequestRow)
            .where(ConnectionRequestRow.job_id == job_id)
            .order_by(ConnectionRequestRow.sent_on.desc(), ConnectionRequestRow.created_at.desc())
        )
        return list(rows)

    async def add_for_record(
        self,
        *,
        record_id: UUID,
        job_id: UUID,
        contact_id: UUID | None,
        contact_name: str,
        sent_on: date,
    ) -> ConnectionRequestRow | None:
        """The Pending request for a recorded connection request (FR-003); none when one is
        already open for that contact and job (US1 AS6: a marked note never makes a second)."""
        if contact_id is not None and await self.open_for(job_id, contact_id) is not None:
            return None
        row = ConnectionRequestRow(
            job_id=job_id,
            contact_id=contact_id,
            contact_name=contact_name[:200],
            outreach_record_id=record_id,
            sent_on=sent_on,
            status="pending",
            remind_on=first_reminder(sent_on),
        )
        self._session.add(row)
        await self._session.flush()
        return row

    async def message_accepted(
        self, job_id: UUID, contact_id: UUID, sent_on: date, undo_until: datetime
    ) -> None:
        """A LinkedIn message the person sent: the open Accepted request for that contact and job
        becomes Messaged (FR-008). Anything else is left alone."""
        row = await self._session.scalar(
            select(ConnectionRequestRow)
            .where(
                ConnectionRequestRow.job_id == job_id,
                ConnectionRequestRow.contact_id == contact_id,
                ConnectionRequestRow.status == "accepted",
            )
            .with_for_update()
        )
        if row is None:
            return
        change = change_status(
            RequestDates(row.status, row.accepted_on, row.messaged_on, row.closed_on),
            "messaged",
            sent_on,
        )
        row.status = change.status
        row.messaged_on = change.on
        row.previous = dict(change.previous)
        row.undo_until = undo_until
        await self._session.flush()

    async def unmessage(self, job_id: UUID, contact_id: UUID, undo_until: datetime) -> None:
        """Undo of that message: back to Accepted. Only the message that made the change undoes
        it (its Undo time is the one kept on the request); a later message changed nothing."""
        row = await self._session.scalar(
            select(ConnectionRequestRow)
            .where(
                ConnectionRequestRow.job_id == job_id,
                ConnectionRequestRow.contact_id == contact_id,
                ConnectionRequestRow.status == "messaged",
                ConnectionRequestRow.undo_until == undo_until,
            )
            .with_for_update()
        )
        if row is not None:
            self.restore_previous(row)
            await self._session.flush()

    @staticmethod
    def restore_previous(row: ConnectionRequestRow) -> None:
        """Put a request back as it was before its last change (R4)."""
        before = dict(row.previous)
        row.status = before.get("status") or "pending"
        for field in ("accepted_on", "messaged_on", "closed_on"):
            value = before.get(field)
            setattr(row, field, date.fromisoformat(value) if value else None)
        row.previous = {}
        row.undo_until = None
        row.acceptance_id = None

    async def remove_for_record(self, record_id: UUID) -> ConnectionRequestRow | None:
        row = await self.for_record(record_id)
        if row is not None:
            await self._session.execute(
                delete(ConnectionRequestRow).where(ConnectionRequestRow.id == row.id)
            )
            await self._session.flush()
        return row
