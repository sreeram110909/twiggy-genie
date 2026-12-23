"""Reserve a provider attempt in PostgreSQL immediately before HTTP dispatch."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select, update

from persistence.database import setting
from persistence.models import AuthToken
from persistence.models import InferenceUsage as Usage


@dataclass
class Budget:
    sessions: object
    user_id: UUID
    token_id: UUID
    event_id: UUID
    scope: str = "web"
    registered: bool = False

    async def reserve(self, provider):
        async with self.sessions.begin() as db:
            # Serialize the small count + insert, never hold this lock over the network.
            await db.execute(select(func.pg_advisory_xact_lock(51002)))
            now = await db.scalar(select(func.clock_timestamp()))
            active = await db.scalar(
                select(AuthToken.id).where(
                    AuthToken.user_id == self.user_id,
                    AuthToken.id == self.token_id,
                    AuthToken.scope == self.scope,
                    AuthToken.revoked_at.is_(None),
                    AuthToken.expires_at > now,
                )
            )
            if not active:
                return "session"
            day = now - timedelta(days=1)
            minute = now - timedelta(minutes=1)
            owner = Usage.user_id == self.user_id
            current = Usage.event_id == self.event_id
            if await db.scalar(select(Usage.id).where(owner, current, Usage.provider == provider)):
                return "duplicate"
            # A fallback for this event consumes a provider slot but no additional turn.
            daily, recent = (
                await db.execute(
                    select(
                        func.count(Usage.event_id.distinct()),
                        func.count(Usage.event_id.distinct()).filter(Usage.started_at > minute),
                    ).where(owner, ~current, Usage.started_at > day)
                )
            ).one()
            if daily >= setting("GENIE_USER_RPD", 4) or recent >= setting("GENIE_USER_RPM", 2):
                return "user_quota"
            daily, recent, tokens, token_day = (
                await db.execute(
                    select(
                        func.count(),
                        func.count().filter(Usage.started_at > minute),
                        func.sum(
                            func.coalesce(Usage.input_tokens + Usage.output_tokens, 3200)
                        ).filter(Usage.started_at > minute),
                        func.sum(func.coalesce(Usage.input_tokens + Usage.output_tokens, 3200)),
                    ).where(Usage.provider == provider, Usage.started_at > day)
                )
            ).one()
            groq = provider == "groq"
            prefix = "GENIE_" + provider.upper()
            cap = setting(prefix + "_RPD", 70 if groq else 14)
            if self.registered and groq:
                # Count every owner under the existing transaction lock.
                cap -= max(22, setting("GENIE_JUDGE_RESERVE", 22))
            if (
                daily >= cap
                or recent >= setting(prefix + "_RPM", 6 if groq else 3)
                or (
                    groq
                    and (
                        (tokens or 0) + 3200 > setting("GENIE_GROQ_TPM", 7500)
                        or (token_day or 0) + 3200 > setting("GENIE_GROQ_TPD", 180000)
                    )
                )
            ):
                return "provider_quota"
            db.add(
                Usage(
                    user_id=self.user_id,
                    event_id=self.event_id,
                    provider=provider,
                    outcome="reserved",
                )
            )
        return None

    async def finish(self, stat):
        async with self.sessions.begin() as db:
            await db.execute(
                update(Usage)
                .where(
                    Usage.user_id == self.user_id,
                    Usage.event_id == self.event_id,
                    Usage.provider == stat["provider"],
                    Usage.outcome == "reserved",
                )
                .values(
                    outcome=stat["result"],
                    input_tokens=stat.get("input"),
                    output_tokens=stat.get("output"),
                    duration_ms=stat["ms"],
                )
            )


async def allowance(db, owner, now):
    """Distinct turns count once, even if a fallback was dispatched later."""
    turns = list(await db.scalars(
        select(func.max(Usage.started_at)).where(
            Usage.user_id == owner, Usage.started_at > now - timedelta(days=1)
        ).group_by(Usage.event_id).order_by(func.max(Usage.started_at).desc())
    ))
    day = setting("GENIE_USER_RPD", 4)
    minute = setting("GENIE_USER_RPM", 2)
    until = now
    if len(turns) >= day:
        until = turns[day - 1] + timedelta(days=1)
    if len(turns) >= minute:
        until = max(until, turns[minute - 1] + timedelta(minutes=1))
    return max(0, day - len(turns)), until if until > now else None
