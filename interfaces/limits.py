"""Small, per-process limits for the single web worker."""

import asyncio
import json
import time
from collections import Counter
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from persistence.database import setting


class Limits:
    def __init__(self):
        self.caps = {
            "demo": setting("GENIE_DEMOS_PER_MINUTE", 3),
            "chat_user": setting("GENIE_USER_CHAT_PER_MINUTE", 20),
            "chat": setting("GENIE_CHAT_PER_MINUTE", 30),
            "tracking": setting("TRACKING_PER_MINUTE", 12),
            "login": setting("LOGIN_PER_MINUTE", 60),
            "account": setting("ACCOUNT_LOGIN_PER_MINUTE", 8),
            "signup": setting("SIGNUP_PER_MINUTE", 20),
            "issue": setting("ISSUE_PER_MINUTE", 60),
            "eval": setting("EVAL_PER_MINUTE", 180),
        }
        self.until = 0
        self.counts = Counter()

    def check(self, action, account=None):
        now = time.monotonic()
        if now >= self.until:
            self.until = now + 60
            self.counts.clear()
        # The global login cap also bounds the number of account counters.
        key = (action, account)
        if self.counts[key] >= self.caps[action]:
            raise HTTPException(
                429, "Please retry later", headers={"Retry-After": str(int(self.until - now) + 1)}
            )
        self.counts[key] += 1


class BodyLimit:
    def __init__(self, app: ASGIApp, limit: int):
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope, receive)
        data = bytearray()
        try:
            async with asyncio.timeout(10):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > self.limit:
                        return await JSONResponse({"detail": "Request too large"}, 413)(
                            scope, receive, send
                        )
                    data.extend(chunk)
        except ClientDisconnect:
            return
        except TimeoutError:
            return await JSONResponse({"detail": "Request timeout"}, 408)(scope, receive, send)

        body = bytes(data)
        if scope["path"] == "/mcp":
            # Reuse the same bounded bytes after authentication, before SDK validation.
            scope.setdefault("state", {})["mcp_body"] = body
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def exact_json(body):
    return json.loads(
        body, parse_float=Decimal, parse_constant=Decimal, object_pairs_hook=unique_fields
    )


class ExactRequest(Request):
    async def json(self):
        # Keep the original decimal digits even at the upper bigint boundary.
        try:
            return exact_json(await self.body())
        except (ValueError, RecursionError, InvalidOperation):
            raise HTTPException(400, "Invalid JSON") from None


class JsonRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            return await handler(ExactRequest(request.scope, request.receive))

        return handle
