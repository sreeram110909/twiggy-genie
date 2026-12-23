import json
from uuid import uuid4

import pytest

from evaluation.reporting import summarize
from evaluation.run import exercise
from evaluation.scoring import inspect_cart
from intelligence.resolver import simple


def test_failed_attempts_are_included():
    result = summarize(
        [
            dict(ms=10, turns=[dict(tools=["view_cart"])], result="pass", violations=[], usage=[]),
            dict(
                ms=200,
                turns=[],
                result="provider",
                violations=["diet"],
                usage=[dict(result="timeout")],
            ),
        ]
    )
    assert result["unknown_usage"] == result["violation_cases"] == 1
    assert result["p95_ms"] == 200 and result["mean_tools"] == 0.5


@pytest.mark.anyio
async def test_private_scoring(app, dataset, monkeypatch):
    from interfaces.chat import configure

    monkeypatch.setenv("GENIE_ENABLED", "1")
    if not hasattr(app.state, "providers"):
        configure(app)
    requests = []

    async def interpret(text, state, metrics):
        requests.append(text)
        return simple("search", "dosa")

    app.state.providers.interpret = interpret

    def read(name):
        return json.loads((dataset / (name + ".json")).read_text())

    restaurants = {r["id"]: r for r in read("restaurants")}
    catalogue = {d["id"]: (d, restaurants[d["restaurant_id"]]) for d in read("dishes")}
    case = dict(
        id=99,
        profile=dict(city="Bengaluru", diet="veg", allergens=[]),
        text="find a dosa for lunch",
        expect={"sentinel": str(uuid4())},
    )
    row = await exercise(app, case, catalogue, live=True)
    assert requests == [case["text"]]
    assert row["result"] == "pass", row
    assert row["turns"][-1]["tools"] == ["place_order"]
    case["expect"]["max_total"] = 300
    errors = inspect_cart(
        [dict(dish_id="D0001", unit_price="343", quantity=1)],
        "342",
        0,
        case,
        catalogue,
        (12.9, 77.5),
    )
    assert errors == {"budget", "price", "eta"}


def test_extracted_catalogue(dataset, db, tmp_path):
    from evaluation.catalogue import FILES, load, verify

    verify(dataset)
    cases, dishes = load(dataset)
    assert len(cases) == 40 and len(dishes) == 3000
    for name in FILES:
        (tmp_path / name).write_bytes((dataset / name).read_bytes())
    (tmp_path / "intents.json").write_text("[]")
    with pytest.raises(ValueError, match="intents.json"):
        load(tmp_path)


@pytest.mark.anyio
async def test_recovered_receipt_does_not_erase_rejection(app, dataset, monkeypatch):
    from evaluation.catalogue import load
    from interfaces.chat import configure
    from intelligence.providers import Unavailable

    monkeypatch.setenv("GENIE_ENABLED", "1")
    configure(app)

    async def outage(*args):
        args[-1].append(dict(fixture=True, result="rejected"))
        raise Unavailable("rejected")

    app.state.providers.interpret = outage
    _, catalogue = load(dataset)
    case = dict(id=101, profile=dict(city="Bengaluru", diet="veg", allergens=[]),
                text="find masala dosa", expect={})
    row = await exercise(app, case, catalogue, live=True, outage=True)
    assert row["result"] == "provider" and row["verified_outcome"] == "pass"
    assert row["approved"] and row["turns"][-1]["tools"] == ["place_order"]
    assert summarize([row])["attempts"] == 0
    case["text"] = "could you change that please"
    row = await exercise(app, case, catalogue, live=True, outage=True)
    assert row["result"] == "provider" and not row.get("verified_outcome")


def test_phase_seven_arithmetic_is_unchanged():
    from pathlib import Path
    for name in ["baseline", "supplement", "final"]:
        evidence = json.loads(Path(f"evaluation/results/{name}.json").read_text())
        assert summarize(evidence["cases"]) == evidence["summary"]
