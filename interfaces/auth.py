"""Web sessions and MCP bearers authenticate separate entry points."""

import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from business_logic.identity import Identity, Principal

from .limits import JsonRoute
from .schemas import Credentials, PersonalToken, Signup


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
    return principal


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
    response.set_cookie(
        state.cookie,
        raw,
        max_age=state.identity.session_ttl,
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
    state.limits.check("issue")
    async with state.identity.sessions.begin() as db:
        raw, token_id = await state.identity.issue(db, who.user_id, "mcp")
    return PersonalToken(token=raw, token_id=token_id)


@router.delete("/mcp-token/{token_id}", status_code=204)
async def revoke(token_id: UUID, request: Request, who: Principal = Depends(session)):
    if not await request.app.state.identity.revoke(who.user_id, token_id, "mcp"):
        raise HTTPException(404, "Credential not found")
