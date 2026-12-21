"""Serve the public health check and the protected MCP endpoint."""

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from .auth import BearerAuth
from .mcp_server import create_mcp

logger = logging.getLogger("uvicorn.error")


def create_app() -> FastAPI:
    mcp = create_mcp()
    # Construct the SDK app first. This creates the session manager.
    mcp_app = BearerAuth(mcp.streamable_http_app())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with mcp.session_manager.run():
            yield

    app = FastAPI(lifespan=lifespan, redirect_slashes=False, openapi_url=None)

    @app.middleware("http")
    async def log_request(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        path = request.scope["path"]
        logger.info(
            "request=%s route=%s status=%d elapsed_ms=%.1f "
            "forwarded_https=%s app_https=%s",
            uuid.uuid4().hex,
            path if path in {"/health", "/mcp"} else "other",
            response.status_code,
            (time.perf_counter() - start) * 1000,
            request.headers.getlist("x-forwarded-proto") == ["https"],
            request.scope["scheme"] == "https",
        )
        return response

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    # Pass the exact path unchanged to the SDK's own /mcp route.
    app.add_route("/mcp", mcp_app)
    return app
