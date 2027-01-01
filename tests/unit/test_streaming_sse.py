"""B1: SSE frame encoding, worker context binding and disconnect cancellation."""

from __future__ import annotations

import asyncio
import json
import threading
import time

import pytest

from app.models import BusinessRuleError
from app.streaming import (
    StreamCancelled,
    check_stream_abort,
    current_delta_sink,
    error_payload,
    generation_events,
    sse_frame,
    stream_cancellation,
)


def parse(frame: str) -> tuple[str, dict]:
    lines = [line for line in frame.strip().splitlines() if line]
    event = lines[0].removeprefix("event: ")
    data = json.loads(lines[1].removeprefix("data: "))
    return event, data


def test_sse_frame_is_single_line_json():
    frame = sse_frame("delta", {"text": "第一行\n第二行"})
    assert frame.startswith("event: delta\ndata: ")
    assert frame.endswith("\n\n")
    assert frame.count("\n\n") == 1
    assert "\n" not in frame[len("event: delta\ndata: "):-2]


def test_generation_events_streams_deltas_then_done_result():
    def run():
        sink = current_delta_sink()
        assert sink is not None
        sink("你")
        sink("好")
        return {"text": "你好", "totalTokens": 2}

    async def collect():
        return [frame async for frame in generation_events(run, heartbeat=1)]

    frames = asyncio.run(collect())
    assert [parse(f)[0] for f in frames] == ["delta", "delta", "done"]
    assert parse(frames[0])[1] == {"text": "你"}
    assert parse(frames[1])[1] == {"text": "好"}
    assert parse(frames[2])[1] == {"result": {"text": "你好", "totalTokens": 2}}


def test_generation_events_maps_workbench_error_to_error_frame():
    def run():
        raise BusinessRuleError("需确认发送本次上下文后才能生成草稿")

    async def collect():
        return [frame async for frame in generation_events(run, heartbeat=1)]

    frames = asyncio.run(collect())
    event, data = parse(frames[0])
    assert event == "error"
    assert data["message"] == "需确认发送本次上下文后才能生成草稿"
    assert data["status"] == 422
    assert data["code"]


def test_generation_events_hides_unexpected_error_details():
    def run():
        raise RuntimeError("secret path C:/private/db.sqlite")

    async def collect():
        return [frame async for frame in generation_events(run, heartbeat=1)]

    frames = asyncio.run(collect())
    event, data = parse(frames[0])
    assert event == "error"
    assert data["code"] == "INTERNAL_ERROR"
    assert data["status"] == 500
    assert "secret" not in data["message"]


def test_generation_events_emits_heartbeat_while_waiting():
    def run():
        time.sleep(0.25)
        return {"ok": True}

    async def collect():
        return [frame async for frame in generation_events(run, heartbeat=0.05)]

    frames = asyncio.run(collect())
    assert frames[0] == ": ping\n\n"
    assert parse(frames[-1])[0] == "done"


def test_closing_the_stream_cancels_the_worker_at_next_delta():
    cancelled_seen = threading.Event()
    delivered = {"count": 0}

    def run():
        sink = current_delta_sink()
        assert sink is not None
        for index in range(2000):
            try:
                sink(f"字{index}")
            except StreamCancelled:
                cancelled_seen.set()
                raise
            delivered["count"] += 1
            time.sleep(0.005)
        return {"ok": True}

    async def take_one():
        generator = generation_events(run, heartbeat=1)
        first = await generator.__anext__()
        await generator.aclose()
        return first

    first = asyncio.run(take_one())
    assert parse(first)[0] == "delta"
    assert cancelled_seen.wait(2.0)
    assert delivered["count"] < 2000


def test_error_payload_keeps_typed_workbench_errors():
    payload = error_payload(BusinessRuleError("温度参数超出范围"))
    assert payload["status"] == 422 and payload["message"] == "温度参数超出范围"


def test_check_stream_abort_raises_only_when_bound_event_is_set():
    """A silent model must still stop once the consumer disconnected."""

    check_stream_abort()

    abort = threading.Event()
    with stream_cancellation(abort):
        check_stream_abort()
        abort.set()
        with pytest.raises(StreamCancelled):
            check_stream_abort()

    check_stream_abort()
