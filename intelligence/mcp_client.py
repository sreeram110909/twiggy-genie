"""All Genie commerce traffic crosses the authenticated Streamable HTTP route."""

import asyncio
from contextlib import asynccontextmanager
from decimal import Decimal

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

NAMES = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
WRITES = {"add_to_cart", "preview_order", "place_order", "cancel_order"}


def amount(value):
    # MCP's SDK takes JSON numbers. Check the serialized decimal before dispatch.
    decimal = Decimal(value)
    if decimal == int(decimal):
        return int(decimal)
    wire = float(decimal)
    if Decimal(str(wire)) != decimal:
        raise ValueError("Amount would lose precision")
    return wire


@asynccontextmanager
async def connect(origin, token, transport=None):
    async with httpx.AsyncClient(
        base_url=origin,
        transport=transport,
        timeout=10,
        follow_redirects=False,
        headers={"Authorization": "Bearer " + token},
    ) as http:
        async with streamable_http_client(origin + "/mcp", http_client=http) as streams:
            async with ClientSession(*streams[:2]) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                if len(tools) != 8 or {t.name for t in tools} != NAMES:
                    raise RuntimeError("Unexpected MCP contract")

                async def call(name, arguments):
                    if name not in NAMES:
                        raise ValueError("Unknown operation")
                    args = dict(arguments)
                    for key in ("max_price", "max_total"):
                        if key in args:
                            args[key] = amount(args[key])
                    async with asyncio.timeout(10):
                        result = await session.call_tool(name, args)
                    data = result.structuredContent
                    if not data or not isinstance(data.get("status"), str):
                        raise RuntimeError("Invalid result")
                    if result.isError and data["status"] in (
                        "internal_error",
                        "service_unavailable",
                        "unauthorized",
                        "ok",
                        "order_placed",
                        "previewed",
                        "cancelled",
                    ):
                        raise RuntimeError("Unverified outcome")
                    return data

                yield call


@asynccontextmanager
async def delegated(app, who):
    identity = app.state.identity
    async with identity.genie_credential(who) as token:
        async with connect(app.state.origin, token, httpx.ASGITransport(app=app)) as call:

            async def checked(name, args):
                if name in WRITES and not await identity.web_active(who):
                    raise PermissionError("Session ended")
                return await call(name, args)

            yield checked
