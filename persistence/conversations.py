"""Short transactions only. The claimed revision fences a late worker after a crash."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from persistence.models import Conversation


class Conflict(Exception):
    pass


def snapshot(row):
    return dict(
        state=row.state,
        revision=row.revision,
        memory=row.context,
        confirmation=row.pending_confirmation_id,
        messages=row.recent_messages,
    )


async def read(sessions, owner):
    async with sessions() as db:
        row = await db.scalar(select(Conversation).where(Conversation.user_id == owner))
        return snapshot(row) if row else {}


async def claim(sessions, owner, event: UUID, revision: int):
    async with sessions.begin() as db:
        await db.execute(
            insert(Conversation)
            .values(user_id=owner, state="IDLE", context={}, revision=0, recent_messages=[])
            .on_conflict_do_nothing(index_elements=["user_id"])
        )
        row = await db.scalar(
            select(Conversation).where(Conversation.user_id == owner).with_for_update()
        )
        now = await db.scalar(select(func.clock_timestamp()))
        events = row.context.get("events", [])
        if str(event) in events:
            raise Conflict("duplicate_event")
        if revision != row.revision:
            raise Conflict("stale_revision")
        if row.context.get("active") and (now - row.updated_at).total_seconds() < 65:
            raise Conflict("turn_in_progress")
        row.revision += 1
        row.context = {**row.context, "active": str(event), "events": (events + [str(event)])[-32:]}
        row.updated_at = now
        return snapshot(row)


async def save(sessions, owner, event, record, *, finish=False):
    async with sessions.begin() as db:
        row = await db.scalar(
            select(Conversation).where(Conversation.user_id == owner).with_for_update()
        )
        if row.revision != record["revision"] or row.context.get("active") != str(event):
            raise Conflict("stale_revision")
        row.context = {**record["memory"], "active": None if finish else str(event)}
        row.state = record["state"]
        row.recent_messages = record["messages"]
        row.pending_confirmation_id = (
            UUID(record["confirmation"]) if record["confirmation"] else None
        )
        row.updated_at = func.clock_timestamp()
