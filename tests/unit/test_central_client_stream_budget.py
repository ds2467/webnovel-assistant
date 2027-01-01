"""Wall-clock budget of a central SSE stream is separate from socket timeout."""

from __future__ import annotations

import json

import pytest

from app import central_client
from app.central_client import STREAM_TOTAL_BUDGET_SECONDS, CentralClient
from app.models import WorkbenchError


class _Clock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


class _StreamResponse:
    """Fake SSE response whose iteration advances a fake monotonic clock."""

    def __init__(self, lines: list[bytes], clock: _Clock, advance: float) -> None:
        self._lines = list(lines)
        self._clock = clock
        self._advance = advance
        self.headers = {"Content-Type": "text/event-stream"}
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self) -> bytes:
        if not self._lines:
            raise StopIteration
        self._clock.now += self._advance
        return self._lines.pop(0)

    def close(self) -> None:
        self.closed = True


class _Opener:
    def __init__(self, response: _StreamResponse) -> None:
        self.response = response

    def open(self, request, timeout=None):
        return self.response


def _stream_lines(text: str) -> list[bytes]:
    delta = json.dumps({"text": text}, ensure_ascii=False)
    done = json.dumps({"result": {"text": text, "totalTokens": 3}}, ensure_ascii=False)
    return [
        b": ping\n",
        b"event: delta\n",
        f"data: {delta}\n".encode(),
        b"\n",
        b"event: done\n",
        f"data: {done}\n".encode(),
        b"\n",
    ]


def _client(response: _StreamResponse, clock: _Clock, monkeypatch) -> CentralClient:
    monkeypatch.setattr(central_client, "_OPENER", _Opener(response))
    monkeypatch.setattr(central_client.time, "monotonic", clock)
    return CentralClient("http://central.test")


def test_steady_stream_may_outlast_the_socket_timeout(monkeypatch) -> None:
    """A slow model that keeps streaming must not be killed at the idle timeout."""

    clock = _Clock()
    response = _StreamResponse(_stream_lines("雨夜"), clock, advance=60.0)
    client = _client(response, clock, monkeypatch)
    deltas: list[str] = []

    # 7 lines * 60s = 420s of wall clock: beyond the 180s socket timeout,
    # inside the dedicated stream budget.
    result = client.ai_generate_stream(
        "token", "csrf", {"messages": []}, deltas.append, timeout=180.0
    )

    assert result["text"] == "雨夜"
    assert deltas == ["雨夜"]
    assert response.closed
    assert STREAM_TOTAL_BUDGET_SECONDS > 180.0


def test_stream_is_cut_off_once_the_total_budget_is_exhausted(monkeypatch) -> None:
    clock = _Clock()
    response = _StreamResponse(_stream_lines("雨夜"), clock, advance=200.0)
    client = _client(response, clock, monkeypatch)

    with pytest.raises(WorkbenchError) as excinfo:
        client.ai_generate_stream(
            "token", "csrf", {"messages": []}, lambda _text: None,
            timeout=30.0, total_timeout=300.0,
        )

    assert excinfo.value.code == "CENTRAL_TIMEOUT"
    assert excinfo.value.status_code == 504
    assert response.closed
