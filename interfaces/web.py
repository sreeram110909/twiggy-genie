"""The browser shell is served only for known navigation paths."""

from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[1] / "presentation" / "dist"


def mount(app):
    if not (DIST / "index.html").is_file():
        return

    async def index():
        return FileResponse(DIST / "index.html", headers={
            "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'",
            "Referrer-Policy": "no-referrer",
        })

    for path in (
        "/", "/try", "/login", "/signup", "/genie", "/explore", "/orders",
        "/orders/{order_id:uuid}", "/profile", "/profile/connections",
        "/restaurants/{restaurant_id}", "/restaurants/{restaurant_id}/dishes/{dish_id}",
    ):
        app.add_api_route(path, index, methods=["GET"], include_in_schema=False)
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
