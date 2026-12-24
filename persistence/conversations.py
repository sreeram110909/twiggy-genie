"""Short transactions only. The claimed revision fences a late worker after a crash."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from persistence.models import Cart, Conversation, User

CLAIM_SECONDS = 65


class Conflict(Exception):
    pass


async def snapshot(db, row):
    context = row.context
    state = row.state
    messages = row.recent_messages
    # Never present an old quote as eligible under a newly saved profile.
    if context.get("options") and state == "AWAITING_SELECTION":
        version = await db.scalar(select(User.profile_version).where(User.id == row.user_id))
        if (context.get("proposal") or {}).get("profile_version") != version:
            context = dict(context, options=[], decision=None, proposal=None, question=None)
            state = "IDLE"
            # A dismissed search must not cap the next order after a profile edit.
            # Keep the safety exclusions and any restrictions on an existing cart.
            restaurant = await db.scalar(select(Cart.restaurant_id).where(
                Cart.user_id == row.user_id, Cart.status == "ACTIVE"
            ))
            if restaurant is None:
                limits = {k: v for k, v in context.get("limits", {}).items()
                          if k not in {"max_total", "strict_total", "max_eta_minutes"}}
                context.update(limits=limits, filters={}, last_search=None)
            if messages and messages[-1].get("role") == "assistant":
                messages = [*messages[:-1], dict(messages[-1], text=(
                    "Your profile changed. Search again for choices that fit your saved preferences."
                ))]
    return dict(
        state=state,
        revision=row.revision,
        memory=context,
        confirmation=row.pending_confirmation_id,
        messages=messages,
    )


async def read(sessions, owner):
    async with sessions() as db:
        row = await db.scalar(select(Conversation).where(Conversation.user_id == owner))
        if not row:
            return {}
        record = await snapshot(db, row)
        if row.context.get("active"):
            age = (await db.scalar(select(func.clock_timestamp()))) - row.updated_at
            if age.total_seconds() >= CLAIM_SECONDS:
                record["memory"] = dict(record["memory"], active=None)
        return record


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
        if row.context.get("active") and (now - row.updated_at).total_seconds() < CLAIM_SECONDS:
            raise Conflict("turn_in_progress")
        row.revision += 1
        row.context = {**row.context, "active": str(event), "events": (events + [str(event)])[-32:]}
        row.updated_at = now
        return await snapshot(db, row)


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
