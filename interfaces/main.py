"""One FastAPI process and one bounded database pool for REST and MCP."""

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from business_logic.identity import Identity
from business_logic.orders import schedule
from persistence.database import runtime_pool, setting

from . import auth, chat, commerce, evaluation, profiles, web
from .limits import BodyLimit, Limits
from .mcp_server import checked_transport, create_mcp, public_origin

logger = logging.getLogger("uvicorn.error")


def create_app() -> FastAPI:
    origin = public_origin()
    engine, sessions = runtime_pool()
    identity = Identity(sessions)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            await engine.dispose()

    app = FastAPI(lifespan=lifespan, redirect_slashes=False, openapi_url=None)
    app.state.origin = origin
    app.state.secure = origin.startswith("https://")
    app.state.cookie = "__Host-twiggy_session" if app.state.secure else "twiggy_session"
    app.state.identity = identity
    app.state.limits = Limits()
    app.state.engine = engine
    app.state.preview_ttl = setting("CONFIRMATION_TTL_SECONDS", 300, 3600)
    app.state.max_quantity = setting("MAX_DISH_QUANTITY", 99, 999)
    app.state.transitions = schedule()
    mcp = create_mcp(origin, app.state)
    mcp_app = auth.BearerAuth(checked_transport(mcp), identity)

    @app.middleware("http")
    async def log_request(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable"
            if request.url.path.startswith("/assets/") and response.status_code == 200
            else "no-store"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        logger.info(
            "request=%s route=%s status=%d elapsed_ms=%.1f",
            uuid.uuid4().hex,
            getattr(request.scope.get("route"), "path", "other"),
            response.status_code,
            (time.perf_counter() - start) * 1000,
        )
        return response

    app.add_middleware(BodyLimit, limit=setting("MAX_REQUEST_BYTES", 65536, 1048576))

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        # Never reflect credentials, address values or attacker-supplied field names.
        fields = {
            "dish_id",
            "quantity",
            "operation",
            "confirmation_id",
            "max_total",
            "strict_total",
            "exclude_allergens",
            "max_eta_minutes",
            "expected_version",
            "replace_dish_id",
            "high_value_approved",
            "diet",
            "allergens",
            "city",
            "budget",
            "username",
            "password",
            "address",
            "latitude",
            "longitude",
            "label",
            "address_text",
            "is_default",
        }
        bad = sorted({part for error in exc.errors() for part in error["loc"] if part in fields})
        return JSONResponse({"detail": "Invalid or missing fields", "fields": bad}, 422)

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(psycopg.Error)
    @app.exception_handler(TimeoutError)
    async def unavailable(request, exc):
        return JSONResponse({"detail": "Service unavailable"}, 503)

    @app.get("/health")
    async def health() -> dict[str, str]:
        async with asyncio.timeout(2), sessions() as db:
            ready = await db.scalar(
                text("""
                SELECT (SELECT count(*) FROM restaurants) = 120
                   AND (SELECT count(*) FROM dishes) = 3000
                   AND to_regclass('users') IS NOT NULL
                   AND to_regclass('addresses') IS NOT NULL
                   AND to_regclass('auth_tokens') IS NOT NULL
                   AND to_regclass('carts') IS NOT NULL
                   AND to_regclass('cart_items') IS NOT NULL
                   AND to_regclass('confirmations') IS NOT NULL
                   AND to_regclass('orders') IS NOT NULL
                   AND to_regclass('order_items') IS NOT NULL
            """)
            )
        if not ready:
            return JSONResponse({"detail": "Service unavailable"}, 503)
        return {"status": "ok"}

    chat.configure(app)
    app.get("/api/session")(auth.session_info)
    app.include_router(auth.router)
    app.include_router(commerce.router)
    app.include_router(profiles.router)
    app.include_router(evaluation.router)
    app.add_route("/mcp", mcp_app)
    web.mount(app)
    return app
