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
import math
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol
from uuid import uuid4

from app.llm_credentials import CredentialStore, ModelConfig
from app.model_compat import is_kimi_k3_model
from app.streaming import (
    DeltaSink,
    StreamCancelled,
    check_stream_abort,
    current_delta_sink,
)
from app.upstream_guard import NoRedirectHandler, validate_upstream_url
from app.models import (
    AIBudgetExceededError,
    BusinessRuleError,
    CostLedgerOperation,
    WorkbenchError,
)
from app.use_cases.cost_ledger import CostLedgerService

logger = logging.getLogger("writing_workbench")

# Transport returns (status_code, raw_response_body_bytes_or_str).
Transport = Callable[[str, dict, bytes, int], tuple[int, str]]
# Stream transport: POST ``body`` and hand every SSE ``data:`` payload (or the
# raw body when the provider ignored ``stream`` and answered with plain JSON)
# to ``on_data``; returns the HTTP status code.  Exiting early (``on_data``
# raising StreamCancelled) must close the upstream connection.
StreamTransport = Callable[[str, dict, bytes, int, Callable[[str], None]], int]


class LLMUnavailableError(WorkbenchError):
    """Provider unreachable / auth / rate limit after bounded retries."""

    def __init__(self, code: str, message: str):
        super().__init__(code, message, 502)


@dataclass(frozen=True)
class LLMCallContext:
    """Which project/operation a billable call belongs to (for the A15 ledger)."""

    root: Path
    project_id: str
    operation: CostLedgerOperation
    chapter_id: str | None = None


@dataclass(frozen=True)
class LLMRequest:
    messages: list[dict]  # [{"role": "system"|"user", "content": str}]
    temperature: float = 0.8
    max_tokens: int = 2048
    # Optional ledger tag: when present, the outcome is persisted per project.
    call: LLMCallContext | None = None
    # A request instance keeps one key across retries; new intentions get a new key.
    idempotency_key: str = field(default_factory=lambda: f"client-{uuid4().hex}")
    # Explicit streaming sink. Normally resolved from the worker-thread context
    # (see app.streaming.delta_sink); when either is set the provider is called
    # with stream=True and every text delta is forwarded as it arrives.
    on_delta: DeltaSink | None = field(default=None, repr=False, compare=False)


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
    # True when the provider stopped because it hit max_tokens: the text may end
    # mid-sentence. Callers decide whether to warn, reject or restrict adoption.
    truncated: bool = False
    finish_reason: str = ""


class RemoteGateway(Protocol):
    """Delegate used in client mode to reach the central metered AI gateway."""

    def generate(self, request: LLMRequest) -> LLMResponse: ...

    def config_view(self) -> dict: ...


@dataclass
class GatewayStats:
    """In-process rolling counters; durable per-project totals live in A15."""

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


def _token_count(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("Boolean token count")
    if isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()):
        raise ValueError("Non-finite or fractional token count")
    if isinstance(value, (int, float)) and value < 0:
        raise ValueError("Negative token count")
    count = int(value or 0)
    if count < 0:
        raise ValueError("Negative token count")
    return count


def parse_token_usage(usage: object) -> tuple[int, int, bool]:
    """Return prompt/completion counts and whether upstream usage is trustworthy."""

    if not isinstance(usage, dict):
        return 0, 0, False
    try:
        prompt = _token_count(usage.get("prompt_tokens", 0))
        completion = _token_count(usage.get("completion_tokens", 0))
    except (TypeError, ValueError, OverflowError):
        return 0, 0, False
    return prompt, completion, True


def default_stream_transport(
    url: str, headers: dict, body: bytes, timeout: int, on_data: Callable[[str], None]
) -> int:
    """Open one streaming chat completion and forward each SSE payload."""

    validate_upstream_url(url)
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(NoRedirectHandler())
    try:
        response = opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code
    try:
        if response.status != 200:
            return response.status
        content_type = (response.headers.get("Content-Type") or "").lower()
        if "text/event-stream" not in content_type:
            # The provider ignored stream=True and answered with one JSON body.
            on_data(response.read().decode("utf-8", "replace"))
            return 200
        for raw_line in response:
            # Poll cancellation on every line so a silent model cannot keep a
            # cancelled generation (and its billing) alive until the timeout.
            check_stream_abort()
            line = raw_line.decode("utf-8", "replace").strip()
            if not line or line.startswith(":"):
                continue
            if line.startswith("data:"):
                on_data(line[5:].strip())
        return 200
    finally:
        response.close()


def stream_chunk_piece(data: str, state: dict) -> str:
    """Extract the text delta from one stream payload; remember usage/finish."""

    if data == "[DONE]":
        return ""
    try:
        payload = json.loads(data)
    except ValueError as exc:
        raise LLMUnavailableError("E_LLM_BAD_RESPONSE", "模型返回内容无法解析") from exc
    if not isinstance(payload, dict):
        return ""
    usage = payload.get("usage")
    if isinstance(usage, dict):
        state["usage"] = usage
    piece = ""
    choices = payload.get("choices")
    if isinstance(choices, list):
        for choice in choices:
            if not isinstance(choice, dict):
                continue
            finish = choice.get("finish_reason")
            if isinstance(finish, str) and finish:
                state["finish_reason"] = finish
            delta = choice.get("delta")
            if isinstance(delta, dict) and isinstance(delta.get("content"), str):
                piece += delta["content"]
                continue
            # Non-stream fallback body: choices[0].message.content.
            message = choice.get("message")
            if isinstance(message, dict) and isinstance(message.get("content"), str):
                piece += message["content"]
    return piece


def _default_transport(url: str, headers: dict, body: bytes, timeout: int) -> tuple[int, str]:
    validate_upstream_url(url)
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(NoRedirectHandler())
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))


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
        ledger: CostLedgerService | None = None,
        stream_transport: StreamTransport | None = None,
    ):
        self._credentials = credentials
        self._transport = transport or _default_transport
        self._stream_transport = stream_transport or default_stream_transport
        self._timeout = timeout
        self._max_attempts = max_attempts
        self._backoff = backoff
        self._sleep = sleep
        self.stats = GatewayStats()
        self._ledger = ledger if ledger is not None else CostLedgerService()
        # One paid call per project at a time: the budget check, the provider
        # call and the ledger write must form a single critical section or two
        # concurrent calls could both pass a nearly exhausted cap.
        self._root_locks: dict[Path, threading.Lock] = {}
        self._root_locks_guard = threading.Lock()
        self._remote: RemoteGateway | None = None

    def set_remote(self, remote: RemoteGateway | None) -> None:
        """Route calls through a central gateway while keeping local ledger/quota."""

        self._remote = remote

    @property
    def remote_enabled(self) -> bool:
        return self._remote is not None

    def _root_lock(self, root: Path) -> threading.Lock:
        key = root.expanduser().resolve(strict=False)
        with self._root_locks_guard:
            lock = self._root_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._root_locks[key] = lock
            return lock

    def config_view(self) -> dict:
        """Return non-secret settings plus a masked key fingerprint."""

        stats = {
            "calls": self.stats.calls,
            "failedCalls": self.stats.failed_calls,
            "totalTokens": self.stats.total_tokens,
            "estimatedCostCny": self.stats.estimated_cost_cny,
            "lastErrorCode": self.stats.last_error_code,
        }
        if self._remote is not None:
            try:
                view = dict(self._remote.config_view())
            except Exception:  # noqa: BLE001 - settings view must stay renderable
                view = {
                    "provider": "central",
                    "baseUrl": "",
                    "model": "中心 AI 服务",
                    "keyConfigured": True,
                    "keyLabel": "中心共享通道（暂不可用）",
                    "profiles": [],
                    "activeProfileId": "",
                }
            view["stats"] = stats
            return view
        config, _ = self._credentials.load()
        profiles = self._credentials.profile_views()
        return {
            "provider": config.provider,
            "baseUrl": config.base_url,
            "model": config.model,
            "keyConfigured": self._credentials.has_key(),
            "keyLabel": self._credentials.masked_fingerprint(),
            "profiles": profiles["profiles"],
            "activeProfileId": profiles["activeProfileId"],
            "stats": stats,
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
        except WorkbenchError as exc:
            if self._remote is None:
                raise
            return {"ok": False, "code": exc.code, "message": str(exc)}

    def generate(self, request: LLMRequest) -> LLMResponse:
        # Streaming is opt-in per call: an explicit sink on the request, or the
        # one bound to the SSE worker thread that is running this generation.
        sink = request.on_delta or current_delta_sink()
        if self._remote is not None:
            self._validate(request)
            call = request.call
            if call is None:
                return self._generate_remote(request, sink)
            with self._root_lock(call.root):
                return self._generate_remote(request, sink)
        config, api_key = self._credentials.load()
        if not api_key:
            raise BusinessRuleError("尚未配置模型密钥，无法生成草稿")
        self._validate(request)
        call = request.call
        if call is None:
            return self._generate(request, config, api_key, sink)
        with self._root_lock(call.root):
            return self._generate(request, config, api_key, sink)

    def _generate_remote(self, request: LLMRequest, sink: DeltaSink | None = None) -> LLMResponse:
        assert self._remote is not None
        self._enforce_budget(request)
        started = time.monotonic()
        streamer = getattr(self._remote, "generate_stream", None)
        if sink is None or streamer is None:
            try:
                response = self._remote.generate(request)
            except LLMUnavailableError as exc:
                self._record(request, None, exc.code, _elapsed_ms(started), "")
                raise
            self._record(request, response, "", response.latency_ms, response.model)
            return response

        chunks: list[str] = []
        prompt_chars = sum(len(str(m.get("content", ""))) for m in request.messages)

        def tracked(text: str) -> None:
            chunks.append(text)
            sink(text)

        try:
            response = streamer(request, tracked)
        except StreamCancelled:
            if chunks:
                self._record_partial(request, chunks, prompt_chars, started, "central")
            raise
        except LLMUnavailableError as exc:
            if chunks:
                # Part of the answer was delivered and billed; charge it and
                # let the caller surface the interruption instead of retrying
                # into duplicated text.
                self._record_partial(request, chunks, prompt_chars, started, "central")
            else:
                self._record(request, None, exc.code, _elapsed_ms(started), "")
            raise
        self._record(request, response, "", response.latency_ms, response.model)
        return response

    def _generate(
        self,
        request: LLMRequest,
        config: ModelConfig,
        api_key: str,
        sink: DeltaSink | None = None,
    ) -> LLMResponse:
        if sink is not None:
            return self._generate_stream(request, config, api_key, sink)
        self._enforce_budget(request)
        url = f"{validate_upstream_url(config.base_url)}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        payload: dict[str, object] = {
            "model": config.model,
            "messages": request.messages,
            "max_tokens": request.max_tokens,
            "stream": False,
        }
        # Kimi K3 系列只接受固定温度，省略 temperature 让上游使用默认值。
        if not is_kimi_k3_model(config.model):
            payload["temperature"] = request.temperature
        body = json.dumps(payload).encode("utf-8")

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
                try:
                    response = self._parse_success(raw, config, started, attempt, prompt_chars)
                except LLMUnavailableError as exc:
                    self._record(request, None, exc.code, _elapsed_ms(started), config.model)
                    raise
                self._record(request, response, "", response.latency_ms, config.model)
                return response

            if status in (401, 403):
                self._record(request, None, "E_LLM_AUTH", _elapsed_ms(started), config.model)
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
            self._record(request, None, "E_LLM_BAD_REQUEST", _elapsed_ms(started), config.model)
            raise LLMUnavailableError("E_LLM_BAD_REQUEST", "模型请求被拒绝，请稍后重试")

        self._record(request, None, last_code, _elapsed_ms(started), config.model)
        if last_code == "E_LLM_QUOTA_EXCEEDED":
            raise LLMUnavailableError(last_code, "模型额度不足或被限流，请稍后重试")
        if last_code == "E_LLM_TIMEOUT":
            raise LLMUnavailableError(last_code, "模型响应超时，已重试仍不可用")
        raise LLMUnavailableError(last_code, "模型服务暂不可用，已重试仍失败")

    def _stream_body(self, request: LLMRequest, config: ModelConfig, include_usage: bool) -> bytes:
        payload: dict[str, object] = {
            "model": config.model,
            "messages": request.messages,
            "max_tokens": request.max_tokens,
            "stream": True,
        }
        if include_usage:
            # OpenAI-compatible final chunk carrying the exact billed usage.
            payload["stream_options"] = {"include_usage": True}
        # Kimi K3 系列只接受固定温度，省略 temperature 让上游使用默认值。
        if not is_kimi_k3_model(config.model):
            payload["temperature"] = request.temperature
        return json.dumps(payload).encode("utf-8")

    def _generate_stream(
        self, request: LLMRequest, config: ModelConfig, api_key: str, sink: DeltaSink
    ) -> LLMResponse:
        """Call the provider with stream=True and forward each delta to ``sink``.

        Accounting matches the blocking path: the final upstream usage chunk is
        the source of truth, and a conservative estimate is used only when the
        provider never reports usage.  A cancel/interrupt after text was
        delivered is charged from the delivered text (the provider billed it)
        and never retried, so the reader never sees duplicated prose.
        """

        self._enforce_budget(request)
        url = f"{validate_upstream_url(config.base_url)}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Authorization": f"Bearer {api_key}",
        }
        prompt_chars = sum(len(str(m.get("content", ""))) for m in request.messages)
        started = time.monotonic()
        last_code = "E_LLM_UNAVAILABLE"
        include_usage = True
        attempt = 0
        while attempt < self._max_attempts:
            attempt += 1
            body = self._stream_body(request, config, include_usage)
            chunks: list[str] = []
            state: dict = {"usage": None, "finish_reason": ""}

            def on_data(data: str, chunks=chunks, state=state) -> None:
                piece = stream_chunk_piece(data, state)
                if piece:
                    chunks.append(piece)
                    sink(piece)

            try:
                status = self._stream_transport(url, headers, body, self._timeout, on_data)
            except StreamCancelled:
                if chunks:
                    self._record_partial(request, chunks, prompt_chars, started, config.model)
                raise
            except LLMUnavailableError as exc:
                # Malformed stream payload; nothing reliable was delivered.
                if chunks:
                    self._record_partial(request, chunks, prompt_chars, started, config.model)
                else:
                    self._record(request, None, exc.code, _elapsed_ms(started), config.model)
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if chunks:
                    self._record_partial(request, chunks, prompt_chars, started, config.model)
                    raise LLMUnavailableError(
                        "E_LLM_STREAM_INTERRUPTED", "模型连接中断，生成未完成，请重试"
                    ) from None
                last_code = "E_LLM_TIMEOUT" if attempt == self._max_attempts else last_code
                self._maybe_backoff(attempt)
                continue

            if status == 400 and include_usage:
                # Older OpenAI-compatible gateways reject stream_options; retry
                # the same attempt once without it before giving up.
                include_usage = False
                attempt -= 1
                continue
            if status == 200:
                text = "".join(chunks)
                if not text.strip():
                    self._record(
                        request, None, "E_LLM_EMPTY", _elapsed_ms(started), config.model
                    )
                    raise LLMUnavailableError("E_LLM_EMPTY", "模型返回空内容")
                prompt_tokens, completion_tokens, usage_reported = parse_token_usage(
                    state.get("usage")
                )
                if not usage_reported:
                    prompt_tokens = estimate_tokens("x" * prompt_chars)
                    completion_tokens = estimate_tokens(text)
                total = prompt_tokens + completion_tokens
                finish_reason = state.get("finish_reason") or ""
                response = LLMResponse(
                    text=text,
                    model=config.model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total,
                    latency_ms=_elapsed_ms(started),
                    attempts=attempt,
                    estimated_cost_cny=estimate_cost_cny(prompt_tokens, completion_tokens),
                    usage_reported=usage_reported,
                    truncated=finish_reason == "length",
                    finish_reason=finish_reason if isinstance(finish_reason, str) else "",
                )
                self._record(request, response, "", response.latency_ms, config.model)
                return response

            if chunks:
                # Text already reached the reader: fail fast instead of
                # retrying into duplicated output.
                self._record_partial(request, chunks, prompt_chars, started, config.model)
                raise LLMUnavailableError(
                    "E_LLM_STREAM_INTERRUPTED", "模型连接中断，生成未完成，请重试"
                )
            if status in (401, 403):
                self._record(request, None, "E_LLM_AUTH", _elapsed_ms(started), config.model)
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
            self._record(request, None, "E_LLM_BAD_REQUEST", _elapsed_ms(started), config.model)
            raise LLMUnavailableError("E_LLM_BAD_REQUEST", "模型请求被拒绝，请稍后重试")

        self._record(request, None, last_code, _elapsed_ms(started), config.model)
        if last_code == "E_LLM_QUOTA_EXCEEDED":
            raise LLMUnavailableError(last_code, "模型额度不足或被限流，请稍后重试")
        if last_code == "E_LLM_TIMEOUT":
            raise LLMUnavailableError(last_code, "模型响应超时，已重试仍不可用")
        raise LLMUnavailableError(last_code, "模型服务暂不可用，已重试仍失败")

    def _record_partial(
        self,
        request: LLMRequest,
        chunks: list[str],
        prompt_chars: int,
        started: float,
        model: str,
    ) -> None:
        """Charge the tokens a cancelled/interrupted stream already consumed.

        The provider bills whatever it generated before the connection closed,
        so the ledger records an estimated (never zero) cost, flagged as not
        usage-reported, as a completed call rather than a failed one.
        """

        text = "".join(chunks)
        prompt_tokens = estimate_tokens("x" * prompt_chars)
        completion_tokens = estimate_tokens(text)
        partial = LLMResponse(
            text=text,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            latency_ms=_elapsed_ms(started),
            attempts=1,
            estimated_cost_cny=estimate_cost_cny(prompt_tokens, completion_tokens),
            usage_reported=False,
        )
        self._record(request, partial, "", partial.latency_ms, model)

    def _enforce_budget(self, request: LLMRequest) -> None:
        """Block a paid call once the project's daily/monthly cap is reached.

        The guard fails open when the ledger itself is unreadable: the existing
        contract is that a ledger problem never discards a billed result, and a
        corrupt ledger cannot express a budget. A reached cap raises before any
        transport attempt and is not recorded as a failed model call.
        """

        call = request.call
        if call is None:
            return
        try:
            self._ledger.check_budget(call.root)
        except AIBudgetExceededError:
            raise
        except Exception as exc:
            logger.warning("ai budget check skipped error=%s", type(exc).__name__)

    def _record(
        self,
        request: LLMRequest,
        response: LLMResponse | None,
        error_code: str,
        latency_ms: int,
        model: str,
    ) -> None:
        """Update in-process counters and persist the outcome to the A15 ledger."""

        self.stats.record(response, error_code)
        call = request.call
        if call is None:
            return
        try:
            self._ledger.record(
                root=call.root,
                operation=call.operation,
                chapter_id=call.chapter_id,
                model=(response.model if response is not None else model),
                ok=response is not None,
                error_code=error_code,
                latency_ms=latency_ms,
                prompt_tokens=response.prompt_tokens if response is not None else 0,
                completion_tokens=response.completion_tokens if response is not None else 0,
                total_tokens=response.total_tokens if response is not None else 0,
                estimated_cost_cny=response.estimated_cost_cny if response is not None else 0.0,
                usage_reported=response.usage_reported if response is not None else True,
                attempts=response.attempts if response is not None else 1,
            )
        except Exception as exc:  # accounting is best-effort; the billed result stands
            logger.warning("cost ledger record failed error=%s", type(exc).__name__)

    def _parse_success(
        self, raw: str, config: ModelConfig, started: float, attempt: int, prompt_chars: int
    ) -> LLMResponse:
        try:
            payload = json.loads(raw)
            choice = payload["choices"][0]
            text = choice["message"]["content"]
            finish_reason = choice.get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMUnavailableError("E_LLM_BAD_RESPONSE", "模型返回内容无法解析") from exc
        if not isinstance(text, str) or not text.strip():
            raise LLMUnavailableError("E_LLM_EMPTY", "模型返回空内容")

        usage = payload.get("usage") if isinstance(payload, dict) else None
        prompt_tokens, completion_tokens, usage_reported = parse_token_usage(usage)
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
            latency_ms=_elapsed_ms(started),
            attempts=attempt,
            estimated_cost_cny=estimate_cost_cny(prompt_tokens, completion_tokens),
            usage_reported=usage_reported,
            truncated=finish_reason == "length",
            finish_reason=finish_reason if isinstance(finish_reason, str) else "",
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
