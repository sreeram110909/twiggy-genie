"""Browser routes use the same owner-scoped operations as future MCP callers."""

from typing import Annotated
from uuid import UUID
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from intelligence.resolver import tighten
from persistence import conversations

from business_logic import cart, catalogue, checkout, orders
from business_logic.identity import Principal

from .auth import browser, session
from .commerce_schemas import (
    BasketResult,
    Discovery,
    Edit,
    OrderResult,
    Placement,
    Preview,
    Search,
)
from .limits import JsonRoute

router = APIRouter(prefix="/api", route_class=JsonRoute, dependencies=[Depends(browser)])
Owner = Annotated[Principal, Depends(session)]


def check_quantity(request, quantity):
    maximum = request.app.state.max_quantity
    if quantity > maximum:
        raise HTTPException(422, "Quantity exceeds the configured limit")
    return maximum


async def discovery_limits(request, who, form):
    # Browser reads must also honour a stricter request that has not reached the cart.
    if not hasattr(request.app.state, "workflow"):
        return form.requested()
    record = await conversations.read(request.app.state.identity.sessions, who.user_id)
    memory = record.get("memory", {})
    if memory.get("unresolved_allergy"):
        raise HTTPException(409, "Clarify the allergy with Genie first")
    limits = tighten(form.model_dump(mode="json", exclude_none=True), memory.get("limits", {}))
    if "max_total" in limits:
        limits["max_total"] = Decimal(limits["max_total"])
    return Search.model_validate({k: limits[k] for k in (
        "max_total", "strict_total", "diet", "exclude_allergens", "max_eta_minutes"
    ) if k in limits and (k != "strict_total" or "max_total" in limits)}).requested()


@router.post("/restaurants/search", response_model_exclude_unset=True)
async def search(form: Search, request: Request, who: Owner) -> Discovery:
    maximum = check_quantity(request, form.quantity)
    requested = await discovery_limits(request, who, form)
    async with request.app.state.identity.sessions.begin() as db:
        return await catalogue.discover(
            db,
            who.user_id,
            requested=requested,
            filters=form.filters(),
            quantity=form.quantity,
            replace_dish_id=form.replace_dish_id,
            switch=form.switch,
            max_quantity=maximum,
        )


@router.get("/restaurants/{restaurant_id}/menu", response_model_exclude_unset=True)
async def menu(
    restaurant_id: Annotated[str, Path(pattern=r"^R[0-9]{3}$")],
    request: Request,
    who: Owner,
    eligible_only: bool = True,
    query: Annotated[str, Query(max_length=100)] = "",
    quantity: Annotated[int, Query(ge=1)] = 1,
    switch: bool = False,
) -> Discovery:
    maximum = check_quantity(request, quantity)
    requested = await discovery_limits(request, who, Search())
    async with request.app.state.identity.sessions.begin() as db:
        return await catalogue.discover(
            db,
            who.user_id,
            restaurant_id=restaurant_id,
            requested=requested,
            filters={"query": query},
            quantity=quantity,
            eligible_only=eligible_only,
            switch=switch,
            max_quantity=maximum,
        )


@router.get("/cart", response_model_exclude_unset=True)
async def view(request: Request, who: Owner) -> BasketResult:
    async with request.app.state.identity.sessions.begin() as db:
        return cart.current(await cart.load(db, who.user_id))


@router.post("/cart/items", response_model_exclude_unset=True)
async def edit(form: Edit, request: Request, who: Owner) -> BasketResult:
    maximum = check_quantity(request, form.quantity)
    async with request.app.state.identity.sessions.begin() as db:
        return await cart.edit(
            db,
            who.user_id,
            dish_id=form.dish_id,
            operation=form.operation,
            quantity=form.quantity,
            replace_dish_id=form.replace_dish_id,
            requested=form.requested(),
            expected_version=form.expected_version,
            revise_limits=form.revise_limits,
            max_quantity=maximum,
        )


@router.post("/orders/preview", response_model_exclude_unset=True)
async def preview(request: Request, who: Owner, form: Preview = Preview()) -> BasketResult:
    async with request.app.state.identity.sessions.begin() as db:
        return await checkout.preview(
            db,
            who.user_id,
            requested=form.requested(),
            revise_limits=form.revise_limits,
            expected_version=form.expected_version,
            decline_confirmation_id=form.decline_confirmation_id,
            ttl=request.app.state.preview_ttl,
            max_quantity=request.app.state.max_quantity,
        )


@router.post("/orders/place", response_model_exclude_unset=True)
async def place(form: Placement, request: Request, who: Owner) -> OrderResult:
    async with request.app.state.identity.sessions.begin() as db:
        return await checkout.place(
            db, who.user_id, **form.model_dump(), transitions=request.app.state.transitions
        )


@router.get("/orders/{order_id}", response_model_exclude_unset=True)
async def track(order_id: UUID, request: Request, who: Owner) -> OrderResult:
    async with request.app.state.identity.sessions.begin() as db:
        return await orders.inspect_order(db, who.user_id, order_id=order_id)


@router.post("/orders/{order_id}/cancel", response_model_exclude_unset=True)
async def cancel(order_id: UUID, request: Request, who: Owner) -> OrderResult:
    async with request.app.state.identity.sessions.begin() as db:
        return await orders.inspect_order(db, who.user_id, order_id=order_id, cancel=True)


@router.get("/orders")
async def history(request: Request, who: Owner, offset: int = Query(0, ge=0, le=1000000)):
    async with request.app.state.identity.sessions() as db:
        return await orders.history(db, who.user_id, offset, 12)


@router.get("/orders/{order_id}/events")
async def events(order_id: UUID, request: Request, who: Owner):
    import asyncio
    import json

    from fastapi.responses import StreamingResponse

    state = request.app.state
    state.limits.check("tracking", who.user_id)
    identity = state.identity

    async def read():
        async with identity.sessions() as db:
            return await orders.progress(db, identity, who, order_id)

    initial = await read()
    if not initial:
        raise HTTPException(404, "Order unavailable")

    async def stream():
        previous = None
        current = initial
        for step in range(100):
            if not current:
                return
            if previous != current:
                data = json.dumps(dict(type="order_changed", order=dict(
                    order_id=str(order_id), order_status=current,
                    can_cancel=current in ("PLACED", "ACCEPTED")
                )))
                yield f"event: order_changed\ndata: {data}\n\n"
                previous = current
            elif step % 5 == 0:
                yield ": active\n\n"
            if current in ("CANCELLED", "DELIVERED"):
                return
            await asyncio.sleep(3)
            current = await read()

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})
