"""The Phase 1 diagnostic tool and its Streamable HTTP transport."""

import os
from urllib.parse import urlsplit

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, HttpUrl, ValidationError


class PingResult(BaseModel):
    message: str


def create_mcp() -> FastMCP:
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

    mcp = FastMCP(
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

    @mcp.tool()
    def ping() -> PingResult:
        """Check the authenticated MCP connection."""
        return PingResult(message="pong")

    return mcp
