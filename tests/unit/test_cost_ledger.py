"""A15 persistent ledger: journaled totals, bounded entries, metadata only."""

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.llm_credentials import CredentialStore, ModelConfig
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import ConflictError, GrantKind, Platform, ProjectContext, WriteGrant
from app.storage.cost_ledger import COST_LEDGER_PATH
from app.use_cases.cost_ledger import CostLedgerService


def make_context(root: Path) -> ProjectContext:
    return ProjectContext(
        project_id=uuid4(), root=root, page_session_id=uuid4(), schema_version=1,
        platform=Platform.NONE,
        grant=WriteGrant(
            token="t", kind=GrantKind.PROJECT, root=root,
            created_at=datetime.now(timezone.utc),
        ),
    )


def record(service: CostLedgerService, root: Path, **overrides):
    values = dict(
        root=root, operation="draft", chapter_id="c-1", model="deepseek-chat",
        ok=True, latency_ms=120, prompt_tokens=100, completion_tokens=50,
        total_tokens=150, estimated_cost_cny=0.0002,
    )
    values.update(overrides)
    return service.record(**values)


def test_totals_and_entries_persist_across_service_instances(tmp_path):
    root = tmp_path / "作品"
    root.mkdir()
    service = CostLedgerService()
    record(service, root)
    record(service, root, operation="outline", chapter_id="c-2", total_tokens=40,
           prompt_tokens=30, completion_tokens=10, estimated_cost_cny=0.00005)
    record(service, root, operation="review", ok=False, error_code="E_LLM_AUTH",
           prompt_tokens=0, completion_tokens=0, total_tokens=0, estimated_cost_cny=0)

    ledger_path = root / COST_LEDGER_PATH
    assert ledger_path.is_file()
    saved = json.loads(ledger_path.read_text("utf-8"))
    assert saved["totals"]["calls"] == 3
    assert "estimatedCostCny" in saved["totals"]  # camelCase contract on disk

    fresh = CostLedgerService().view(make_context(root))
    assert fresh.totals.calls == 3
    assert fresh.totals.failed_calls == 1
    assert fresh.totals.last_error_code == "E_LLM_AUTH"
    assert fresh.totals.total_tokens == 190
    assert fresh.totals.estimated_cost_cny == pytest.approx(0.00025)
    assert set(fresh.totals.by_operation) == {"draft", "outline", "review"}
    assert fresh.totals.by_operation["review"].failed_calls == 1
    assert [e.operation for e in fresh.entries] == ["review", "outline", "draft"]  # newest first
    assert fresh.max_entries == 200
    assert fresh.dropped_entries == 0


def test_trimming_keeps_all_time_totals(tmp_path):
    root = tmp_path / "作品"
    root.mkdir()
    service = CostLedgerService(max_entries=2)
    for index in range(5):
        record(service, root, total_tokens=10 + index, prompt_tokens=6, completion_tokens=4 + index,
               estimated_cost_cny=0.0001)
    view = service.view(make_context(root))
    assert len(view.entries) == 2
    assert view.dropped_entries == 3
    assert view.totals.calls == 5
    assert view.totals.total_tokens == 10 + 11 + 12 + 13 + 14
    assert [e.chapter_id for e in view.entries] == ["c-1", "c-1"]


def test_corrupt_ledger_is_typed_conflict(tmp_path):
    root = tmp_path / "作品"
    (root / "12-索引").mkdir(parents=True)
    (root / COST_LEDGER_PATH).write_text("{not json", "utf-8")
    with pytest.raises(ConflictError):
        CostLedgerService().view(make_context(root))


def make_gateway(tmp_path: Path, responses):
    store = CredentialStore(tmp_path / "llm.json")
    store.save("sk-secret-key", ModelConfig.normalize(
        "deepseek", "https://api.deepseek.com/v1", "deepseek-chat"
    ))
    calls = {"n": 0}

    def transport(url, headers, body, timeout):
        index = calls["n"]
        calls["n"] += 1
        return responses[index] if index < len(responses) else responses[-1]

    gateway = ModelGateway(
        store, transport=transport, backoff=0, sleep=lambda _: None,
        ledger=CostLedgerService(),
    )
    return gateway


def ok_payload(text: str) -> tuple[int, str]:
    return 200, json.dumps({
        "choices": [{"message": {"content": text}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    })


def test_gateway_persists_success_and_failure_without_content(tmp_path):
    root = tmp_path / "作品"
    root.mkdir()
    gateway = make_gateway(tmp_path, [ok_payload("模型写出来的正文"), (401, "denied")])
    call = LLMCallContext(root=root, project_id="p1", operation="draft", chapter_id="c-1")

    gateway.generate(LLMRequest(
        messages=[{"role": "user", "content": "绝密提示词不应落盘"}], call=call,
    ))
    with pytest.raises(LLMUnavailableError) as exc:
        gateway.generate(LLMRequest(
            messages=[{"role": "user", "content": "第二次请求"}], call=call,
        ))
    assert exc.value.code == "E_LLM_AUTH"

    raw = (root / COST_LEDGER_PATH).read_text("utf-8")
    assert "绝密提示词不应落盘" not in raw
    assert "模型写出来的正文" not in raw
    assert "sk-secret-key" not in raw

    view = CostLedgerService().view(make_context(root))
    assert [entry.ok for entry in view.entries] == [False, True]
    assert view.entries[0].error_code == "E_LLM_AUTH"
    assert view.totals.calls == 2 and view.totals.failed_calls == 1
    assert view.totals.total_tokens == 15
    assert view.entries[1].prompt_tokens == 10 and view.entries[1].completion_tokens == 5


def test_gateway_without_project_call_does_not_write_ledger(tmp_path):
    root = tmp_path / "作品"
    root.mkdir()
    gateway = make_gateway(tmp_path, [ok_payload("x")])
    gateway.generate(LLMRequest(messages=[{"role": "user", "content": "hi"}]))
    assert not (root / COST_LEDGER_PATH).exists()


def test_ledger_write_failure_never_discards_billed_generation(tmp_path):
    root = tmp_path / "作品"
    (root / "12-索引").mkdir(parents=True)
    (root / COST_LEDGER_PATH).write_text("corrupt", "utf-8")
    gateway = make_gateway(tmp_path, [ok_payload("正文仍在")])
    call = LLMCallContext(root=root, project_id="p1", operation="continue", chapter_id="c-1")
    response = gateway.generate(LLMRequest(
        messages=[{"role": "user", "content": "hi"}], call=call,
    ))
    assert response.text == "正文仍在"
