"""Server-Sent Events plumbing for streaming AI generations.

The model gateway (local direct mode, or the central metered service) looks up
the active *delta sink* from a context variable read inside the worker thread
that runs one generation.  A route hands :func:`sse_generation` a zero-argument
callable; it runs that callable on a dedicated thread, forwards every model
delta as a ``delta`` frame and finishes with exactly one terminal frame:
``done`` (carrying the same payload the non-streaming endpoint returns inside
``data``) or ``error``.

When the HTTP client goes away the response generator is closed; the sink then
raises :class:`StreamCancelled` inside the worker at the next model delta, the
upstream connection is dropped and the service never reaches the candidate
step — a cancelled generation leaves no half-finished artifact behind.  The
cost ledger still records the tokens consumed up to that point because the
provider bills them.

Frame format (UTF-8, ``\\n``-terminated, one blank line between frames)::

    event: delta
    data: {"text":"..."}

    event: done
    data: {"result": {...}}

    event: error
    data: {"code": "E_LLM_UNAVAILABLE", "message": "...", "status": 502}

Comment frames (``: ping``) are emitted while waiting so proxies and browsers
keep an idle stream open.
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import contextmanager
from typing import Any

from starlette.responses import StreamingResponse

from app.api_common import _serialize
from app.models import WorkbenchError

logger = logging.getLogger("writing_workbench")

DeltaSink = Callable[[str], None]

SSE_MEDIA_TYPE = "text/event-stream"
SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
}
DEFAULT_HEARTBEAT_SECONDS = 10.0

_ACTIVE_SINK: contextvars.ContextVar[DeltaSink | None] = contextvars.ContextVar(
    "shimo_active_delta_sink", default=None
)
_ACTIVE_ABORT: contextvars.ContextVar[threading.Event | None] = contextvars.ContextVar(
    "shimo_stream_abort", default=None
)


class StreamCancelled(Exception):
    """The SSE consumer went away; the worker must stop and keep nothing."""


def current_stream_abort() -> threading.Event | None:
    """Return the cancellation event bound to the current worker, if any."""

    return _ACTIVE_ABORT.get()


def check_stream_abort() -> None:
    """Raise ``StreamCancelled`` as soon as the SSE consumer has gone away.

    Streaming transports call this per received line (heartbeats included) so a
    model that stays silent for a long time cannot keep running — and billing —
    after the browser closed the stream.
    """

    abort = _ACTIVE_ABORT.get()
    if abort is not None and abort.is_set():
        raise StreamCancelled()


@contextmanager
def stream_cancellation(abort: threading.Event | None):
    """Bind the cancellation event that streaming transports poll per line."""

    token = _ACTIVE_ABORT.set(abort)
    try:
        yield abort
    finally:
        _ACTIVE_ABORT.reset(token)


def current_delta_sink() -> DeltaSink | None:
    """Return the delta sink bound to the current worker thread, if any."""

    return _ACTIVE_SINK.get()


@contextmanager
def delta_sink(sink: DeltaSink | None):
    """Bind ``sink`` for the current thread/context while a generation runs."""

    token = _ACTIVE_SINK.set(sink)
    try:
        yield sink
    finally:
        _ACTIVE_SINK.reset(token)


def sse_frame(event: str, data: Any) -> str:
    """Encode one named SSE frame; JSON payload is always single-line."""

    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"


def error_payload(exc: BaseException) -> dict[str, Any]:
    """Map an exception raised by a generation to a sanitized error frame."""

    if isinstance(exc, WorkbenchError):
        return {"code": exc.code, "message": str(exc), "status": exc.status_code}
    if isinstance(exc, StreamCancelled):
        return {"code": "E_STREAM_CANCELLED", "message": "生成已取消", "status": 499}
    logger.error(
        "stream generation failed error=%s", type(exc).__name__, exc_info=exc
    )
    return {
        "code": "INTERNAL_ERROR",
        "message": "Internal server error",
        "status": 500,
    }


def sse_generation(
    run: Callable[[], Any], *, heartbeat: float = DEFAULT_HEARTBEAT_SECONDS
) -> StreamingResponse:
    """Run ``run`` on a worker thread and stream its deltas as SSE frames."""

    return StreamingResponse(
        generation_events(run, heartbeat=heartbeat),
        media_type=SSE_MEDIA_TYPE,
        headers=SSE_HEADERS,
    )


async def generation_events(
    run: Callable[[], Any], *, heartbeat: float = DEFAULT_HEARTBEAT_SECONDS
) -> AsyncIterator[str]:
    """Yield SSE frames for one generation.

    ``run`` executes on its own daemon thread with the delta sink bound; all
    communication back to the event loop happens through ``call_soon_threadsafe``
    so no asyncio primitive is ever touched from the worker.
    """

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
    cancelled = threading.Event()

    def put(kind: str, value: Any) -> None:
        try:
            loop.call_soon_threadsafe(queue.put_nowait, (kind, value))
        except RuntimeError:
            # Event loop already closed (shutdown); nothing to deliver to.
            pass

    def sink(text: str) -> None:
        if cancelled.is_set():
            raise StreamCancelled()
        if text:
            put("delta", text)

    def worker() -> None:
        with delta_sink(sink), stream_cancellation(cancelled):
            if cancelled.is_set():
                return
            try:
                result = run()
            except BaseException as exc:  # noqa: BLE001 - forwarded as an error frame
                put("error", exc)
            else:
                put("done", result)

    thread = threading.Thread(target=worker, name="shimo-sse-worker", daemon=True)
    thread.start()
    try:
        while True:
            try:
                kind, value = await asyncio.wait_for(queue.get(), timeout=heartbeat)
            except asyncio.TimeoutError:
                yield ": ping\n\n"
                continue
            if kind == "delta":
                yield sse_frame("delta", {"text": value})
            elif kind == "done":
                yield sse_frame("done", {"result": _serialize(value)})
                break
            else:
                yield sse_frame("error", error_payload(value))
                break
    finally:
        cancelled.set()


__all__ = [
    "DEFAULT_HEARTBEAT_SECONDS",
    "DeltaSink",
    "SSE_HEADERS",
    "SSE_MEDIA_TYPE",
    "StreamCancelled",
    "check_stream_abort",
    "current_delta_sink",
    "current_stream_abort",
    "delta_sink",
    "error_payload",
    "generation_events",
    "sse_frame",
    "sse_generation",
    "stream_cancellation",
]
