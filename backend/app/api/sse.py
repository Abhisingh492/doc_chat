"""Server-Sent Events helpers."""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any, AsyncIterator

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def sse(event: str, data: Any) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    # A JSON string has no raw newlines, so one data line is always enough.
    return f"event: {event}\ndata: {payload}\n\n"


def sse_comment(text: str = "keep-alive") -> str:
    return f": {text}\n\n"


async def with_heartbeat(source: AsyncIterator[str], interval_s: float) -> AsyncIterator[str]:
    """Pass `source` through, adding an SSE comment whenever it is silent for `interval_s`.

    During long silent stretches (rate-limit waits, OCR) the heartbeat keeps proxies from
    closing the connection and lets the client tell "busy" from "stalled": the browser
    aborts only after receiving nothing at all, not even a heartbeat, for its idle timeout.

    The source runs to completion inside ONE task (feeding a queue), so context variables
    it sets, such as the tracing context, stay consistent across its whole lifetime.
    """
    if interval_s <= 0:
        async for item in source:
            yield item
        return

    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=256)

    async def pump() -> None:
        try:
            async for item in source:
                await queue.put(("item", item))
            await queue.put(("end", None))
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 - re-raised in the consumer
            await queue.put(("error", exc))

    task = asyncio.create_task(pump())
    try:
        while True:
            try:
                kind, value = await asyncio.wait_for(queue.get(), timeout=interval_s)
            except TimeoutError:
                yield sse_comment()
                continue
            if kind == "item":
                yield value
            elif kind == "end":
                return
            else:
                raise value
    finally:
        if not task.done():
            task.cancel()  # client went away: let the source run its cleanup (trace finish, flush)
            with contextlib.suppress(BaseException):
                await task
