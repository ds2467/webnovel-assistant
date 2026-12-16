"""A13 model gateway: one OpenAI-compatible provider, no model-switching UI.

Design constraints (from the 2.0 planning baseline):
  * Single technical-switch provider (DeepSeek by default), configurable
    base_url/model/credential; no author-facing model picker.
  * The API key never enters a log, a prompt, an HTTP response, or an artifact.
  * Failures are bounded: short timeout, at most two retries, then a typed error
    the caller degrades from. Prompt text is never logged.
  * Token/cost accounting is returned to the caller (A15) but derived locally
    from the response usage when present, otherwise a conservative estimate.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from app.llm_credentials import CredentialStore, ModelConfig
from app.models import BusinessRuleError, WorkbenchError

logger = logging.getLogger("writing_workbench")

# Transport returns (status_code, raw_response_body_bytes_or_str).
Transport = Callable[[str, dict, bytes, int], tuple[int, str]]


class LLMUnavailableError(WorkbenchError):
    """Provider unreachable / auth / rate limit after bounded retries."""

    def __init__(self, code: str, message: str):
        super().__init__(code, message, 502)


@dataclass(frozen=True)
class LLMRequest:
    messages: list[dict]  # [{"role": "system"|"user", "content": str}]
    temperature: float = 0.8
    max_tokens: int = 2048


@dataclass
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: int
    attempts: int
    estimated_cost_cny: float
    usage_reported: bool = True


@dataclass
class GatewayStats:
    """In-process rolling counters for A15 cost ledger display (no persistence)."""

    calls: int = 0
    failed_calls: int = 0
    total_tokens: int = 0
    estimated_cost_cny: float = 0.0
    last_error_code: str = ""

    def record(self, response: LLMResponse | None, error_code: str = "") -> None:
        self.calls += 1
        if response is None:
            self.failed_calls += 1
            self.last_error_code = error_code
            return
        self.total_tokens += response.total_tokens
        self.estimated_cost_cny = round(self.estimated_cost_cny + response.estimated_cost_cny, 6)


# Conservative default pricing (CNY per 1M tokens), only used when the provider
# does not echo usage. These are observable estimates, never a quoted price.
DEFAULT_INPUT_CNY_PER_M = 1.0
DEFAULT_OUTPUT_CNY_PER_M = 2.0


def estimate_tokens(text: str) -> int:
    """Rough CJK-aware token count: ~1 token/char for Chinese, ~4 chars/word."""

    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = len(text) - cjk
    return cjk + (max(1, other // 4) if other else 0)


def estimate_cost_cny(prompt_tokens: int, completion_tokens: int) -> float:
    return round(
        prompt_tokens / 1_000_000 * DEFAULT_INPUT_CNY_PER_M
        + completion_tokens / 1_000_000 * DEFAULT_OUTPUT_CNY_PER_M,
        6,
    )


def _default_transport(url: str, headers: dict, body: bytes, timeout: int) -> tuple[int, str]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


class ModelGateway:
    """Call the configured OpenAI-compatible chat endpoint with bounded retries."""

    def __init__(
        self,
        credentials: CredentialStore,
        transport: Transport | None = None,
        timeout: int = 25,
        max_attempts: int = 3,
        backoff: float = 0.4,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._credentials = credentials
        self._transport = transport or _default_transport
        self._timeout = timeout
        self._max_attempts = max_attempts
        self._backoff = backoff
        self._sleep = sleep
        self.stats = GatewayStats()

    def config_view(self) -> dict:
        """Return non-secret settings plus a masked key fingerprint."""

        config, _ = self._credentials.load()
        return {
            "provider": config.provider,
            "baseUrl": config.base_url,
            "model": config.model,
            "keyConfigured": self._credentials.has_key(),
            "keyLabel": self._credentials.masked_fingerprint(),
            "stats": {
                "calls": self.stats.calls,
                "failedCalls": self.stats.failed_calls,
                "totalTokens": self.stats.total_tokens,
                "estimatedCostCny": self.stats.estimated_cost_cny,
                "lastErrorCode": self.stats.last_error_code,
            },
        }

    def check_connection(self) -> dict:
        """A minimal, billable-free-ish connectivity probe (one short completion)."""

        try:
            response = self.generate(
                LLMRequest(
                    messages=[{"role": "user", "content": "只回复一个字：好"}],
                    temperature=0,
                    max_tokens=8,
                )
            )
            return {"ok": True, "latencyMs": response.latency_ms, "model": response.model}
        except LLMUnavailableError as exc:
            return {"ok": False, "code": exc.code, "message": str(exc)}

    def generate(self, request: LLMRequest) -> LLMResponse:
        config, api_key = self._credentials.load()
        if not api_key:
            raise BusinessRuleError("尚未配置模型密钥，无法生成草稿")
        self._validate(request)
        url = f"{config.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        body = json.dumps({
            "model": config.model,
            "messages": request.messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "stream": False,
        }).encode("utf-8")

        started = time.monotonic()
        last_code = "E_LLM_UNAVAILABLE"
        for attempt in range(1, self._max_attempts + 1):
            try:
                status, raw = self._transport(url, headers, body, self._timeout)
            except (urllib.error.URLError, TimeoutError, OSError):
                last_code = "E_LLM_TIMEOUT" if attempt == self._max_attempts else last_code
                self._maybe_backoff(attempt)
                continue

            if status == 200:
                prompt_chars = sum(len(str(m.get("content", ""))) for m in request.messages)
                response = self._parse_success(raw, config, started, attempt, prompt_chars)
                self.stats.record(response)
                return response

            if status in (401, 403):
                self.stats.record(None, "E_LLM_AUTH")
                raise LLMUnavailableError("E_LLM_AUTH", "模型密钥无效或无权限，请在设置中检查")
            if status == 429:
                last_code = "E_LLM_QUOTA_EXCEEDED"
                self._maybe_backoff(attempt)
                continue
            if 500 <= status < 600:
                last_code = "E_LLM_UNAVAILABLE"
                self._maybe_backoff(attempt)
                continue
            # 4xx other than auth/quota: bad request that retries won't fix.
            self.stats.record(None, "E_LLM_BAD_REQUEST")
            raise LLMUnavailableError("E_LLM_BAD_REQUEST", "模型请求被拒绝，请稍后重试")

        self.stats.record(None, last_code)
        if last_code == "E_LLM_QUOTA_EXCEEDED":
            raise LLMUnavailableError(last_code, "模型额度不足或被限流，请稍后重试")
        if last_code == "E_LLM_TIMEOUT":
            raise LLMUnavailableError(last_code, "模型响应超时，已重试仍不可用")
        raise LLMUnavailableError(last_code, "模型服务暂不可用，已重试仍失败")

    def _parse_success(
        self, raw: str, config: ModelConfig, started: float, attempt: int, prompt_chars: int
    ) -> LLMResponse:
        try:
            payload = json.loads(raw)
            text = payload["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            self.stats.record(None, "E_LLM_BAD_RESPONSE")
            raise LLMUnavailableError("E_LLM_BAD_RESPONSE", "模型返回内容无法解析") from exc
        if not isinstance(text, str) or not text.strip():
            self.stats.record(None, "E_LLM_EMPTY")
            raise LLMUnavailableError("E_LLM_EMPTY", "模型返回空内容")

        usage = payload.get("usage") if isinstance(payload, dict) else None
        usage_reported = isinstance(usage, dict)
        if usage_reported:
            prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
            completion_tokens = int(usage.get("completion_tokens", 0) or 0)
        else:
            prompt_tokens = 0
            completion_tokens = 0
        total = prompt_tokens + completion_tokens
        if not usage_reported:
            # Conservative fallback derived from what we actually sent/received.
            prompt_tokens = estimate_tokens("x" * prompt_chars)
            completion_tokens = estimate_tokens(text)
            total = prompt_tokens + completion_tokens

        return LLMResponse(
            text=text,
            model=config.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total,
            latency_ms=int((time.monotonic() - started) * 1000),
            attempts=attempt,
            estimated_cost_cny=estimate_cost_cny(prompt_tokens, completion_tokens),
            usage_reported=usage_reported,
        )

    def _validate(self, request: LLMRequest) -> None:
        if not request.messages:
            raise BusinessRuleError("模型请求缺少消息")
        if not (0 <= request.temperature <= 2):
            raise BusinessRuleError("温度参数超出范围")
        if not (1 <= request.max_tokens <= 16_000):
            raise BusinessRuleError("生成长度超出范围")

    def _maybe_backoff(self, attempt: int) -> None:
        if attempt < self._max_attempts:
            self._sleep(self._backoff * attempt)
