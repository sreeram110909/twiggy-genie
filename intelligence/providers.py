"""One language call, with one eligible failover. No tool or payment permissions."""

import asyncio
import logging
import os
import time
from contextvars import ContextVar
from copy import copy
from importlib.util import find_spec

import httpx

from persistence.database import setting

from .prompts import SYSTEM, sanitized
from .schemas import Intent

log = logging.getLogger("uvicorn.error")


class Unavailable(Exception):
    pass


def failure(exc):
    while exc:
        status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        if status == 429 or type(exc).__name__ in ("GoogleRateLimitError", "RateLimitError"):
            return "rate_limit"
        if isinstance(exc, (TimeoutError, ConnectionError)) or type(exc).__name__ in (
            "ReadTimeout",
            "ConnectTimeout",
            "ConnectError",
            "APIConnectionError",
            "RemoteProtocolError",
        ):
            return "timeout"
        if status in (500, 502, 503, 504):
            return "temporary"
        exc = exc.__cause__
    return "rejected"


# Both async SDKs use HTTPX. No HTTP method is allowed outside a scoped invocation.
_dispatch = ContextVar("provider_dispatch")


async def before_send(request):
    await _dispatch.get()()


class Providers:
    budget = None

    def for_event(self, budget):
        # Keep one set of clients and one semaphore. Only the budget is request-specific.
        bound = copy(self)
        bound.budget = budget
        return bound

    def __init__(self):
        self.names = {
            "gemini": os.getenv("GEMINI_MODEL", "gemini-3.6-flash"),
            "groq": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        }
        primary = os.getenv("GENIE_PRIMARY", "groq")
        if primary not in self.names:
            raise RuntimeError("Invalid GENIE_PRIMARY")
        self.order = (primary, "gemini" if primary == "groq" else "groq")
        self.clients = {}
        self.slot = asyncio.Semaphore(1)
        self.cooldown = {}

    async def groq_capacity(self, response):
        # External evaluations share this key but use a different database.
        remaining = response.headers.get("x-ratelimit-remaining-requests", "")
        if remaining.isdigit():
            reserve = max(22, setting("GENIE_JUDGE_RESERVE", 22))
            self.cooldown["registered"] = time.monotonic() + 86400 if int(remaining) <= reserve else 0

    def client(self, provider):
        if provider not in self.clients:
            from langchain.chat_models import init_chat_model

            google = provider == "gemini"
            key = os.environ[provider.upper() + "_API_KEY"]
            hooks = {"request": [before_send]}
            if google and find_spec("aiohttp"):
                raise RuntimeError("Gemini metering requires HTTPX")
            if not google:
                hooks["response"] = [self.groq_capacity]
            model = init_chat_model(
                self.names[provider],
                model_provider="google_genai" if google else "groq",
                api_key=key,
                max_retries=1 if google else 0,
                max_tokens=1024,
                **(
                    {
                        "thinking_level": "minimal",
                        "vertexai": False,
                        "client_args": {"event_hooks": hooks},
                    }
                    if google
                    else {
                        "reasoning_effort": "low",
                        "http_async_client": httpx.AsyncClient(event_hooks=hooks),
                    }
                ),
            )
            self.clients[provider] = model.with_structured_output(
                Intent,
                method="json_schema",
                include_raw=True,
                **({} if google else {"strict": True}),
            )
        return self.clients[provider]

    async def interpret(self, text, state, metrics):
        clean = sanitized(text)
        prompt = [("system", SYSTEM), ("human", f"Current step {state}. Request {clean}")]
        if self.slot.locked():
            raise Unavailable("busy")
        result = "interpretation_failed"
        async with self.slot:
            for index, provider in enumerate(self.order):
                if (provider == "groq" and getattr(self.budget, "registered", False)
                        and self.cooldown.get("registered", 0) > time.monotonic()):
                    raise Unavailable("provider_quota")
                if self.cooldown.get(provider, 0) > time.monotonic():
                    continue
                if (
                    provider not in self.clients
                    and not os.getenv(provider.upper() + "_API_KEY", "").strip()
                ):
                    continue
                result = await self.attempt(provider, bool(index), prompt, metrics)
                if isinstance(result, Intent):
                    return result
                if result not in ("rate_limit", "timeout", "temporary", "provider_quota"):
                    raise Unavailable(result)
        raise Unavailable(result)

    async def attempt(self, provider, fallback, prompt, metrics):
        sent = False
        denial = None

        async def reserve():
            nonlocal sent, denial
            if sent:
                raise PermissionError("Retry disabled")
            if not self.budget:
                raise PermissionError("Missing dispatch budget")
            # Do not let a wrapped quota or database error trigger another provider.
            denial = "accounting"
            denial = await self.budget.reserve(provider)
            if denial:
                raise PermissionError("Dispatch unavailable")
            sent = True

        stat = dict(provider=provider, model=self.names[provider], fallback=fallback)
        start = time.monotonic()
        token = _dispatch.set(reserve)
        try:
            client = await asyncio.to_thread(self.client, provider)
            seconds = setting(
                "GENIE_FALLBACK_TIMEOUT_SECONDS" if fallback else "GENIE_MODEL_TIMEOUT_SECONDS",
                7 if fallback else 6,
                20,
            )
            async with asyncio.timeout(seconds):
                reply = await client.ainvoke(
                    prompt, **({"use_interactions_api": False} if provider == "gemini" else {})
                )
            usage = reply["raw"].usage_metadata or {}
            stat.update(input=usage.get("input_tokens"), output=usage.get("output_tokens"))
            parsed = reply["parsed"]
            if not isinstance(parsed, Intent) or reply.get("parsing_error"):
                stat["stage"] = "parse"
                raise ValueError("Invalid interpretation")
            stat["result"] = "ok"
            return parsed
        except Exception as exc:
            kind = denial or failure(exc)
            stat["result"] = kind
            if not denial:
                status = getattr(exc, "status_code", None)
                if isinstance(status, int) and 400 <= status < 600:
                    stat.update(stage="http", status=status)
                    # Groq may echo the entire generation. Never retain arbitrary strings.
                    body = getattr(exc, "body", None)
                    if isinstance(body, dict):
                        error = body.get("error", body)
                        if isinstance(error, dict):
                            code = error.get("code")
                            if code in ("json_validate_failed", "invalid_request_error", "context_length_exceeded", "model_not_found"):
                                stat["code"] = code
                            stat["failed_generation"] = "failed_generation" in error
                stat.setdefault("stage", "transport" if sent else "setup")
            if kind == "rate_limit":
                headers = getattr(getattr(exc, "response", None), "headers", {})
                delay = headers.get("retry-after", "")
                self.cooldown[provider] = time.monotonic() + (
                    max(1, int(delay)) if delay.isdigit() and len(delay) < 9 else 60
                )
            return kind
        finally:
            _dispatch.reset(token)
            stat.setdefault("result", "cancelled")
            stat["ms"] = round((time.monotonic() - start) * 1000)
            if sent and self.budget:
                await self.budget.finish(stat)
            if not denial:
                metrics.append(stat)
                log.info("interpretation %s", stat)
