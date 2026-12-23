"""Web sessions and MCP bearers authenticate separate entry points."""

import os
import hashlib
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import StrictBool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from business_logic.identity import Identity, Principal

from .limits import JsonRoute
from .schemas import City, Credentials, Input, Latitude, Longitude, PersonalToken, Preferences, Signup


class BearerAuth:
    def __init__(self, app: ASGIApp, identity: Identity):
        self.app = app
        self.identity = identity

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = Headers(scope=scope)
        values = headers.getlist("authorization")
        match = (
            re.fullmatch(r"(?i:Bearer) +([A-Za-z0-9_-]{43})", values[0])
            if len(values) == 1
            else None
        )
        principal = await self.identity.resolve(match[1], "mcp") if match else None
        origins = headers.getlist("origin")
        if not principal:
            response = JSONResponse(
                {"detail": "Unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
            )
        elif len(origins) > 1 or "" in origins:
            response = JSONResponse({"detail": "Invalid Origin"}, status_code=403)
        else:
            scope.setdefault("state", {})["principal"] = principal
            return await self.app(scope, receive, send)
        await response(scope, receive, send)


async def browser(request: Request):
    if request.method != "GET" and (
        request.headers.getlist("origin") != [request.app.state.origin]
        or request.headers.getlist("x-twiggy-csrf") != ["1"]
    ):
        raise HTTPException(403, "Invalid request origin or CSRF header")


async def session(request: Request) -> Principal:
    state = request.app.state
    principal = await state.identity.resolve(request.cookies.get(state.cookie, ""), "web")
    if not principal:
        raise HTTPException(401, "Unauthorized")
    marker = request.headers.get("x-twiggy-session")
    if marker and marker != session_marker(principal):
        raise HTTPException(401, "Session changed")
    return principal


def session_marker(who):
    return hashlib.sha256(who.token_id.bytes).hexdigest()[:24]


router = APIRouter(prefix="/api/auth", route_class=JsonRoute, dependencies=[Depends(browser)])


@router.post("/signup", status_code=201)
async def signup(form: Signup, request: Request):
    state = request.app.state
    state.limits.check("signup")
    user_id = await state.identity.register(
        form.username, form.password.get_secret_value(), form.stored(), form.address.model_dump()
    )
    if user_id is None:
        raise HTTPException(409, "Username unavailable")
    return {"status": "created"}


@router.post("/login", status_code=204)
async def login(form: Credentials, request: Request, response: Response):
    state = request.app.state
    state.limits.check("login")
    state.limits.check("account", form.username)
    raw = await state.identity.login(form.username, form.password.get_secret_value())
    if not raw:
        raise HTTPException(401, "Invalid credentials")
    set_session(response, state, raw, state.identity.session_ttl)


class DemoSetup(Preferences):
    city: City
    latitude: Latitude
    longitude: Longitude


class Consent(Input):
    eligible_adult_in_india: StrictBool
    synthetic_only: StrictBool
    accept_provider_processing: StrictBool
    setup: DemoSetup | None = None


@router.post("/demo", status_code=204)
async def demo(form: Consent, request: Request, response: Response):
    state = request.app.state
    state.limits.check("demo")
    if not (form.eligible_adult_in_india and form.synthetic_only and form.accept_provider_processing):
        raise HTTPException(403, "Adult eligibility and synthetic demo consent required")
    if (
        not hasattr(state, "providers")
        or os.getenv("GENIE_TRY_ENABLED", "1") != "1"
        or not any(os.getenv(k.upper() + "_API_KEY", "").strip() for k in state.providers.order)
    ):
        raise HTTPException(503, "Demo unavailable")
    if await state.identity.resolve(request.cookies.get(state.cookie, ""), "web"):
        raise HTTPException(409, "Sign out before starting a fresh demo")
    # Preserve the three-flag contract for existing non-browser clients.
    setup = form.setup
    raw = await state.identity.start_demo(
        setup.stored() if setup else dict(diet="veg", allergens=["peanut"], budget_paise=50000),
        setup.model_dump(include={"city", "latitude", "longitude"}) if setup else
        dict(city="Bengaluru", latitude="12.975", longitude="77.558"),
    )
    if not raw:
        raise HTTPException(429, "Demo capacity reached")
    set_session(response, state, raw, state.identity.demo_ttl)


def set_session(response, state, raw, ttl):
    response.set_cookie(
        state.cookie,
        raw,
        max_age=ttl,
        secure=state.secure,
        httponly=True,
        samesite="strict",
    )


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, who: Principal = Depends(session)):
    state = request.app.state
    await state.identity.revoke(who.user_id, who.token_id, "web")
    response.delete_cookie(state.cookie, secure=state.secure, httponly=True, samesite="strict")


@router.post("/mcp-token", status_code=201)
async def issue(request: Request, who: Principal = Depends(session)) -> PersonalToken:
    state = request.app.state
    if who.guest:
        raise HTTPException(403, "Personal tokens require a registered account")
    state.limits.check("issue")
    async with state.identity.sessions.begin() as db:
        raw, token_id = await state.identity.issue(db, who.user_id, "mcp")
    return PersonalToken(token=raw, token_id=token_id)


@router.delete("/mcp-token/{token_id}", status_code=204)
async def revoke(token_id: UUID, request: Request, who: Principal = Depends(session)):
    if not await request.app.state.identity.revoke(who.user_id, token_id, "mcp"):
        raise HTTPException(404, "Credential not found")


def inference_enabled(who):
    import os

    if who.guest:
        return who.demo and os.getenv("GENIE_TRY_ENABLED", "1") == "1"
    return os.getenv("GENIE_REGISTERED_ENABLED", "1") == "1"


async def session_info(request: Request, who: Principal = Depends(session)):
    """Owner-only hints. Only the dispatch ledger can actually reserve capacity."""
    import os

    from sqlalchemy import func, select

    from business_logic.inference import allowance

    state = request.app.state
    providers = getattr(state, "providers", None)
    enabled = inference_enabled(who)
    configured = providers and any(
        os.getenv(k.upper() + "_API_KEY", "").strip() for k in providers.order
    )
    async with state.identity.sessions() as db:
        expires = await db.scalar(state.identity.web_expiry(who))
        now = await db.scalar(select(func.clock_timestamp()))
        if not expires or now >= expires:
            raise HTTPException(401, "Session ended")
        remaining, eligible = await allowance(db, who.user_id, now) if enabled else (0, None)
    status = "restricted"
    if enabled:
        status = "available"
        if not configured:
            status = "unavailable"
        elif not remaining:
            status = "exhausted"
        elif eligible:
            status = "limited"
    return dict(
        account_kind="demo" if who.guest else "registered",
        session_marker=session_marker(who),
        server_time=now, expires_at=expires, chat_available=providers is not None,
        live_inference_allowed=bool(enabled and configured),
        remaining_inference_turns=remaining, next_eligible_at=eligible,
        inference_status=status, can_manage_mcp_tokens=not who.guest,
    )
