"""B1: streaming completions — deltas, usage accounting, retry/cancel rules."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import (
    LLMCallContext,
    LLMRequest,
    LLMResponse,
    LLMUnavailableError,
    ModelGateway,
    estimate_cost_cny,
)
from app.streaming import StreamCancelled, delta_sink


class FakeLedger:
    def __init__(self):
        self.records: list[dict] = []

    def check_budget(self, root):
        return None

    def record(self, **kwargs):
        self.records.append(kwargs)


class FakeStreamTransport:
    """Feeds pre-built SSE payloads to ``on_data`` and records each request."""

    def __init__(self, chunks=None, status: int = 200, statuses: list[int] | None = None):
        self.chunks = list(chunks or [])
        self.status = status
        self.statuses = list(statuses or [])
        self.calls: list[dict] = []
        self.delivered = 0

    def __call__(self, url, headers, body, timeout, on_data):
        self.calls.append({"url": url, "headers": headers, "body": json.loads(body), "timeout": timeout})
        if self.statuses:
            status = self.statuses.pop(0)
        else:
            status = self.status
        if status != 200:
            return status
        for chunk in self.chunks:
            self.delivered += 1
            on_data(chunk)
        return 200


def delta(text: str) -> str:
    return json.dumps({"choices": [{"delta": {"content": text}}]}, ensure_ascii=False)


def usage_chunk(prompt: int = 10, completion: int = 5) -> str:
    return json.dumps({"choices": [], "usage": {"prompt_tokens": prompt, "completion_tokens": completion}})


def make_gateway(tmp_path: Path, stream: FakeStreamTransport):
    store = CredentialStore(tmp_path / "c.json")
    store.save("sk-secret", ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"))
    ledger = FakeLedger()
    gw = ModelGateway(
        store,
        transport=lambda *a: (200, "{}"),
        stream_transport=stream,
        ledger=ledger,
        backoff=0,
        sleep=lambda _: None,
    )
    return gw, ledger


def call_ctx(tmp_path: Path) -> LLMCallContext:
    return LLMCallContext(root=tmp_path, project_id="p-1", operation="draft", chapter_id="c-1")


def test_stream_forwards_deltas_and_records_final_usage(tmp_path: Path):
    stream = FakeStreamTransport([delta("你"), delta("好"), delta("，世界"), usage_chunk(120, 40), "[DONE]"])
    gw, ledger = make_gateway(tmp_path, stream)
    seen: list[str] = []
    resp = gw.generate(LLMRequest(
        messages=[{"role": "user", "content": "续写"}],
        call=call_ctx(tmp_path),
        on_delta=seen.append,
    ))

    assert seen == ["你", "好", "，世界"]
    assert resp.text == "你好，世界"
    assert resp.prompt_tokens == 120 and resp.completion_tokens == 40
    assert resp.total_tokens == 160
    assert resp.usage_reported is True
    assert resp.estimated_cost_cny == estimate_cost_cny(120, 40)
    assert resp.finish_reason == "stop" or resp.finish_reason == ""
    assert stream.calls[0]["body"]["stream"] is True
    assert stream.calls[0]["body"]["stream_options"] == {"include_usage": True}
    assert stream.calls[0]["headers"]["Accept"] == "text/event-stream"
    assert len(ledger.records) == 1
    record = ledger.records[0]
    assert record["ok"] is True
    assert record["usage_reported"] is True
    assert record["total_tokens"] == 160
    assert record["estimated_cost_cny"] == estimate_cost_cny(120, 40)


def test_stream_without_usage_estimates_and_marks_unreported(tmp_path: Path):
    stream = FakeStreamTransport([delta("一二三"), delta("四五六"), "[DONE]"])
    gw, ledger = make_gateway(tmp_path, stream)
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "写"}], on_delta=lambda _: None))
    assert resp.text == "一二三四五六"
    assert resp.usage_reported is False
    assert resp.prompt_tokens > 0 and resp.completion_tokens == 6
    assert ledger.records == []  # no call context: stats only


def test_stream_falls_back_to_plain_json_completion(tmp_path: Path):
    body = json.dumps({
        "choices": [{"message": {"content": "整段正文。"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3},
    }, ensure_ascii=False)
    stream = FakeStreamTransport([body])
    gw, _ = make_gateway(tmp_path, stream)
    seen: list[str] = []
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "写"}], on_delta=seen.append))
    assert seen == ["整段正文。"]
    assert resp.text == "整段正文。"
    assert resp.total_tokens == 10


def test_stream_retries_once_without_stream_options_on_400(tmp_path: Path):
    stream = FakeStreamTransport([delta("好"), usage_chunk(1, 1), "[DONE]"], statuses=[400, 200])
    gw, _ = make_gateway(tmp_path, stream)
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "写"}], on_delta=lambda _: None))
    assert resp.text == "好"
    assert resp.attempts == 1
    assert len(stream.calls) == 2
    assert "stream_options" in stream.calls[0]["body"]
    assert "stream_options" not in stream.calls[1]["body"]


def test_stream_retries_on_500_before_any_delta(tmp_path: Path):
    stream = FakeStreamTransport([delta("重试成功"), "[DONE]"], statuses=[500, 200])
    gw, _ = make_gateway(tmp_path, stream)
    seen: list[str] = []
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "写"}], on_delta=seen.append))
    assert resp.text == "重试成功" and resp.attempts == 2
    assert seen == ["重试成功"]


def test_stream_fails_fast_when_interrupted_after_deltas(tmp_path: Path):
    stream = FakeStreamTransport([delta("前半"), delta("中段"), delta("尾")], statuses=[200])

    def drop_midway(url, headers, body, timeout, on_data):
        stream.calls.append(json.loads(body))
        on_data(delta("前半"))
        raise TimeoutError("connection dropped")

    gw, ledger = make_gateway(tmp_path, stream)
    gw._stream_transport = drop_midway
    seen: list[str] = []
    with pytest.raises(LLMUnavailableError) as exc:
        gw.generate(LLMRequest(
            messages=[{"role": "user", "content": "写"}],
            call=call_ctx(tmp_path),
            on_delta=seen.append,
        ))
    assert exc.value.code == "E_LLM_STREAM_INTERRUPTED"
    assert seen == ["前半"]
    assert len(ledger.records) == 1
    assert ledger.records[0]["ok"] is True
    assert ledger.records[0]["usage_reported"] is False
    assert ledger.records[0]["completion_tokens"] == 2  # "前半" was billed


def test_stream_cancel_via_context_sink_records_partial_and_stops(tmp_path: Path):
    stream = FakeStreamTransport([delta("一"), delta("二"), delta("三"), delta("四")])
    gw, ledger = make_gateway(tmp_path, stream)
    seen: list[str] = []

    def sink(text: str) -> None:
        seen.append(text)
        if len(seen) == 2:
            raise StreamCancelled()

    with pytest.raises(StreamCancelled):
        with delta_sink(sink):
            gw.generate(LLMRequest(messages=[{"role": "user", "content": "写"}], call=call_ctx(tmp_path)))

    assert seen == ["一", "二"]
    assert stream.delivered == 2  # upstream reading stopped immediately
    assert len(ledger.records) == 1
    record = ledger.records[0]
    assert record["ok"] is True
    assert record["usage_reported"] is False
    assert record["completion_tokens"] == 2
    assert record["total_tokens"] == record["prompt_tokens"] + record["completion_tokens"]
    assert record["estimated_cost_cny"] > 0


def test_stream_empty_answer_is_a_typed_failure(tmp_path: Path):
    stream = FakeStreamTransport(["[DONE]"])
    gw, ledger = make_gateway(tmp_path, stream)
    with pytest.raises(LLMUnavailableError) as exc:
        gw.generate(LLMRequest(
            messages=[{"role": "user", "content": "写"}],
            call=call_ctx(tmp_path),
            on_delta=lambda _: None,
        ))
    assert exc.value.code == "E_LLM_EMPTY"
    assert ledger.records[0]["ok"] is False
    assert ledger.records[0]["error_code"] == "E_LLM_EMPTY"


def test_stream_auth_error_is_not_retried(tmp_path: Path):
    stream = FakeStreamTransport(status=401)
    gw, ledger = make_gateway(tmp_path, stream)
    with pytest.raises(LLMUnavailableError) as exc:
        gw.generate(LLMRequest(messages=[{"role": "user", "content": "写"}], on_delta=lambda _: None))
    assert exc.value.code == "E_LLM_AUTH"
    assert len(stream.calls) == 1
    assert ledger.records == []


def test_no_sink_keeps_the_blocking_path(tmp_path: Path):
    store = CredentialStore(tmp_path / "c.json")
    store.save("sk-secret", ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"))
    bodies: list[dict] = []

    def transport(url, headers, body, timeout):
        bodies.append(json.loads(body))
        payload = {"choices": [{"message": {"content": "整段"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
        return 200, json.dumps(payload)

    stream = FakeStreamTransport()
    gw = ModelGateway(store, transport=transport, stream_transport=stream, backoff=0, sleep=lambda _: None)
    with delta_sink(None):
        resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "写"}]))
    assert resp.text == "整段"
    assert bodies[0]["stream"] is False
    assert stream.calls == []


class StreamingRemote:
    def __init__(self):
        self.seen: list[str] = []

    def config_view(self) -> dict:
        return {"provider": "central", "model": "中心模型", "keyConfigured": True}

    def generate(self, request: LLMRequest) -> LLMResponse:
        raise AssertionError("blocking path should not be used when a sink is present")

    def generate_stream(self, request: LLMRequest, sink) -> LLMResponse:
        for piece in ("远端", "流式"):
            self.seen.append(piece)
            sink(piece)
        return LLMResponse(
            text="远端流式", model="central-model", prompt_tokens=3, completion_tokens=2,
            total_tokens=5, latency_ms=12, attempts=1, estimated_cost_cny=0.0,
        )


def test_remote_stream_forwards_deltas_and_records_once(tmp_path: Path):
    store = CredentialStore(tmp_path / "c.json")
    ledger = FakeLedger()
    gw = ModelGateway(store, transport=lambda *a: (200, "{}"), ledger=ledger)
    remote = StreamingRemote()
    gw.set_remote(remote)
    seen: list[str] = []
    resp = gw.generate(LLMRequest(
        messages=[{"role": "user", "content": "写"}],
        call=call_ctx(tmp_path),
        on_delta=seen.append,
    ))
    assert seen == ["远端", "流式"]
    assert resp.text == "远端流式" and resp.total_tokens == 5
    assert len(ledger.records) == 1
    assert ledger.records[0]["ok"] is True
    assert ledger.records[0]["total_tokens"] == 5


def test_remote_cancel_after_delta_records_partial(tmp_path: Path):
    store = CredentialStore(tmp_path / "c.json")
    ledger = FakeLedger()
    gw = ModelGateway(store, transport=lambda *a: (200, "{}"), ledger=ledger)
    gw.set_remote(StreamingRemote())

    def sink(text: str) -> None:
        raise StreamCancelled()

    with pytest.raises(StreamCancelled):
        gw.generate(LLMRequest(
            messages=[{"role": "user", "content": "写"}],
            call=call_ctx(tmp_path),
            on_delta=sink,
        ))
    assert len(ledger.records) == 1
    assert ledger.records[0]["ok"] is True
    assert ledger.records[0]["usage_reported"] is False
    assert ledger.records[0]["completion_tokens"] > 0
