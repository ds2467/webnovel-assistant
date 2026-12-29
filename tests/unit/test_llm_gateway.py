"""A13/A15: bounded retries, typed errors, token accounting, no secret logging."""

import json
from pathlib import Path

import pytest

from app.llm_gateway import (
    LLMRequest,
    LLMUnavailableError,
    ModelGateway,
    estimate_cost_cny,
    estimate_tokens,
)
from app.llm_credentials import CredentialStore, ModelConfig
from app.models import BusinessRuleError


def make_gateway(tmp_path, responses, timeout=25):
    store = CredentialStore(tmp_path / "c.json")
    store.save("sk-secret", ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"))
    calls = {"n": 0}

    def transport(url, headers, body, to):
        i = calls["n"]
        calls["n"] += 1
        status, payload = responses[i] if i < len(responses) else responses[-1]
        return status, payload

    gw = ModelGateway(store, transport=transport, timeout=timeout, backoff=0, sleep=lambda _: None)
    return gw, calls


def ok_payload(text="写好的一段正文。", usage=True):
    data = {"choices": [{"message": {"content": text}}]}
    if usage:
        data["usage"] = {"prompt_tokens": 100, "completion_tokens": 50}
    return json.dumps(data)


def test_success_with_usage_and_accounting(tmp_path):
    gw, calls = make_gateway(tmp_path, [(200, ok_payload())])
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "续写"}]))
    assert resp.text == "写好的一段正文。"
    assert resp.total_tokens == 150
    assert resp.usage_reported is True
    assert resp.attempts == 1
    assert resp.estimated_cost_cny == estimate_cost_cny(100, 50)
    assert gw.stats.calls == 1 and gw.stats.total_tokens == 150
    assert calls["n"] == 1


def test_success_without_usage_uses_estimate(tmp_path):
    gw, _ = make_gateway(tmp_path, [(200, ok_payload(usage=False))])
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "你好"}]))
    assert resp.usage_reported is False
    assert resp.total_tokens > 0


def test_malformed_usage_falls_back_to_estimates(tmp_path):
    payload = json.dumps({
        "choices": [{"message": {"content": "写好的一段正文。"}}],
        "usage": {"prompt_tokens": "很多", "completion_tokens": None},
    })
    gw, _ = make_gateway(tmp_path, [(200, payload)])
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "续写"}]))
    assert resp.text == "写好的一段正文。"
    assert resp.usage_reported is False
    assert resp.total_tokens > 0


def test_negative_and_infinite_usage_falls_back_to_estimates(tmp_path):
    for usage in (
        {"prompt_tokens": -100, "completion_tokens": 50},
        {"prompt_tokens": float("inf"), "completion_tokens": 50},
        {"prompt_tokens": 100, "completion_tokens": float("inf")},
        {"prompt_tokens": -0.5, "completion_tokens": 50},
    ):
        payload = json.dumps({
            "choices": [{"message": {"content": "写好的一段正文。"}}],
            "usage": usage,
        })
        gw, _ = make_gateway(tmp_path, [(200, payload)])
        resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "续写"}]))
        assert resp.usage_reported is False
        assert resp.prompt_tokens > 0
        assert resp.completion_tokens > 0
        assert resp.total_tokens > 0
        assert resp.estimated_cost_cny >= 0


def test_retry_on_500_then_success(tmp_path):
    gw, calls = make_gateway(tmp_path, [(500, "err"), (200, ok_payload())])
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "x"}]))
    assert resp.attempts == 2
    assert calls["n"] == 2


def test_auth_error_is_not_retried(tmp_path):
    gw, calls = make_gateway(tmp_path, [(401, "bad")])
    with pytest.raises(LLMUnavailableError) as e:
        gw.generate(LLMRequest(messages=[{"role": "user", "content": "x"}]))
    assert e.value.code == "E_LLM_AUTH"
    assert calls["n"] == 1


def test_quota_exhausted_after_retries(tmp_path):
    gw, calls = make_gateway(tmp_path, [(429, "rate")])
    with pytest.raises(LLMUnavailableError) as e:
        gw.generate(LLMRequest(messages=[{"role": "user", "content": "x"}]))
    assert e.value.code == "E_LLM_QUOTA_EXCEEDED"
    assert calls["n"] == 3


def test_no_key_raises_business_error(tmp_path):
    store = CredentialStore(tmp_path / "empty.json")
    gw = ModelGateway(store, transport=lambda *a: (200, ok_payload()))
    with pytest.raises(BusinessRuleError):
        gw.generate(LLMRequest(messages=[{"role": "user", "content": "x"}]))


def test_finish_reason_length_marks_response_truncated(tmp_path):
    payload = json.dumps({
        "choices": [{"message": {"content": "半句话"}, "finish_reason": "length"}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
    })
    gw, _ = make_gateway(tmp_path, [(200, payload)])
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "续写"}]))
    assert resp.truncated is True
    assert resp.finish_reason == "length"


def test_missing_or_stop_finish_reason_is_not_truncated(tmp_path):
    gw, _ = make_gateway(tmp_path, [(200, ok_payload())])
    resp = gw.generate(LLMRequest(messages=[{"role": "user", "content": "续写"}]))
    assert resp.truncated is False
    assert resp.finish_reason == ""

    stopped = json.dumps({
        "choices": [{"message": {"content": "完整一句。"}, "finish_reason": "stop"}],
    })
    gw2, _ = make_gateway(tmp_path, [(200, stopped)])
    resp2 = gw2.generate(LLMRequest(messages=[{"role": "user", "content": "续写"}]))
    assert resp2.truncated is False
    assert resp2.finish_reason == "stop"


def test_estimate_tokens_cjk():
    assert estimate_tokens("你好世界") == 4
    assert estimate_tokens("hello world") >= 1


def test_kimi_k3_omits_temperature_case_insensitively_in_personal_mode(tmp_path):
    bodies = []

    def transport(url, headers, body, timeout):
        bodies.append(json.loads(body))
        return 200, ok_payload()

    store = CredentialStore(tmp_path / "kimi.json")
    store.save(
        "sk-secret",
        ModelConfig.normalize(
            "compatible", "https://ark.example.test/api/v3", "Kimi-K3-2-Flash-261221"
        ),
    )
    gw = ModelGateway(store, transport=transport, backoff=0, sleep=lambda _: None)
    gw.generate(LLMRequest(messages=[{"role": "user", "content": "续写"}], temperature=0.9))
    assert bodies[-1]["model"] == "Kimi-K3-2-Flash-261221"
    assert "temperature" not in bodies[-1]

    # 普通模型仍携带用户设定温度
    store.save(
        "sk-secret",
        ModelConfig.normalize("deepseek", "https://api.deepseek.com/v1", "deepseek-chat"),
    )
    gw.generate(LLMRequest(messages=[{"role": "user", "content": "续写"}], temperature=0.9))
    assert bodies[-1]["temperature"] == 0.9
