"""Authenticated Streamable HTTP with explicit flat contracts and safe tool errors."""

import logging
import os
from decimal import InvalidOperation
from urllib.parse import urlsplit

import psycopg
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import (
    CallToolResult,
    ClientNotification,
    ClientRequest,
    JSONRPCMessage,
    JSONRPCNotification,
    JSONRPCRequest,
    TextContent,
)
from pydantic import HttpUrl, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse

from business_logic.identity import Principal

from .limits import exact_json
from .mcp_tools import TOOLS, arguments, definitions, execute, result

logger = logging.getLogger("uvicorn.error")


def checked_transport(mcp):
    """Keep SDK validation details (including user input) off the wire."""
    transport = mcp.streamable_http_app()

    async def handle(scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST":
            try:
                message = exact_json(scope["state"].pop("mcp_body"))
                envelope = JSONRPCMessage.model_validate(message).root
                if isinstance(envelope, JSONRPCRequest):
                    ClientRequest.model_validate(message)
                    if envelope.method == "tools/call":
                        scope["state"]["arguments"] = message["params"].get("arguments", {})
                elif isinstance(envelope, JSONRPCNotification):
                    ClientNotification.model_validate(message)
            except (ValueError, InvalidOperation, RecursionError, KeyError, TypeError):
                error = {
                    "code": -32600,
                    "message": "Invalid MCP request. Check JSON-RPC and parameters.",
                }
                response = JSONResponse(
                    {"jsonrpc": "2.0", "id": None, "error": error}, status_code=400
                )
                return await response(scope, receive, send)
        await transport(scope, receive, send)

    return handle


class CommerceMCP(FastMCP):
    """Use the SDK's list/call hooks to avoid argument coercion and nested form wrappers."""

    async def list_tools(self):
        return self.contracts

    async def call_tool(self, name, arguments_from_sdk):
        if name not in TOOLS:
            return CallToolResult(
                isError=True,
                structuredContent={"status": "unknown_tool"},
                content=[TextContent(type="text", text="Unknown tool. Use tools/list.")],
            )
        request = self.get_context().request_context.request
        principal = getattr(request.state, "principal", None)
        if not isinstance(principal, Principal):
            return result(name, {"status": "unauthorized", "message": "Authentication required."})
        try:
            # Use the original Decimal values instead of the SDK's rounded floats.
            form = arguments(name, request.state.arguments, self.state.max_quantity)
        except (ValueError, InvalidOperation, RecursionError, KeyError, TypeError):
            return result(
                name,
                {
                    "status": "invalid_arguments",
                    "message": "Check the required fields, types and limits in tools/list. Omit unused fields.",
                },
            )
        try:
            async with self.state.identity.sessions.begin() as db:
                payload = await execute(db, principal.user_id, self.state, name, form)
                return result(name, payload)
        except (SQLAlchemyError, psycopg.Error, TimeoutError):
            return result(
                name,
                {
                    "status": "service_unavailable",
                    "message": "Service unavailable. Check current state before retrying.",
                },
            )
        except Exception as error:
            # SDK fallback errors may echo arbitrary exception text.
            logger.error("MCP tool=%s failed type=%s", name, type(error).__name__)
            return result(
                name, {"status": "internal_error", "message": "Unable to process this request."}
            )


def public_origin() -> str:
    # Trust deployment configuration, never a hostname supplied by the caller.
    origin = os.getenv("PUBLIC_ORIGIN", os.getenv("RENDER_EXTERNAL_URL", ""))
    try:
        url = HttpUrl(origin)
    except ValidationError:
        raise RuntimeError("Set PUBLIC_ORIGIN to a valid HTTP(S) origin") from None
    host = urlsplit(origin).netloc
    local = url.host in {"127.0.0.1", "localhost"}
    if (
        "@" in host
        or origin != f"{url.scheme}://{host}"
        or origin != str(url).removesuffix("/")
        or (url.scheme != "https" and not local)
    ):
        raise RuntimeError("PUBLIC_ORIGIN must be a bare HTTPS origin or local HTTP")

    return origin


def create_mcp(origin: str, state) -> FastMCP:
    host = urlsplit(origin).netloc
    mcp = CommerceMCP(
        "Twiggy Genie",
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        log_level="ERROR",  # SDK warnings can include untrusted header values.
        transport_security=TransportSecuritySettings(
            allowed_hosts=[host],
            allowed_origins=[origin],
        ),
    )

    mcp.state = state
    mcp.contracts = definitions(state.max_quantity)
    return mcp
