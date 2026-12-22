"""One language call, with one eligible failover. No tool or payment permissions."""

import asyncio
import logging
import os
import time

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


class Providers:
    def __init__(self):
        self.names = {
            "gemini": os.getenv("GEMINI_MODEL", "gemini-3.6-flash"),
            "groq": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        }
        self.clients = {}
        self.slot = asyncio.Semaphore(1)
        self.cooldown = {}

    def client(self, provider):
        if provider not in self.clients:
            from langchain.chat_models import init_chat_model

            google = provider == "gemini"
            key = os.environ[provider.upper() + "_API_KEY"]
            model = init_chat_model(
                self.names[provider],
                model_provider="google_genai" if google else "groq",
                api_key=key,
                max_retries=1 if google else 0,
                max_tokens=1024,
                **(
                    {"thinking_level": "minimal", "vertexai": False}
                    if google
                    else {"reasoning_effort": "low"}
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
        async with self.slot:
            for provider in ("gemini", "groq"):
                if self.cooldown.get(provider, 0) > time.monotonic():
                    continue
                start = time.monotonic()
                stat = dict(
                    provider=provider, model=self.names[provider], fallback=provider == "groq"
                )
                metrics.append(stat)
                try:
                    google = provider == "gemini"
                    client = await asyncio.to_thread(self.client, provider)
                    async with asyncio.timeout(
                        int(
                            os.getenv(
                                "GENIE_MODEL_TIMEOUT_SECONDS"
                                if google
                                else "GENIE_FALLBACK_TIMEOUT_SECONDS",
                                "10" if google else "7",
                            )
                        )
                    ):
                        reply = await client.ainvoke(
                            prompt, **({"use_interactions_api": False} if google else {})
                        )
                    usage = reply["raw"].usage_metadata or {}
                    stat.update(input=usage.get("input_tokens"), output=usage.get("output_tokens"))
                    parsed = reply["parsed"]
                    if not isinstance(parsed, Intent) or reply.get("parsing_error"):
                        raise ValueError("Invalid interpretation")
                    stat["result"] = "ok"
                    return parsed
                except Exception as exc:
                    kind = failure(exc)
                    stat["result"] = kind
                    if kind == "rejected":
                        break
                    if kind == "rate_limit":
                        headers = getattr(getattr(exc, "response", None), "headers", {})
                        delay = headers.get("retry-after", "")
                        self.cooldown[provider] = time.monotonic() + (
                            int(delay) if delay.isdigit() else 60
                        )
                finally:
                    stat["ms"] = round((time.monotonic() - start) * 1000)
                    log.info("interpretation %s", stat)
        raise Unavailable("interpretation_failed")
