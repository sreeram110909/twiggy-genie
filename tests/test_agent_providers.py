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
