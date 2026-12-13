"""Langfuse tracing that can never break a user request.

Every call into the Langfuse SDK is wrapped: if Langfuse is not configured,
unreachable or raises, the wrappers turn into no-ops and the request carries on.
Spans are created with explicit parents (`Obs.child`) rather than only through
the "current span" context, so the hierarchy also survives SSE generators and
LangGraph's per-node tasks.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from functools import lru_cache
from typing import Any, Iterator

from app.config import get_settings

log = logging.getLogger("docchat.tracing")


@lru_cache
def get_langfuse():  # -> Langfuse | None
    s = get_settings()
    if not s.langfuse_enabled:
        return None
    try:
        from langfuse import Langfuse

        return Langfuse(
            public_key=s.langfuse_public_key,
            secret_key=s.langfuse_secret_key,
            base_url=s.langfuse_base_url,
            environment=s.app_env,
            # Serverless: send small batches often so little is left to flush.
            flush_at=20,
            flush_interval=1.0,
        )
    except Exception as exc:  # pragma: no cover - depends on SDK internals
        log.warning("Langfuse disabled: %s", exc)
        return None


def make_trace_id(seed: str) -> str | None:
    """Deterministic trace id (32 hex chars) so feedback can find its trace."""
    try:
        from langfuse import Langfuse

        return Langfuse.create_trace_id(seed=seed)
    except Exception:
        import hashlib

        return hashlib.sha256(seed.encode()).hexdigest()[:32]


class Obs:
    """A safe handle around a Langfuse observation (or nothing)."""

    def __init__(self, raw: Any = None) -> None:
        self.raw = raw

    @property
    def enabled(self) -> bool:
        return self.raw is not None

    @property
    def trace_id(self) -> str | None:
        try:
            return self.raw.trace_id if self.raw is not None else None
        except Exception:
            return None

    def update(self, **kwargs: Any) -> None:
        if self.raw is None:
            return
        try:
            self.raw.update(**{k: v for k, v in kwargs.items() if v is not None})
        except Exception as exc:
            log.debug("Langfuse update failed: %s", exc)

    def end(self, **kwargs: Any) -> None:
        if self.raw is None:
            return
        if kwargs:
            self.update(**kwargs)
        try:
            self.raw.end()
        except Exception as exc:
            log.debug("Langfuse end failed: %s", exc)

    def child(self, name: str, as_type: str = "span", **kwargs: Any) -> "Obs":
        if self.raw is None:
            return Obs(None)
        try:
            return Obs(
                self.raw.start_observation(
                    name=name, as_type=as_type, **{k: v for k, v in kwargs.items() if v is not None}
                )
            )
        except Exception as exc:
            log.debug("Langfuse child span failed: %s", exc)
            return Obs(None)

    @contextlib.contextmanager
    def span(self, name: str, as_type: str = "span", **kwargs: Any) -> Iterator["Obs"]:
        obs = self.child(name, as_type, **kwargs)
        try:
            yield obs
        except BaseException as exc:
            obs.end(level="ERROR", status_message=f"{type(exc).__name__}: {exc}"[:500])
            raise
        else:
            obs.end()

    def score_trace(self, **kwargs: Any) -> None:
        if self.raw is None:
            return
        try:
            self.raw.score_trace(**kwargs)
        except Exception as exc:
            log.debug("Langfuse score failed: %s", exc)


class RequestTrace:
    """Root observation for one request, with trace-level attributes."""

    def __init__(
        self,
        name: str,
        *,
        trace_id: str | None = None,
        session_id: str | None = None,
        tags: list[str] | None = None,
        input: Any = None,
        metadata: dict[str, Any] | None = None,
        as_type: str = "agent",
    ) -> None:
        self.name = name
        self.root = Obs(None)
        self.finished = False
        self._stack = contextlib.ExitStack()
        client = get_langfuse()
        if client is None:
            return
        try:
            from langfuse import propagate_attributes

            trace_context = {"trace_id": trace_id} if trace_id else None
            raw = self._stack.enter_context(
                client.start_as_current_observation(
                    trace_context=trace_context,
                    name=name,
                    as_type=as_type,
                    input=input,
                    metadata=metadata,
                )
            )
            self.root = Obs(raw)
            self._stack.enter_context(
                propagate_attributes(session_id=session_id, tags=tags, trace_name=name)
            )
        except Exception as exc:
            log.warning("Langfuse trace start failed: %s", exc)
            self._safe_close()

    @property
    def trace_id(self) -> str | None:
        return self.root.trace_id

    def _safe_close(self) -> None:
        try:
            self._stack.close()
        except Exception as exc:  # e.g. context detached in another task
            log.debug("Langfuse trace close failed: %s", exc)

    def finish(self, *, output: Any = None, error: str | None = None, metadata: dict | None = None) -> None:
        if self.finished:  # idempotent: also called from `finally` blocks
            return
        self.finished = True
        if error:
            self.root.update(output=output, level="ERROR", status_message=error[:500], metadata=metadata)
        else:
            self.root.update(output=output, metadata=metadata)
        self._safe_close()


async def flush(timeout_s: float | None = None) -> None:
    """Flush buffered spans before a serverless function returns."""
    timeout_s = timeout_s if timeout_s is not None else get_settings().langfuse_flush_timeout_s
    client = get_langfuse()
    if client is None:
        return
    try:
        await asyncio.wait_for(asyncio.to_thread(client.flush), timeout=timeout_s)
    except Exception as exc:
        log.warning("Langfuse flush failed: %s", exc)


def create_score(**kwargs: Any) -> bool:
    client = get_langfuse()
    if client is None:
        return False
    try:
        client.create_score(**kwargs)
        return True
    except Exception as exc:
        log.warning("Langfuse score failed: %s", exc)
        return False
