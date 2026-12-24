"""Authenticated POST SSE stream. A GET only reloads verified state."""

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from uuid import uuid4

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from business_logic.checkout import receipt_state
from business_logic.identity import Principal
from business_logic.inference import Budget
from intelligence.mcp_client import delegated
from intelligence.responses import public
from intelligence.schemas import Thread
from persistence import conversations
from persistence.database import setting

from .auth import browser, inference_enabled, session
from .chat_schemas import ChatEvent
from .limits import JsonRoute

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api", route_class=JsonRoute, dependencies=[Depends(browser)])


def configure(app):
    if os.getenv("GENIE_ENABLED") != "1":
        return
    if any(
        os.getenv(name, "").lower() in ("1", "true")
        for name in (
            "LANGCHAIN_TRACING",
            "LANGCHAIN_TRACING_V2",
            "LANGSMITH_TRACING",
            "LANGSMITH_TRACING_V2",
        )
    ):
        raise RuntimeError("Turn off prompt tracing")
    from intelligence.graph import workflow
    from intelligence.providers import Providers

    app.state.workflow = workflow()
    app.state.providers = Providers()
    if os.getenv("GENIE_GEMINI_ENABLED") != "1":
        app.state.providers.order = ("groq",)
    app.state.turn_timeout = setting("GENIE_TURN_TIMEOUT_SECONDS", 30, 50)
    app.include_router(router)


def frame(event):
    return (
        "event: "
        + event["type"]
        + "\ndata: "
        + json.dumps(event, ensure_ascii=False, separators=(",", ":"))
        + "\n\n"
    )


@router.get("/chat")
async def resume(request: Request, who: Principal = Depends(session)):
    app = request.app
    thread = Thread.model_validate(
        await conversations.read(app.state.identity.sessions, who.user_id)
    )
    matched = None
    validity = None
    if thread.confirmation:
        async with app.state.identity.sessions() as db:
            validity, matched = await receipt_state(
                db, who.user_id, thread.confirmation, thread.state == "AWAITING_HIGH_VALUE_APPROVAL"
            )
    order_id = matched or (None if thread.memory.operation else thread.memory.order_id)
    try:
        async with delegated(app, who) as call:
            cart = (await call("view_cart", {}))["cart"]
            order = (
                await call("track_order", {"order_id": str(order_id)})
                if order_id
                else None
            )
    except Exception:
        raise HTTPException(503, "Unable to refresh. No operation was repeated.") from None
    view = public(thread)
    if view["preview"] and (
        validity != "current"
        or cart != view["preview"]["cart"]
        or view["recovery_required"]
        or datetime.fromisoformat(view["preview"]["expires_at"]) <= datetime.now(timezone.utc)
    ):
        view.update(
            preview=None, decision_id=view["decision_id"] if view["recovery_required"] else None
        )
    from intelligence.resolver import tighten
    effective_limits = tighten(cart["limits"], thread.memory.limits)
    return dict(conversation=view, cart=cart, order=order, effective_limits=effective_limits,
                receipt_status=validity, matched_order_id=matched)


@router.post("/chat")
async def chat(event: ChatEvent, request: Request, who: Principal = Depends(session)):
    app = request.app
    app.state.limits.check("chat")
    app.state.limits.check("chat_user", who.user_id)
    provider = None
    if inference_enabled(who) and (who.guest or event.ai_consent):
        budget = Budget(app.state.identity.sessions, who.user_id, who.token_id,
                        event.event_id, registered=not who.guest)
        provider = app.state.providers.for_event(budget)
    try:
        stream = await prepare_turn(app, who, event, delegated(app, who), provider)
    except conversations.Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )


async def prepare_turn(app, who, event, connection, provider):
    """Claim before streaming so stale requests still get HTTP 409."""
    from business_logic.orders import usual
    from business_logic.profiles import profile_version
    from intelligence.graph import Turn

    sessions = app.state.identity.sessions
    record = await conversations.claim(
        sessions, who.user_id, event.event_id, event.expected_revision
    )
    thread = Thread.model_validate(record)

    # A deliberate status check can resolve a lost placement response without
    # submitting place_order again. Ordinary retries retain the original contract.
    if (event.message == "track" and thread.memory.operation
            and thread.memory.operation.name == "place_order" and thread.confirmation):
        async with sessions() as db:
            _, matched = await receipt_state(db, who.user_id, thread.confirmation, False)
        if matched:
            memory = thread.memory
            memory.operation = memory.receipt = memory.decision = memory.last_dish = None
            memory.limits, memory.filters, memory.version = {}, {}, 0
            thread.state, thread.confirmation, memory.order_id = "ORDER_PLACED", None, matched

    async def persist(thread, finish):
        await conversations.save(
            sessions, who.user_id, event.event_id, thread.model_dump(mode="json"), finish=finish
        )

    async def stream():
        yield frame(dict(type="turn_started", revision=thread.revision))
        try:
            async with asyncio.timeout(app.state.turn_timeout), connection as call:
                turn = Turn(thread, event, provider, call, persist,
                            read_usual=lambda: usual(sessions, who.user_id),
                            read_profile_version=lambda: profile_version(sessions, who.user_id))
                async for update in app.state.workflow.astream(
                    {"turn": turn},
                    config={"recursion_limit": 20},
                    stream_mode="custom",
                    version="v1",
                ):
                    yield frame(update)
        except Exception as exc:
            log.warning("Chat interrupted type=%s", type(exc).__name__)
            # Never turn an interrupted purchase into a new one on reconnect.
            with anyio.move_on_after(4, shield=True):
                try:
                    saved = Thread.model_validate(await conversations.read(sessions, who.user_id))
                    if saved.memory.operation:
                        saved.memory.decision = uuid4()
                    await persist(saved, True)
                except Exception:
                    log.warning("Recovery pending")
            yield frame(
                dict(
                    type="recoverable_error",
                    message="Refresh the conversation to check what completed. No automatic purchase retry.",
                )
            )

    return stream()
