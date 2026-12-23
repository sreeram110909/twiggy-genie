"""Use the signed-in owner for every profile and address operation."""

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from business_logic.identity import Principal
from business_logic.profiles import change_preferences, save_address
from persistence.models import Address, User

from .auth import browser, session
from .limits import JsonRoute
from .schemas import (
    AddressPatch,
    NewAddress,
    ProfilePatch,
    ProfileResponse,
    SavedAddress,
)

router = APIRouter(prefix="/api", route_class=JsonRoute, dependencies=[Depends(browser)])


@router.get("/profile")
async def profile(request: Request, who: Principal = Depends(session)) -> ProfileResponse:
    async with request.app.state.identity.sessions.begin() as db:
        user = await db.get(User, who.user_id, with_for_update={"read": True})
        addresses = await db.scalars(
            select(Address)
            .where(Address.user_id == who.user_id)
            .order_by(Address.is_default.desc(), Address.id)
        )
        return ProfileResponse(
            taste=user.taste or dict(likes="", dislikes="", spice=""),
            username="Synthetic demo" if who.guest else user.login_identifier,
            diet=user.diet,
            allergens=user.allergens,
            budget=Decimal(user.budget_paise) / 100,
            profile_version=user.profile_version,
            addresses=[SavedAddress.model_validate(a) for a in addresses],
        )


@router.patch("/profile")
async def update(form: ProfilePatch, request: Request, who: Principal = Depends(session)):
    async with request.app.state.identity.sessions.begin() as db:
        user = await change_preferences(db, who.user_id, form.stored())
        return {"profile_version": user.profile_version}


@router.post("/addresses", status_code=201)
async def add(
    form: NewAddress, request: Request, who: Principal = Depends(session)
) -> SavedAddress:
    async with request.app.state.identity.sessions.begin() as db:
        address = await save_address(
            db, who.user_id, None, form.model_dump(exclude={"is_default"}), form.is_default
        )
        return SavedAddress.model_validate(address)


@router.patch("/addresses/{address_id}")
async def edit(
    address_id: UUID, form: AddressPatch, request: Request, who: Principal = Depends(session)
) -> SavedAddress:
    async with request.app.state.identity.sessions.begin() as db:
        address = await save_address(
            db,
            who.user_id,
            address_id,
            form.model_dump(exclude_unset=True, exclude={"is_default"}),
            form.is_default is True,
        )
        if not address:
            raise HTTPException(404, "Address not found")
        return SavedAddress.model_validate(address)
