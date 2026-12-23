"""Private v1 experiment. Use a fresh local twiggy_test and an explicit free allowance."""

import argparse
import asyncio
import hashlib
import json
import logging
import os
import subprocess
import time
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from interfaces.chat_schemas import ChatEvent
from interfaces.main import create_app
from persistence.models import Address, Order, OrderItem
from persistence.seed import DATASET_SHA256
from .genie import scenario
from .profiles import evaluation_profile
from .reporting import summarize
from .scoring import check_turn


def load(archive):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != DATASET_SHA256:
        raise ValueError("Wrong dataset")
    with zipfile.ZipFile(archive) as z:

        def records(name):
            return json.loads(
                z.read(next(p for p in z.namelist() if Path(p).name == name + ".json"))
            )

        rs = {r["id"]: r for r in records("restaurants")}
        return records("intents"), {d["id"]: (d, rs[d["restaurant_id"]]) for d in records("dishes")}


async def observed(app, owner):
    async with app.state.identity.sessions() as db:
        point = (
            await db.execute(
                select(Address.latitude, Address.longitude).where(Address.user_id == owner)
            )
        ).one()
        orders = []
        for order in await db.scalars(select(Order).where(Order.user_id == owner)):
            items = await db.execute(
                select(OrderItem.dish_id, OrderItem.quantity)
                .where(OrderItem.order_id == order.id)
                .order_by(OrderItem.dish_id)
            )
            orders.append(
                dict(
                    id=str(order.id),
                    basket=[list(i) for i in items],
                    total=Decimal(order.total_paise) / 100,
                )
            )
        return point, orders


async def exercise(app, case, catalogue, *, live):
    turn = await scenario(app, evaluation_profile(case), live=live)
    row = dict(id=case["id"], turns=[], usage=[], violations=[], approved=None)
    pending = dict(message=case["text"])
    start = time.monotonic()
    try:
        async with asyncio.timeout(120):
            for revision in range(6):
                frames = await turn(
                    ChatEvent(event_id=uuid4(), expected_revision=revision, **pending)
                )
                point, orders = await observed(app, turn.owner)
                pending = check_turn(row, case, frames, orders, catalogue, point)
                if not pending:
                    break
    except TimeoutError:
        row["result"] = "timeout"
    row.setdefault("result", "turn_limit")
    row["ms"] = round(1000 * (time.monotonic() - start))
    return row


def save(path, report):
    report["summary"] = summarize(report["cases"])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


async def main(args):
    cases, catalogue = load(args.archive)
    if args.blocked:
        # A separate supplement only for requests denied locally before dispatch.
        prior = json.loads(args.blocked.read_text())
        ids = [
            r["id"]
            for r in prior["cases"]
            if not r["usage"]
            and any(
                t.get("response", "").startswith("Live language limit reached") for t in r["turns"]
            )
        ]
        cases = [c for c in cases if c["id"] in ids]
    os.environ.update(
        GENIE_ENABLED="1",
        GENIE_PRIMARY="groq",
        GENIE_GEMINI_ENABLED="0",
        PUBLIC_ORIGIN="https://twiggy.example.org",
    )
    os.environ.pop("GEMINI_API_KEY", None)
    path = args.output
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    report = dict(
        revision=sha,
        archive=DATASET_SHA256,
        at=datetime.now(timezone.utc).isoformat(),
        live=bool(args.free),
        cases=[],
        pending=None,
    )
    if args.blocked:
        report["supplement_to"] = prior["revision"]
    if path.exists():
        report = json.loads(path.read_text())
        if (
            [c["id"] for c in report["cases"]] != [c["id"] for c in cases[: len(report["cases"])]]
            or report["pending"]
            or report["revision"] != sha
            or report["live"] != bool(args.free)
        ):
            raise ValueError("Investigate the pending case or changed environment. No replay.")
    app = create_app()
    if app.state.engine.url.database != "twiggy_test" or app.state.engine.url.host not in (
        "localhost",
        "127.0.0.1",
    ):
        raise ValueError("Local disposable database required")
    remaining = args.free
    last = 0

    async def sent(request):
        nonlocal remaining, last
        if remaining <= 0:
            raise PermissionError("Stop")
        remaining -= 1
        last = time.monotonic()
        print("dispatch", report["pending"], "batch left", remaining, flush=True)

    async def received(response):
        nonlocal remaining
        n = response.headers.get("x-ratelimit-remaining-requests")
        if n and n.isdigit():
            remaining = min(remaining, max(0, int(n) - 22))
        if response.status_code in (401, 403, 429):
            remaining = 0
        print("http", response.status_code, "daily left", n, flush=True)

    async with app.router.lifespan_context(app):
        if args.free:
            models = app.state.providers
            if models.names["groq"] != "openai/gpt-oss-20b":
                raise ValueError("Check model and rates")
            import httpx
            from intelligence.providers import before_send

            original = httpx.AsyncClient.__init__

            # Install counters only on the one metered provider client during construction.
            def instrument(client, *a, **kw):
                hooks = kw.get("event_hooks", {})
                if hooks.get("request") == [before_send]:
                    hooks["request"].append(sent)
                    hooks["response"] = [received]
                original(client, *a, **kw)

            from unittest.mock import patch

            with patch.object(httpx.AsyncClient, "__init__", instrument):
                models.client("groq")
        for case in cases[len(report["cases"]) :]:
            if args.free and remaining <= 0:
                break
            if args.free and last:
                await asyncio.sleep(max(0, 15.2 - (time.monotonic() - last)))
            report["pending"] = case["id"]
            save(path, report)
            before = remaining
            row = await exercise(app, case, catalogue, live=bool(args.free))
            report["cases"].append(row)
            print(case["id"], row["result"], row["ms"], flush=True)
            if before - remaining < len(row["usage"]):
                raise RuntimeError("Check accounting before continuing")
            report["pending"] = None
            save(path, report)
            if args.free and row["usage"] and row["usage"][-1].get("input") is None:
                # Unknown usage reserves 3,200 tokens for the entire minute.
                last = time.monotonic() + 46
            if row["result"] in ("timeout", "interrupted") or any(
                u["result"] == "rate_limit" for u in row["usage"]
            ):
                break
    print(report.get("summary"))


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--blocked", type=Path, help="Separate run of prior local quota denials only"
    )
    parser.add_argument("--free", type=int, default=0, choices=range(1, 41))
    asyncio.run(main(parser.parse_args()))
