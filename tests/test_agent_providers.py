from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from intelligence.providers import Providers, Unavailable
from intelligence.resolver import simple

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def gemini_first(monkeypatch):
    monkeypatch.setenv("GENIE_PRIMARY", "gemini")


def success():
    return dict(
        raw=SimpleNamespace(usage_metadata={"input_tokens": 12, "output_tokens": 5}),
        parsed=simple("add", "dosa"),
        parsing_error=None,
    )


@pytest.mark.parametrize("status", [429, 500, 503, 504, None])
async def test_fallback(status):
    providers = Providers()
    error = TimeoutError() if not status else RuntimeError()
    error.status_code = status
    primary = AsyncMock(side_effect=error)
    fallback = AsyncMock(return_value=success())
    providers.clients = dict(
        gemini=SimpleNamespace(ainvoke=primary), groq=SimpleNamespace(ainvoke=fallback)
    )
    metrics = []
    intent = await providers.interpret(
        "Order dosa for Sneha 9876543210 no peanuts", "IDLE", metrics
    )
    assert intent.query == "dosa"
    assert primary.await_count == fallback.await_count == 1
    sent = str(fallback.await_args).lower()
    assert not any(x in sent for x in ["sneha", "9876543210", "peanuts", "confirmation_id"])
    assert len(metrics) == 2 and metrics[1]["fallback"] and metrics[1]["output"] == 5
    if status == 429:
        await providers.interpret("get dosa", "IDLE", [])
        assert primary.await_count == 1


@pytest.mark.parametrize("bad", ["malformed", "safety", "both"])
async def test_unsafe_or_down(bad):
    p = Providers()
    primary = AsyncMock(return_value=dict(success(), parsed=None, parsing_error="malformed"))
    if bad == "safety":
        primary.side_effect = ValueError("safety")
    if bad == "both":
        primary.side_effect = TimeoutError()
    fallback = AsyncMock(side_effect=TimeoutError())
    p.clients = dict(
        gemini=SimpleNamespace(ainvoke=primary), groq=SimpleNamespace(ainvoke=fallback)
    )
    with pytest.raises(Unavailable):
        await p.interpret("order dosa", "IDLE", [])
    assert fallback.await_count == int(bad == "both")


async def test_grouped_contacts_are_not_sent():
    from intelligence.prompts import sanitized

    clean = sanitized("find dosa for 111-222-3333 at test@paneer.in https://private.invalid/456")
    assert "dosa" in clean
    assert not any(value in clean for value in ("111", "222", "3333", "paneer", "456"))


async def test_groq_wire_and_redacted_error(monkeypatch):
    import httpx
    import json

    seen = []

    async def reject(self, request):
        seen.append(json.loads(request.content))
        return httpx.Response(400, json={"error": {
            "code": "json_validate_failed", "failed_generation": "DO_NOT_LOG",
            "message": "DO_NOT_LOG",
        }})

    monkeypatch.setenv("GROQ_API_KEY", "offline-test")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reject)
    p = Providers().for_event(AsyncMock())
    p.order = ("groq",)
    p.budget.reserve.return_value = None
    stats = []
    with pytest.raises(Unavailable):
        await p.interpret("show a dosa", "IDLE", stats)
    (request,) = seen
    schema = request["response_format"]["json_schema"]
    assert schema["strict"] and not schema["schema"]["additionalProperties"]
    assert set(schema["schema"]["required"]) == set(schema["schema"]["properties"])
    assert not request["stream"] and not request.get("tools")
    assert request["reasoning_format"] != "raw"
    assert stats[0]["status"] == 400 and stats[0]["code"] == "json_validate_failed"
    assert stats[0]["failed_generation"] and "DO_NOT_LOG" not in str(stats)


@pytest.mark.parametrize("quantity", ["2", True, 1.5])
async def test_strict_model_quantity(quantity):
    from intelligence.schemas import Intent
    with pytest.raises(ValueError):
        Intent.model_validate(dict(simple("add").model_dump(), quantity=quantity))


async def test_groq_multi_dish_structured_response(monkeypatch):
    """Use the real SDK and schema with a controlled HTTP response."""
    import httpx
    import json

    async def transport(self, request):
        body = json.loads(request.content)
        schema = body["response_format"]["json_schema"]["schema"]
        assert any(branch.get("type") == "array" for branch in schema["properties"]["query"]["anyOf"])
        answer = simple("add").model_dump()
        answer["query"] = [{"query": "masala dosas", "quantity": 2},
                           {"query": "idli sambar", "quantity": 1}]
        return httpx.Response(200, json=dict(
            id="controlled", model="openai/gpt-oss-20b",
            choices=[dict(index=0, finish_reason="stop",
                          message=dict(role="assistant", content=json.dumps(answer)))],
        ))

    monkeypatch.setenv("GROQ_API_KEY", "offline-test")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", transport)
    providers = Providers().for_event(AsyncMock())
    providers.order = ("groq",)
    providers.budget.reserve.return_value = None
    intent = await providers.interpret("order two masala dosas and one idli sambar", "IDLE", [])
    assert [(d.query, d.quantity) for d in intent.query] == [("masala dosas", 2), ("idli sambar", 1)]
    providers.budget.reserve.assert_awaited_once()
