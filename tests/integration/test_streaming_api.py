"""B1: local /generate/stream SSE routes — deltas, terminal frames, cancel."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import ModelGateway, estimate_cost_cny
from app.streaming import generation_events
from tests.integration.test_chapters_api import create_chapter, open_project

PIECES = ["他缓缓抽出长剑，", "声音很低。「别过来。」", "她停住了。"]
GENERATED = "".join(PIECES)
USAGE = {"prompt_tokens": 120, "completion_tokens": 40}


class FakeStreamTransport:
    def __init__(self):
        self.calls: list[dict] = []
        self.pieces = list(PIECES)
        self.usage: dict | None = dict(USAGE)
        self.fail_status: int | None = None
        self.piece_delay = 0.0

    def __call__(self, url, headers, body, timeout, on_data):
        self.calls.append({"url": url, "headers": headers, "body": json.loads(body), "timeout": timeout})
        if self.fail_status is not None:
            return self.fail_status
        for piece in self.pieces:
            if self.piece_delay:
                time.sleep(self.piece_delay)
            on_data(json.dumps({"choices": [{"delta": {"content": piece}}]}, ensure_ascii=False))
        if self.usage is not None:
            on_data(json.dumps({"choices": [], "usage": self.usage}))
        on_data("[DONE]")
        return 200


def parse_sse(body: str) -> list[tuple[str, dict]]:
    frames: list[tuple[str, dict]] = []
    for block in body.split("\n\n"):
        block = block.strip()
        if not block or block.startswith(":"):
            continue
        event = ""
        data = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        if event and data:
            frames.append((event, json.loads(data)))
    return frames


def configure(client: TestClient, base: Path, stream: FakeStreamTransport):
    store = CredentialStore(base / "llm.json")
    store.save("sk-test-key", ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"))
    client.app.state.credential_store = store
    gateway = ModelGateway(
        store,
        transport=lambda *a: (_ for _ in ()).throw(AssertionError("blocking transport must not be used")),
        stream_transport=stream,
        ledger=client.app.state.cost_ledger_service,
        backoff=0,
        sleep=lambda _: None,
    )
    client.app.state.model_gateway = gateway
    client.app.state.draft_service._gateway = gateway
    client.app.state.continue_service._gateway = gateway
    client.app.state.review_service._gateway = gateway
    client.app.state.outline_ai_service._gateway = gateway
    client.app.state.deflavor_service._gateway = gateway
    client.app.state.rewrite_service._gateway = gateway
    client.app.state.book_meta_service._gateway = gateway
    client.app.state.creative_service._gateway = gateway
    return gateway


def ledger(client: TestClient, headers: dict, pid: str) -> dict:
    response = client.get(f"/api/v1/projects/{pid}/cost-ledger", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def candidates(client: TestClient, headers: dict, pid: str, chapter_id: str) -> list:
    response = client.get(
        f"/api/v1/projects/{pid}/chapters/{chapter_id}/candidates", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_draft_stream_emits_deltas_done_and_books_exact_usage(
    client: TestClient, auth_headers, tmp_path: Path
):
    stream = FakeStreamTransport()
    configure(client, tmp_path, stream)
    project, headers = open_project(client, auth_headers, tmp_path / "作品流式")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-stream")
    before = client.get(f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers).json()["data"]["body"]

    response = client.post(
        f"/api/v1/projects/{pid}/draft/generate/stream",
        headers={**headers, "Idempotency-Key": "stream-draft-1"},
        json={
            "chapterId": chapter["id"],
            "instruction": "冷静克制",
            "maxChars": 800,
            "consentSendContext": True,
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers.get("x-accel-buffering") == "no"

    frames = parse_sse(response.text)
    assert [event for event, _ in frames] == ["delta", "delta", "delta", "done"]
    assert [data["text"] for _, data in frames[:-1]] == PIECES
    result = frames[-1][1]["result"]
    assert result["text"] == GENERATED
    assert result["totalTokens"] == 160
    assert result["estimatedCostCny"] == estimate_cost_cny(120, 40)
    assert result["candidateId"]
    assert result["truncated"] is False

    # Upstream was called in streaming mode with usage reporting requested.
    sent = stream.calls[0]
    assert sent["body"]["stream"] is True
    assert sent["body"]["stream_options"] == {"include_usage": True}

    # The candidate exists; the manuscript was never touched.
    stored = candidates(client, headers, pid, chapter["id"])
    assert len(stored) == 1
    assert stored[0]["candidate"]["source"] == "ai"
    after = client.get(f"/api/v1/projects/{pid}/chapters/{chapter['id']}", headers=headers).json()["data"]["body"]
    assert after == before

    # Cost ledger booked with the provider's exact final usage, not an estimate.
    view = ledger(client, headers, pid)
    assert view["totals"]["calls"] == 1
    assert view["totals"]["failedCalls"] == 0
    assert view["totals"]["promptTokens"] == 120
    assert view["totals"]["completionTokens"] == 40
    assert view["totals"]["totalTokens"] == 160
    assert view["entries"][0]["usageReported"] is True
    assert view["entries"][0]["estimatedCostCny"] == estimate_cost_cny(120, 40)


def test_draft_stream_without_consent_is_an_error_frame_and_stores_nothing(
    client: TestClient, auth_headers, tmp_path: Path
):
    stream = FakeStreamTransport()
    configure(client, tmp_path, stream)
    project, headers = open_project(client, auth_headers, tmp_path / "作品无同意")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-noconsent")

    response = client.post(
        f"/api/v1/projects/{pid}/draft/generate/stream",
        headers={**headers, "Idempotency-Key": "stream-noconsent"},
        json={"chapterId": chapter["id"], "maxChars": 800},
    )
    assert response.status_code == 200
    frames = parse_sse(response.text)
    assert len(frames) == 1
    event, data = frames[0]
    assert event == "error"
    assert data["status"] == 422
    assert "确认发送本次上下文" in data["message"]
    assert stream.calls == []
    assert candidates(client, headers, pid, chapter["id"]) == []
    assert ledger(client, headers, pid)["totals"]["calls"] == 0


def test_stream_route_requires_idempotency_header_and_write_csrf(
    client: TestClient, auth_headers, tmp_path: Path
):
    configure(client, tmp_path, FakeStreamTransport())
    project, headers = open_project(client, auth_headers, tmp_path / "作品头部校验")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-headers")

    missing_key = client.post(
        f"/api/v1/projects/{pid}/draft/generate/stream",
        headers=headers,
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert missing_key.status_code == 400
    assert missing_key.json()["code"] == "VALIDATION_FAILED"

    no_csrf = {k: v for k, v in headers.items() if k != "X-CSRF-Token"}
    rejected = client.post(
        f"/api/v1/projects/{pid}/draft/generate/stream",
        headers={**no_csrf, "Idempotency-Key": "no-csrf"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    assert rejected.status_code == 401


def test_draft_stream_upstream_failure_emits_error_frame_and_failed_ledger_entry(
    client: TestClient, auth_headers, tmp_path: Path
):
    stream = FakeStreamTransport()
    stream.fail_status = 500
    configure(client, tmp_path, stream)
    project, headers = open_project(client, auth_headers, tmp_path / "作品失败")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-fail")

    response = client.post(
        f"/api/v1/projects/{pid}/draft/generate/stream",
        headers={**headers, "Idempotency-Key": "stream-fail"},
        json={"chapterId": chapter["id"], "consentSendContext": True},
    )
    frames = parse_sse(response.text)
    assert [event for event, _ in frames] == ["error"]
    assert frames[0][1]["code"] == "E_LLM_UNAVAILABLE"
    assert frames[0][1]["status"] == 502
    assert candidates(client, headers, pid, chapter["id"]) == []
    assert len(stream.calls) == 3  # bounded retries
    view = ledger(client, headers, pid)
    assert view["totals"]["failedCalls"] == 1
    assert view["totals"]["calls"] == 1
    assert view["totals"]["totalTokens"] == 0


def test_cancelled_draft_stream_leaves_no_candidate_and_charges_partial_usage(
    client: TestClient, auth_headers, tmp_path: Path
):
    stream = FakeStreamTransport()
    stream.pieces = [f"第{i}句。" for i in range(40)]
    stream.usage = None
    stream.piece_delay = 0.005
    configure(client, tmp_path, stream)
    project, headers = open_project(client, auth_headers, tmp_path / "作品取消")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-cancel")
    page_token = headers["X-Page-Token"]
    context = client.app.state.project_service.context_for(UUID(pid), page_token, write=True)
    service = client.app.state.draft_service
    from app.models import DraftGenerateRequest

    payload = DraftGenerateRequest(chapterId=chapter["id"], maxChars=200, consentSendContext=True)

    def run():
        return service.generate(context, payload, "cancel-key-1")

    async def take_one_delta():
        generator = generation_events(run, heartbeat=1)
        first = await generator.__anext__()
        await generator.aclose()
        return first

    first = asyncio.run(take_one_delta())
    assert parse_sse(first)[0][0] == "delta"

    deadline = time.time() + 5
    view = None
    while time.time() < deadline:
        view = ledger(client, headers, pid)
        if view["totals"]["calls"] >= 1:
            break
        time.sleep(0.02)
    assert view is not None and view["totals"]["calls"] == 1
    assert view["totals"]["failedCalls"] == 0
    assert view["totals"]["totalTokens"] > 0  # partial text was billed
    assert view["entries"][0]["usageReported"] is False
    assert view["entries"][0]["estimatedCostCny"] > 0

    # Nothing half-finished was persisted; the same idempotency key can retry.
    assert candidates(client, headers, pid, chapter["id"]) == []
    stream.piece_delay = 0.0
    retry = client.post(
        f"/api/v1/projects/{pid}/draft/generate/stream",
        headers={**headers, "Idempotency-Key": "cancel-key-1"},
        json={
            "chapterId": chapter["id"],
            "maxChars": 200,
            "consentSendContext": True,
        },
    )
    frames = parse_sse(retry.text)
    assert frames[-1][0] == "done"
    assert len(candidates(client, headers, pid, chapter["id"])) == 1


def test_every_writing_generate_endpoint_has_a_stream_variant(client: TestClient):
    paths = {getattr(route, "path", "") for route in client.app.routes}
    expected = [
        "/api/v1/projects/{project_id}/draft/generate/stream",
        "/api/v1/projects/{project_id}/continue/generate/stream",
        "/api/v1/projects/{project_id}/review/generate/stream",
        "/api/v1/projects/{project_id}/outline-ai/generate/stream",
        "/api/v1/projects/{project_id}/deflavor/generate/stream",
        "/api/v1/projects/{project_id}/rewrite/generate/stream",
        "/api/v1/projects/{project_id}/book-meta/generate/stream",
        "/api/v1/projects/{project_id}/creative/generate/stream",
        "/api/v1/creative/studio/generate/stream",
        "/api/v1/book-analyses/{analysis_id}/generate/stream",
        "/api/v1/marketplace/skills/generate/stream",
    ]
    assert [path for path in expected if path not in paths] == []


def test_continue_stream_route_works(client: TestClient, auth_headers, tmp_path: Path):
    stream = FakeStreamTransport()
    configure(client, tmp_path, stream)
    project, headers = open_project(client, auth_headers, tmp_path / "作品续写")
    pid = project["projectId"]
    chapter = create_chapter(client, headers, pid, "ch-continue")
    response = client.post(
        f"/api/v1/projects/{pid}/continue/generate/stream",
        headers={**headers, "Idempotency-Key": "stream-continue-1"},
        json={
            "chapterId": chapter["id"],
            "maxChars": 400,
            "tailChars": 300,
            "consentSendContext": True,
        },
    )
    assert response.status_code == 200, response.text
    frames = parse_sse(response.text)
    assert [event for event, _ in frames] == ["delta", "delta", "delta", "done"]
    assert frames[-1][1]["result"]["text"] == GENERATED
    assert frames[-1][1]["result"]["candidateId"]
    assert len(candidates(client, headers, pid, chapter["id"])) == 1
