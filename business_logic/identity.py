"""Passwords are slow to guess. Session and MCP credentials are random and revocable."""

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import anyio
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from persistence.database import setting
from persistence.models import Address, AuthToken, Restaurant, User


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    token_id: UUID


def digest(raw: str) -> str:
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


class Identity:
    def __init__(self, sessions):
        self.sessions = sessions
        self.session_ttl = setting("SESSION_TTL_SECONDS", 86400, 2592000)
        self.mcp_ttl = setting("MCP_TOKEN_TTL_SECONDS", 86400, 2592000)
        self.passwords = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
        self.hash_slot = anyio.CapacityLimiter(1)
        # Unknown usernames take the same password verification path.
        self.dummy = self.passwords.hash(secrets.token_urlsafe())

    async def register(self, username, password, preferences, address):
        password_hash = await anyio.to_thread.run_sync(
            self.passwords.hash, password, limiter=self.hash_slot
        )
        async with self.sessions.begin() as db:
            user_id = await db.scalar(
                insert(User)
                .values(
                    account_type="registered",
                    login_identifier=username,
                    password_hash=password_hash,
                    **preferences,
                )
                .on_conflict_do_nothing(index_elements=["login_identifier"])
                .returning(User.id)
            )
            if user_id is not None:
                db.add(
                    Address(user_id=user_id, coordinate_source="saved", is_default=True, **address)
                )
            return user_id

    async def login(self, username, password):
        async with self.sessions() as db:
            row = (
                await db.execute(
                    select(User.id, User.password_hash).where(
                        User.login_identifier == username, User.account_type == "registered"
                    )
                )
            ).one_or_none()

        # Release the read connection before waiting for Argon2 or a write.
        try:
            await anyio.to_thread.run_sync(
                self.passwords.verify,
                row.password_hash if row else self.dummy,
                password,
                limiter=self.hash_slot,
            )
        except VerifyMismatchError:
            return None
        if not row:
            return None
        async with self.sessions.begin() as db:
            raw, _ = await self.issue(db, row.id, "web")
            return raw

    async def issue(self, db, user_id: UUID, scope: str):
        raw = secrets.token_urlsafe(32)
        seconds = self.session_ttl if scope == "web" else self.mcp_ttl
        record = AuthToken(
            user_id=user_id,
            token_digest=digest(raw),
            scope=scope,
            expires_at=func.now() + timedelta(seconds=seconds),
        )
        db.add(record)
        await db.flush()
        return raw, record.id

    async def provision(self, city, preferences):
        async with self.sessions.begin() as db:
            count, latitude, longitude = (
                await db.execute(
                    select(
                        func.count(), func.avg(Restaurant.latitude), func.avg(Restaurant.longitude)
                    ).where(Restaurant.city == city)
                )
            ).one()
            if count != 20:
                return None
            user = User(account_type="evaluation", **preferences)
            db.add(user)
            await db.flush()
            db.add(
                Address(
                    user_id=user.id,
                    label="City estimate",
                    city=city,
                    latitude=latitude,
                    longitude=longitude,
                    coordinate_source="city_estimate",
                    is_default=True,
                )
            )
            raw, _ = await self.issue(db, user.id, "mcp")
            return raw

    async def resolve(self, raw: str, scope: str) -> Principal | None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw):
            return None
        async with self.sessions() as db:
            row = (
                await db.execute(
                    select(AuthToken.user_id, AuthToken.id).where(
                        AuthToken.token_digest == digest(raw),
                        AuthToken.scope == scope,
                        AuthToken.revoked_at.is_(None),
                        AuthToken.expires_at > func.clock_timestamp(),
                    )
                )
            ).one_or_none()
        return Principal(*row) if row else None

    async def revoke(self, user_id: UUID, token_id: UUID, scope: str):
        async with self.sessions.begin() as db:
            return await db.scalar(
                update(AuthToken)
                .where(
                    AuthToken.user_id == user_id,
                    AuthToken.id == token_id,
                    AuthToken.scope == scope,
                    AuthToken.revoked_at.is_(None),
                )
                .values(revoked_at=func.now())
                .returning(AuthToken.id)
            )
