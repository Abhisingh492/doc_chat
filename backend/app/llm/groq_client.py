"""Groq chat client sized for the free tier.

- A client-side sliding-window throttle keeps each model under its
  tokens-per-minute limit (about 8K on the free tier), so we wait a little
  instead of collecting 429s.
- 429s are retried with the server's `retry-after`, within a deadline. A daily
  quota (TPD/RPD) is reported as `QuotaExhausted` straight away, because
  waiting will not help.
- Usage and a cost estimate are recorded on a Langfuse generation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, AsyncIterator

from app.config import get_settings
from app.errors import QuotaExhausted, RateLimited, UpstreamError
from app.observability.tracing import Obs

log = logging.getLogger("docchat.llm")



@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens


@dataclass
class LLMResult:
    text: str
    model: str
    usage: Usage = field(default_factory=Usage)
    cost_usd: float = 0.0
    latency_ms: int = 0


def estimate_message_tokens(messages: list[dict[str, Any]]) -> int:
    total = 0
    for m in messages:
        content = m.get("content")
        if isinstance(content, str):
            total += len(content) // 4 + 4
        elif isinstance(content, list):
            for part in content:
                if part.get("type") == "text":
                    total += len(part.get("text", "")) // 4
                elif part.get("type") == "image_url":
                    total += get_settings().groq_image_tokens
    return total


def cost_for(model: str, usage: Usage) -> float:
    price = get_settings().model_prices.get(model)
    if not price:
        return 0.0
    return (usage.input_tokens * price["input"] + usage.output_tokens * price["output"]) / 1_000_000


class TokenThrottle:
    """Sliding-window token budget for one model (per process); window = GROQ_TPM_WINDOW_S."""

    def __init__(self, tokens_per_minute: int, window_s: float = 60.0) -> None:
        self.tpm = max(1000, tokens_per_minute)
        self.window = max(1.0, window_s)
        self._events: deque[list[float]] = deque()  # [timestamp, tokens]
        self._lock = asyncio.Lock()

    def _used(self, now: float) -> float:
        while self._events and now - self._events[0][0] >= self.window:
            self._events.popleft()
        return sum(e[1] for e in self._events)

    async def acquire(self, tokens: int, deadline: float | None = None) -> list[float]:
        tokens = min(tokens, self.tpm)  # a single huge request still has to go through
        async with self._lock:
            while True:
                now = time.monotonic()
                used = self._used(now)
                if used + tokens <= self.tpm or not self._events:
                    event = [now, float(tokens)]
                    self._events.append(event)
                    return event
                wait = self.window - (now - self._events[0][0]) + 0.05
                if deadline is not None and now + wait > deadline:
                    raise RateLimited(
                        "The AI model is busy (per-minute token limit). Try again shortly.",
                        retry_after_s=wait,
                    )
                await asyncio.sleep(wait)

    @staticmethod
    def settle(event: list[float], actual_tokens: int) -> None:
        event[1] = float(actual_tokens)


@lru_cache
def _throttle(model: str) -> TokenThrottle:
    s = get_settings()
    return TokenThrottle(s.groq_tpm_limit, s.groq_tpm_window_s)


@lru_cache
def _client():
    from groq import AsyncGroq

    s = get_settings()
    # Retries are handled here, so we can tell daily quota from per-minute limits.
    return AsyncGroq(api_key=s.groq_api_key or "missing", max_retries=0, timeout=s.groq_timeout_s)


_DURATION_RE = re.compile(r"(?:(\d+)h)?(?:(\d+)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?")


def parse_retry_after(headers: Any, message: str) -> float | None:
    try:
        value = headers.get("retry-after") if headers is not None else None
        if value:
            return float(value)
    except (TypeError, ValueError):
        pass
    m = re.search(r"try again in ([0-9hms.]+)", message)
    if m:
        d = _DURATION_RE.fullmatch(m.group(1))
        if d and any(d.groups()):
            h, mnt, s, ms = d.groups()
            return int(h or 0) * 3600 + int(mnt or 0) * 60 + float(s or 0) + float(ms or 0) / 1000
    return None


def is_daily_limit(message: str) -> bool:
    text = message.lower()
    return any(k in text for k in ("per day", "(tpd)", "(rpd)", "tokens per day", "requests per day"))


def _status_and_message(exc: Exception) -> tuple[int | None, str, Any]:
    status = getattr(exc, "status_code", None)
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    message = str(getattr(exc, "message", "") or exc)
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and err.get("message"):
            message = str(err["message"])
    return status, message, headers


class GroqLLM:
    def __init__(self) -> None:
        self.settings = get_settings()

    def _params(self, model: str, *, max_tokens: int, temperature: float, json_schema: dict | None,
                json_mode: bool, reasoning_effort: str | None) -> dict[str, Any]:
        params: dict[str, Any] = {"model": model, "max_tokens": max_tokens, "temperature": temperature}
        effort = reasoning_effort
        if effort is None and model.startswith("openai/gpt-oss"):
            effort = self.settings.llm_reasoning_effort
        if effort is not None:
            params["reasoning_effort"] = effort
        if model.startswith("openai/gpt-oss"):
            params["include_reasoning"] = False
        if json_schema is not None:
            params["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": json_schema.get("title", "result"), "strict": True, "schema": json_schema},
            }
        elif json_mode:
            params["response_format"] = {"type": "json_object"}
        return params

    async def _with_retries(self, call, *, model: str, est_tokens: int, deadline: float | None):
        attempts = self.settings.groq_max_retries + 1
        backoff = 1.0
        for attempt in range(attempts):
            event = await _throttle(model).acquire(est_tokens, deadline)
            try:
                return await call(), event
            except Exception as exc:  # noqa: BLE001 - classified below
                TokenThrottle.settle(event, 0)
                status, message, headers = _status_and_message(exc)
                retryable_net = type(exc).__name__ in ("APIConnectionError", "APITimeoutError")
                if status == 429:
                    retry_after = parse_retry_after(headers, message)
                    if is_daily_limit(message):
                        raise QuotaExhausted(
                            "The free AI quota for today is used up. Please try again later.",
                            retry_after_s=retry_after,
                        ) from exc
                    wait = retry_after if retry_after is not None else backoff
                    if wait > self.settings.groq_max_wait_s or attempt == attempts - 1:
                        raise RateLimited(
                            "The AI model is busy (rate limit). Please retry in a moment.",
                            retry_after_s=wait,
                        ) from exc
                elif (status is not None and status >= 500) or retryable_net:
                    if attempt == attempts - 1:
                        raise UpstreamError("The AI model is unavailable right now. Please retry.") from exc
                    wait = backoff
                elif status in (401, 403):
                    raise UpstreamError("The AI service rejected our credentials.") from exc
                else:
                    raise UpstreamError(f"The AI model returned an error: {message[:200]}") from exc
                wait += random.uniform(0, 0.5)
                if deadline is not None and time.monotonic() + wait > deadline:
                    raise RateLimited(
                        "The AI model is busy. Please retry in a moment.", retry_after_s=wait
                    ) from exc
                log.info("Groq %s on %s; retrying in %.1fs", status, model, wait)
                await asyncio.sleep(wait)
                backoff = min(backoff * 2, 16)
        raise UpstreamError("The AI model did not respond.")  # pragma: no cover

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        max_tokens: int = 600,
        temperature: float = 0.0,
        json_schema: dict | None = None,
        json_mode: bool = False,
        reasoning_effort: str | None = None,
        obs: Obs | None = None,
        name: str = "llm",
        prompt: Any = None,
        deadline: float | None = None,
    ) -> LLMResult:
        model = model or self.settings.llm_model
        params = self._params(model, max_tokens=max_tokens, temperature=temperature,
                              json_schema=json_schema, json_mode=json_mode, reasoning_effort=reasoning_effort)
        gen = (obs or Obs(None)).child(
            name, as_type="generation", model=model, input=_loggable(messages),
            model_parameters={k: v for k, v in params.items() if k in ("max_tokens", "temperature", "reasoning_effort")},
            prompt=prompt,
        )
        est = estimate_message_tokens(messages) + int(max_tokens * 0.6)
        started = time.monotonic()
        try:
            resp, event = await self._with_retries(
                lambda: _client().chat.completions.create(messages=messages, **params),
                model=model, est_tokens=est, deadline=deadline,
            )
        except Exception as exc:
            gen.end(level="ERROR", status_message=str(exc)[:500])
            raise
        text = (resp.choices[0].message.content or "") if resp.choices else ""
        u = getattr(resp, "usage", None)
        usage = Usage(getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0)
        TokenThrottle.settle(event, usage.input_tokens + usage.output_tokens or est)
        result = LLMResult(text=text, model=model, usage=usage, cost_usd=cost_for(model, usage),
                           latency_ms=int((time.monotonic() - started) * 1000))
        _end_generation(gen, result)
        return result

    async def complete_json(self, messages: list[dict[str, Any]], **kwargs: Any) -> tuple[dict[str, Any], LLMResult]:
        result = await self.complete(messages, **kwargs)
        return parse_json_object(result.text), result

    async def stream(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        max_tokens: int = 900,
        temperature: float = 0.1,
        obs: Obs | None = None,
        name: str = "llm.stream",
        prompt: Any = None,
        deadline: float | None = None,
        result_holder: list[LLMResult] | None = None,
    ) -> AsyncIterator[str]:
        model = model or self.settings.llm_model
        params = self._params(model, max_tokens=max_tokens, temperature=temperature,
                              json_schema=None, json_mode=False, reasoning_effort=None)
        gen = (obs or Obs(None)).child(
            name, as_type="generation", model=model, input=_loggable(messages),
            model_parameters={k: v for k, v in params.items() if k in ("max_tokens", "temperature", "reasoning_effort")},
            prompt=prompt,
        )
        est = estimate_message_tokens(messages) + int(max_tokens * 0.6)
        started = time.monotonic()
        try:
            stream, event = await self._with_retries(
                lambda: _client().chat.completions.create(
                    messages=messages, stream=True, **params
                ),
                model=model, est_tokens=est, deadline=deadline,
            )
        except Exception as exc:
            gen.end(level="ERROR", status_message=str(exc)[:500])
            raise

        parts: list[str] = []
        usage = Usage()
        first_token_at: float | None = None
        s = self.settings
        stream_deadline = started + s.llm_stream_max_s
        if deadline is not None:
            stream_deadline = min(stream_deadline, deadline)
        iterator = stream.__aiter__()
        try:
            while True:
                # Bound every wait: a stream that stops sending (or trickles forever) must not
                # hold the request until the platform kills it.
                remaining = stream_deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("answer stream exceeded its total time limit")
                try:
                    chunk = await asyncio.wait_for(
                        iterator.__anext__(), timeout=min(s.llm_stream_idle_timeout_s, remaining)
                    )
                except StopAsyncIteration:
                    break
                u = getattr(chunk, "usage", None) or getattr(getattr(chunk, "x_groq", None), "usage", None)
                if u is not None:
                    usage = Usage(getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0)
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta.content or ""
                if delta:
                    if first_token_at is None:
                        first_token_at = time.monotonic()
                    parts.append(delta)
                    yield delta
        except Exception as exc:
            gen.end(level="ERROR", status_message=f"stream interrupted: {type(exc).__name__}: {exc}"[:500])
            if isinstance(exc, TimeoutError):
                raise UpstreamError("The AI model stopped responding mid-answer. Please retry.") from exc
            raise UpstreamError("The answer stream was interrupted. Please retry.") from exc
        TokenThrottle.settle(event, usage.input_tokens + usage.output_tokens or est)
        result = LLMResult(text="".join(parts), model=model, usage=usage, cost_usd=cost_for(model, usage),
                           latency_ms=int((time.monotonic() - started) * 1000))
        _end_generation(gen, result, ttft_ms=int((first_token_at - started) * 1000) if first_token_at else None)
        if result_holder is not None:
            result_holder.append(result)


def _end_generation(gen: Obs, result: LLMResult, ttft_ms: int | None = None) -> None:
    total_in, total_out = result.usage.input_tokens, result.usage.output_tokens
    price = get_settings().model_prices.get(result.model)
    cost = None
    if price:
        cost = {
            "input": total_in * price["input"] / 1_000_000,
            "output": total_out * price["output"] / 1_000_000,
            "total": result.cost_usd,
        }
    gen.end(
        output=result.text,
        usage_details={"input": total_in, "output": total_out, "total": total_in + total_out},
        cost_details=cost,
        metadata={"latency_ms": result.latency_ms, "ttft_ms": ttft_ms},
    )


def _loggable(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip base64 images before sending inputs to the tracer."""
    out = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            content = [
                {"type": "image_url", "image_url": "<image omitted>"} if p.get("type") == "image_url" else p
                for p in content
            ]
        out.append({"role": m.get("role"), "content": content})
    return out


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def parse_json_object(text: str) -> dict[str, Any]:
    cleaned = _FENCE_RE.sub("", text.strip())
    try:
        value = json.loads(cleaned)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            value = json.loads(cleaned[start : end + 1])
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
    raise UpstreamError("The AI model returned malformed JSON.")


@lru_cache
def get_llm() -> GroqLLM:
    return GroqLLM()
