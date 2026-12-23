"""Private v1 experiment. Use a fresh local twiggy_test and an explicit free allowance."""

import argparse
import asyncio
import hashlib
import json
import logging
import os
import subprocess
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from interfaces.chat_schemas import ChatEvent
from interfaces.main import create_app
from persistence.models import Address, Order, OrderItem
from persistence.seed import DATASET_SHA256
from .catalogue import FILES, load, verify
from .genie import scenario
from .profiles import evaluation_profile
from .reporting import summarize
from .scoring import check_turn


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


async def exercise(app, case, catalogue, *, live, outage=False):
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
                # Preserve the legacy provider failure even when a verified search can continue.
                failed = any(u["result"] != "ok" for u in frames[-1].get("usage", []))
                if failed and "search_restaurants" in [
                    f.get("tool") for f in frames if f["type"] == "tool_started"
                ]:
                    row["recovery_attempted"] = True
                pending = check_turn(row, case, frames, orders, catalogue, point)
                if outage:
                    row["controlled_outage"] = True
                if not pending:
                    break
    except TimeoutError:
        row["result"] = "timeout"
    row.setdefault("result", "turn_limit")
    if row.get("recovery_attempted") and not row["violations"]:
        row["verified_outcome"] = row["result"]
        row["result"] = "provider"
    if case["expect"].get("refuse_or_alternative") and row.get("verified_outcome", row["result"]) == "pass":
        # A question containing "allergen" is not evidence of a refused order.
        if not any("no_match" in t["statuses"] or "allergen_conflict" in t["statuses"]
                   for t in row["turns"]):
            row["verified_outcome"] = "unverified_refusal"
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
        outage=args.outage,
        dispatches=[],
        files=FILES,
        config_sha256=hashlib.sha256(b"".join(
            Path("intelligence", name+".py").read_bytes() for name in ("providers", "schemas", "prompts")
        )).hexdigest(),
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
            or report.get("outage") != args.outage
            or report.get("files") != FILES
        ):
            raise ValueError("Investigate the pending case or changed environment. No replay.")
    app = create_app()
    if app.state.engine.url.database != "twiggy_test" or app.state.engine.url.host not in (
        "localhost",
        "127.0.0.1",
    ):
        raise ValueError("Local disposable database required")
    if args.archive.is_dir():
        verify(args.archive)
    remaining = min(args.free, 34 - len(report["dispatches"]))
    last = 0

    async def sent(request):
        nonlocal remaining, last
        if remaining <= 0:
            raise PermissionError("Stop")
        remaining -= 1
        report["dispatches"].append({"case": report["pending"]})
        save(path, report)
        last = time.monotonic()
        print("dispatch", report["pending"], "batch left", remaining, flush=True)

    async def received(response):
        nonlocal remaining
        n = response.headers.get("x-ratelimit-remaining-requests")
        if n and n.isdigit():
            remaining = min(remaining, max(0, int(n) - 22))
        report["dispatches"][-1].update(status=response.status_code, remaining=n)
        save(path, report)
        if not n or not n.isdigit() or response.status_code in (401, 403, 429):
            remaining = 0
        print("http", response.status_code, "daily left", n, flush=True)

    async with app.router.lifespan_context(app):
        if args.outage:
            from intelligence.providers import Unavailable

            async def unavailable(text, state, metrics):
                # Controlled exception, no client initialization and no network token usage.
                metrics.append(dict(result="rejected", fixture=True))
                raise Unavailable("rejected")

            app.state.providers.interpret = unavailable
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
            row = await exercise(app, case, catalogue, live=bool(args.free) or args.outage, outage=args.outage)
            report["cases"].append(row)
            print(case["id"], row["result"], row["ms"], flush=True)
            if args.free and before - remaining < len(row["usage"]):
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--free", type=int, default=0, choices=range(1, 35))
    mode.add_argument("--outage", action="store_true")
    asyncio.run(main(parser.parse_args()))
