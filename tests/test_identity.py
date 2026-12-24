"""Registered users, browser security, personal tokens and concurrent edits."""

import asyncio
import secrets
import time

import httpx
import pytest
from sqlalchemy import func, select, update

from business_logic.identity import digest
from interfaces.main import create_app
from persistence.models import DIETS, AuthToken, User

pytestmark = pytest.mark.anyio
AUTH = "/api/auth/"
TOKEN = AUTH + "mcp-token"
EVAL = "/api/eval/token"
ADDRESS = dict(
    label="Home",
    address_text="Synthetic test location",
    city="Delhi",
    latitude=28.6,
    longitude=77.1,
)
PREFS = dict(allergens=[], diet="veg", budget=500)
HEADERS = {"Origin": "https://twiggy.example.org", "X-Twiggy-CSRF": "1"}
COOKIE = "__Host-twiggy_session"


def account():
    return dict(username=secrets.token_hex(10), password=secrets.token_urlsafe(24))


async def register(http, diet="veg"):
    http.headers.update(HEADERS)
    login = account()
    form = {**login, **PREFS, "diet": diet, "address": ADDRESS}
    assert (await http.post(AUTH + "signup", json=form)).status_code == 201
    result = await http.post(AUTH + "login", json=login)
    assert result.status_code == 204
    return form, result


async def test_minimum_password_signup_and_login(http):
    http.headers.update(HEADERS)
    credentials = {**account(), "password": secrets.token_hex(4)}
    form = {**credentials, **PREFS, "address": ADDRESS}
    assert (await http.post(AUTH + "signup", json=form)).status_code == 201
    assert (await http.post(AUTH + "login", json=credentials)).status_code == 204


async def call(http, token):
    return await http.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": "view_cart", "arguments": {}},
            "id": 1,
        },
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/json, text/event-stream",
        },
    )


@pytest.mark.parametrize("diet", DIETS)
async def test_registered_user(http, db, diet):
    form, login = await register(http, diet)
    raw = http.cookies[COOKIE]
    header = login.headers["set-cookie"].lower()
    for flag in ("secure", "httponly", "path=/", "samesite=strict"):
        assert flag in header
    assert "domain=" not in header and login.headers["cache-control"] == "no-store"
    with db.connect() as c:
        hashed, token_hash = c.execute(
            select(User.password_hash, AuthToken.token_digest)
            .join(AuthToken)
            .where(User.login_identifier == form["username"])
        ).one()
        assert hashed.startswith("$argon2id$") and form["password"] not in hashed
        assert token_hash == digest(raw)
    assert (
        await http.post(AUTH + "signup", json=dict(form, username=form["username"].upper()))
    ).status_code == 409
    profile = (await http.get("/api/profile")).json()
    assert (
        profile["diet"] == diet and profile["budget"] == "500" and profile["profile_version"] == 1
    )
    assert len(profile["addresses"]) == 1 and profile["addresses"][0]["is_default"]
    assert (await call(http, raw)).status_code == 401
    assert (await http.post(AUTH + "logout")).status_code == 204
    assert COOKIE not in http.cookies
    http.cookies.set(COOKIE, raw)
    assert (await http.get("/api/profile")).status_code == 401


async def test_web_boundaries(http, caplog):
    creds = account()
    form = {**creds, **PREFS, "address": ADDRESS}
    for headers in [
        {},
        {"Origin": HEADERS["Origin"]},
        dict(HEADERS, Origin="https://elsewhere.example.org"),
    ]:
        assert (await http.post(AUTH + "signup", json=form, headers=headers)).status_code == 403
    http.headers.update(HEADERS)
    for fields in [
        dict(password=secrets.token_hex(4)[:7]),
        dict(diet="invalid"),
        dict(budget=-1),
        dict(budget=True),
        dict(allergens=["unknown"]),
        dict(address=dict(ADDRESS, latitude=91)),
        dict(address=dict(ADDRESS, longitude="40")),
    ]:
        response = await http.post(AUTH + "signup", json={**form, **fields})
        assert response.status_code == 422
        assert (
            creds["password"] not in response.text and ADDRESS["address_text"] not in response.text
        )
    assert (await http.post(TOKEN)).status_code == 401
    unknown = await http.post(AUTH + "login", json=creds)
    assert (await http.post(AUTH + "signup", json=form)).status_code == 201
    wrong = await http.post(AUTH + "login", json=dict(creds, password=secrets.token_urlsafe()))
    assert unknown.status_code == wrong.status_code == 401 and unknown.json() == wrong.json()
    assert creds["password"] not in caplog.text and ADDRESS["address_text"] not in caplog.text


async def test_owner_scoping_and_revocation(http, app):
    await register(http)
    issued = await http.post(TOKEN)
    assert issued.status_code == 201
    token = issued.json()["token"]
    path = TOKEN + "/" + issued.json()["token_id"]
    own = (await http.get("/api/profile")).json()["addresses"][0]["id"]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=app.state.origin
    ) as other:
        await register(other, "jain")
        assert own not in (await other.get("/api/profile")).text
        assert (
            await other.patch("/api/addresses/" + own, json={"label": "mine"})
        ).status_code == 404
        assert (await other.delete(path)).status_code == 404
        assert (
            await other.patch("/api/profile", json={"user_id": own, "diet": "veg"})
        ).status_code == 422
        other.cookies.clear()
        other.cookies.set(COOKIE, token)
        assert (await other.get("/api/profile")).status_code == 401
    assert (await call(http, token)).json()["result"]["structuredContent"]["cart"]["items"] == []
    assert (await http.delete(path)).status_code == 204
    assert (await call(http, token)).status_code == 401
    assert (await http.delete(path)).status_code == 404
    second = (await http.post(TOKEN)).json()["token"]
    assert (await http.post(AUTH + "logout")).status_code == 204
    assert (await call(http, second)).status_code == 200


async def test_atomic_preference_changes_and_address_switch(http):
    await register(http)

    async def patch(**fields):
        result = await http.patch("/api/profile", json=fields)
        assert result.status_code == 200
        return result.json()["profile_version"]

    versions = await asyncio.gather(
        patch(budget=400.01), patch(allergens=["Eggs", "soy"]), patch(diet="jain")
    )
    assert sorted(versions) == [2, 3, 4]
    assert await asyncio.gather(patch(diet="veg"), patch(diet="veg")) == [5, 5]
    profile = (await http.get("/api/profile")).json()
    assert (profile["diet"], profile["budget"], profile["allergens"]) == (
        "veg",
        "400.01",
        ["egg", "soy"],
    )
    for form in [{}, {"allergens": None}, {"budget": 0.001}]:
        assert (await http.patch("/api/profile", json=form)).status_code == 422
    assert await patch(budget=0) == 6
    paths = []
    for label in ["Work", "Other"]:
        r = await http.post("/api/addresses", json=dict(ADDRESS, label=label))
        assert r.status_code == 201 and not r.json()["is_default"]
        paths.append("/api/addresses/" + r.json()["id"])
    assert (await http.get("/api/profile")).json()["profile_version"] == 6
    changes = await asyncio.gather(*(http.patch(p, json={"is_default": True}) for p in paths))
    assert all(r.status_code == 200 for r in changes)
    profile = (await http.get("/api/profile")).json()
    assert (
        profile["profile_version"] == 8 and sum(a["is_default"] for a in profile["addresses"]) == 1
    )
    path = "/api/addresses/" + profile["addresses"][0]["id"]
    for change in [dict(city="Pune"), dict(is_default=False)]:
        assert (await http.patch(path, json=change)).status_code == 422
    for change in [dict(label="Office"), dict(latitude=30.2)]:
        assert (await http.patch(path, json=change)).status_code == 200
    assert (await http.get("/api/profile")).json()["profile_version"] == 9


async def test_expired_web_session(http, db):
    await register(http)
    with db.begin() as c:
        c.execute(
            update(AuthToken)
            .where(AuthToken.token_digest == digest(http.cookies[COOKIE]))
            .values(expires_at=func.now())
        )
    assert (await http.post(TOKEN)).status_code == 401


async def test_limits_and_chunked_body(http, app):
    app.state.limits.caps.update(account=2, eval=1)
    http.headers.update(HEADERS)
    creds = account()
    for code in (401, 401, 429):
        r = await http.post(AUTH + "login", json=creds)
        assert r.status_code == code
    assert int(r.headers["retry-after"]) > 0
    assert (await http.post(AUTH + "login", json=account())).status_code == 401
    for code in (200, 429):
        assert (await http.post(EVAL, json=dict(PREFS, city="Mumbai"))).status_code == code
    app.state.limits.until = 0
    assert (await http.post(EVAL, json=dict(PREFS, city="Mumbai"))).status_code == 200

    async def chunks():
        yield b"x" * 40000
        yield b"x" * 25537

    assert (await http.post(EVAL, content=chunks())).status_code == 413
    assert (await http.post("/mcp", content=b"x" * 65537)).status_code == 413


async def test_one_connection_under_contention(db, monkeypatch):
    monkeypatch.setenv("DB_POOL_SIZE", "1")
    monkeypatch.setenv("PUBLIC_ORIGIN", HEADERS["Origin"])
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=app.state.origin
        ) as http,
    ):
        await register(http)
        token = (await http.post(TOKEN)).json()["token"]
        responses = await asyncio.gather(
            *[
                r
                for _ in range(8)
                for r in (http.get("/api/profile"), call(http, token), http.post(TOKEN))
            ]
        )
        assert [r.status_code for r in responses] == [200, 200, 201] * 8
        assert app.state.engine.pool.checkedout() == 0
        async with app.state.engine.connect():
            start = time.monotonic()
            response = await http.get("/health")
            assert response.status_code == 503 and time.monotonic() - start < 3
        assert (await http.get("/health")).status_code == 200


@pytest.mark.parametrize(
    "name,value",
    [
        ("DB_POOL_SIZE", "0"),
        ("MCP_TOKEN_TTL_SECONDS", "bad"),
        ("SESSION_TTL_SECONDS", "-1"),
        ("MAX_REQUEST_BYTES", "0"),
        ("EVAL_PER_MINUTE", "-1"),
    ],
)
async def test_invalid_config(db, monkeypatch, name, value):
    monkeypatch.setenv("PUBLIC_ORIGIN", HEADERS["Origin"])
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError, match=name):
        create_app()


async def test_concurrent_bearers_keep_their_owners(app, http, db):
    """Check ASGI request identity without adding a diagnostic API or echoing IDs."""
    tokens = [
        (await http.post(EVAL, json=dict(PREFS, city="Delhi"))).json()["token"] for _ in range(2)
    ]
    with db.connect() as c:
        owners = {
            digest_value: user_id
            for digest_value, user_id in c.execute(
                select(AuthToken.token_digest, AuthToken.user_id).where(
                    AuthToken.token_digest.in_([digest(t) for t in tokens])
                )
            )
        }
    assert len(set(owners.values())) == 2

    async def observed(scope, receive, send):
        await app(scope, receive, send)
        authorization = dict(scope["headers"])[b"authorization"].decode()
        assert scope["state"]["principal"].user_id == owners[digest(authorization.split()[1])]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=observed), base_url=app.state.origin
    ) as client:
        responses = await asyncio.gather(*(call(client, t) for t in tokens * 4))
        assert all(
            r.json()["result"]["structuredContent"]["cart"]["items"] == [] for r in responses
        )


async def test_phase_one_settings_grant_no_access(db, monkeypatch):
    raw = secrets.token_urlsafe(32)
    monkeypatch.setenv("PUBLIC_ORIGIN", HEADERS["Origin"])
    monkeypatch.setenv("MCP_TOKEN_SHA256", digest(raw))
    monkeypatch.setenv("MCP_TOKEN_EXPIRES_AT", str(int(time.time()) + 3600))
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=app.state.origin
        ) as client,
    ):
        assert (await call(client, raw)).status_code == 401


async def test_profile_token_and_session_scopes(http, db):
    await register(http)
    with db.connect() as c:
        session_id = c.scalar(
            select(AuthToken.id).where(AuthToken.token_digest == digest(http.cookies[COOKIE]))
        )
    assert (await http.delete(TOKEN + "/" + str(session_id))).status_code == 404
    assert (await http.get("/api/profile")).status_code == 200
    for method, path in [("POST", TOKEN), ("POST", AUTH + "logout"), ("PATCH", "/api/profile")]:
        assert (
            await http.request(method, path, headers={"X-Twiggy-CSRF": ""}, json={"diet": "jain"})
        ).status_code == 403


async def test_incomplete_city_fails_closed(http, db):
    from persistence.models import Restaurant

    # Move one row temporarily in the disposable test DB and restore it even on failure.
    with db.begin() as c:
        old = c.scalar(select(Restaurant.city).where(Restaurant.id == "R001"))
        c.execute(
            update(Restaurant)
            .where(Restaurant.id == "R001")
            .values(city="Delhi" if old != "Delhi" else "Pune")
        )
    try:
        response = await http.post(EVAL, json=dict(PREFS, city=old))
        assert response.status_code == 503 and "token" not in response.json()
    finally:
        with db.begin() as c:
            c.execute(update(Restaurant).where(Restaurant.id == "R001").values(city=old))


async def test_private_taste_persists_and_clears(http):
    form, _ = await register(http)
    empty = {"likes": "", "dislikes": "", "spice": ""}
    taste = dict(likes="Idli", dislikes="Chicken", spice="2")
    assert (await http.get("/api/profile")).json()["taste"] == empty
    for invalid in [dict(taste, spice="6"), dict(taste, likes="x"*101), dict(taste, extra=1)]:
        assert (await http.patch("/api/profile", json={"taste": invalid})).status_code == 422
    saved = await http.patch("/api/profile", json={"taste": taste})
    assert saved.json()["profile_version"] == 2
    await http.post(AUTH + "logout")
    await register(http)
    assert (await http.get("/api/profile")).json()["taste"] == empty
    await http.post(AUTH + "logout")
    credentials = {k: form[k] for k in ("username", "password")}
    assert (await http.post(AUTH + "login", json=credentials)).status_code == 204
    assert (await http.get("/api/profile")).json()["taste"] == taste
    assert (await http.patch("/api/profile", json={"taste": empty})).status_code == 200
    assert (await http.get("/api/profile")).json()["taste"] == empty


async def test_signup_budget_optional_with_documented_default(http):
    http.headers.update(HEADERS)
    credentials = account()
    form = dict(**credentials, address=ADDRESS, diet="veg", allergens=[])
    assert (await http.post(AUTH + "signup", json=form)).status_code == 201
    assert (await http.post(AUTH + "login", json=credentials)).status_code == 204
    assert (await http.get("/api/profile")).json()["budget"] == "500"
