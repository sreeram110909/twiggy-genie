"""Profile changes lock the owner first, so address and preference edits serialize."""

from uuid import UUID

from sqlalchemy import select, update

from persistence.models import Address, User


async def ranking_hints(sessions, owner):
    async with sessions() as db:
        return (await db.execute(select(User.taste, User.profile_version).where(User.id == owner))).one()


async def change_preferences(db, owner: UUID, values: dict) -> User:
    user = await db.get(User, owner, with_for_update=True)
    if any(getattr(user, key) != value for key, value in values.items()):
        for key, value in values.items():
            setattr(user, key, value)
        user.profile_version += 1
    return user


async def save_address(db, owner: UUID, address_id: UUID | None, values: dict, make_default: bool):
    user = await db.get(User, owner, with_for_update=True)
    if address_id is None:
        address = Address(user_id=owner, coordinate_source="saved", is_default=False, **values)
        db.add(address)
    else:
        address = await db.scalar(
            select(Address).where(Address.id == address_id, Address.user_id == owner)
        )
        if address is None:
            return None

    changed = address.is_default and any(
        key != "label" and getattr(address, key) != value for key, value in values.items()
    )
    for key, value in values.items():
        setattr(address, key, value)
    if make_default and not address.is_default:
        await db.execute(
            update(Address)
            .where(Address.user_id == owner, Address.is_default.is_(True))
            .values(is_default=False)
        )
        address.is_default = True
        changed = True
    if changed:
        user.profile_version += 1
    await db.flush()
    return address
