"""Minimal stdlib HTTP client for the central account service."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid
from typing import Any
from urllib.parse import quote, urlencode

from app.models import WorkbenchError
from app.streaming import check_stream_abort
from app.upstream_guard import NoRedirectHandler

DEFAULT_TIMEOUT = 3.0
STATUS_TIMEOUT = 1.5
REVALIDATE_TIMEOUT = 1.5
# Hard cap for a non-streaming reply so a hostile or broken central node cannot
# exhaust local memory by answering with an unbounded body.
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
# Wall-clock budget for one streamed generation. The socket timeout passed to
# ``ai_generate_stream`` only bounds silence between bytes (a slow model that
# keeps streaming deltas is healthy); this separate, larger cap stops a stream
# that stays alive forever without ever delivering a terminal frame.
STREAM_TOTAL_BUDGET_SECONDS = 900.0
_OPENER = urllib.request.build_opener(NoRedirectHandler())


def _frame_status(value: Any) -> int:
    """Coerce an SSE error-frame status, falling back to 502 on bad input."""

    try:
        status = int(value)
    except (TypeError, ValueError):
        return 502
    return status if 100 <= status <= 599 else 502


class CentralClient:
    """Call the central service using the shared JSON API envelope."""

    def __init__(self, base_url: str, timeout: float = DEFAULT_TIMEOUT):
        self.base_url = (base_url or "").strip().rstrip("/")
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        token: str | None = None,
        csrf: str | None = None,
        timeout: float | None = None,
        extra_headers: dict | None = None,
    ) -> Any:
        if not self.base_url:
            raise WorkbenchError(
                "CENTRAL_UNAVAILABLE", "尚未配置中心服务地址，请联系管理员", 503
            )
        url = f"{self.base_url}{path}"
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if csrf:
            headers["X-CSRF-Token"] = csrf
        if extra_headers:
            headers.update(extra_headers)
        try:
            request = urllib.request.Request(url, data=data, headers=headers, method=method)
            effective_timeout = self.timeout if timeout is None else timeout
            with _OPENER.open(request, timeout=effective_timeout) as response:
                raw_bytes = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw_bytes) > MAX_RESPONSE_BYTES:
                raise WorkbenchError(
                    "CENTRAL_INVALID_RESPONSE", "中心服务返回的响应过大", 502
                )
            raw = raw_bytes.decode("utf-8")
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", errors="replace")
            message = "中心服务请求失败"
            code = "CENTRAL_REQUEST_FAILED"
            try:
                body = json.loads(raw)
                message = str(body.get("message") or message)
                code = str(body.get("code") or code)
            except (ValueError, AttributeError):
                pass
            raise WorkbenchError(code, message, error.code) from error
        except (ValueError, urllib.error.URLError, TimeoutError, OSError) as error:
            raise WorkbenchError(
                "CENTRAL_UNAVAILABLE",
                "无法连接中心服务，请检查网络或服务地址是否正确",
                503,
            ) from error
        try:
            body = json.loads(raw)
        except ValueError as error:
            raise WorkbenchError(
                "CENTRAL_INVALID_RESPONSE", "中心服务返回了无法识别的响应", 502
            ) from error
        if not isinstance(body, dict):
            raise WorkbenchError(
                "CENTRAL_INVALID_RESPONSE", "中心服务返回了无法识别的响应", 502
            )
        return body.get("data")

    def health(self, timeout: float | None = None) -> dict:
        return self._request(
            "GET", "/api/central/health", timeout=timeout or STATUS_TIMEOUT
        ) or {}

    def config(self, timeout: float | None = None) -> dict:
        return self._request(
            "GET", "/api/central/auth/config", timeout=timeout or STATUS_TIMEOUT
        ) or {}

    def setup(self, payload: dict) -> dict:
        return self._request("POST", "/api/central/auth/setup", payload) or {}

    def login(self, payload: dict) -> dict:
        return self._request("POST", "/api/central/auth/login", payload) or {}

    def register(self, payload: dict) -> dict:
        return self._request("POST", "/api/central/auth/register", payload) or {}

    def logout(self, token: str, csrf: str) -> None:
        self._request("POST", "/api/central/auth/logout", {}, token=token, csrf=csrf)

    def me(self, token: str, timeout: float | None = None) -> dict:
        return self._request(
            "GET", "/api/central/auth/me", token=token, timeout=timeout or REVALIDATE_TIMEOUT
        ) or {}

    def admin_ticket(self, token: str, csrf: str) -> dict:
        return (
            self._request(
                "POST", "/api/central/auth/admin-ticket", {}, token=token, csrf=csrf
            )
            or {}
        )

    def change_password(
        self, token: str, csrf: str, payload: dict
    ) -> dict:
        return (
            self._request(
                "POST", "/api/central/auth/password", payload, token=token, csrf=csrf
            )
            or {}
        )

    def report_stats(self, token: str, csrf: str, payload: dict) -> dict:
        return (
            self._request(
                "POST", "/api/central/client/stats", payload, token=token, csrf=csrf
            )
            or {}
        )

    def model_mine(self, token: str) -> dict:
        return self._request("GET", "/api/central/models/mine", token=token) or {}

    def request_model(self, token: str, csrf: str, channel_id: str) -> dict:
        return (
            self._request(
                "POST",
                "/api/central/models/requests",
                {"channelId": channel_id},
                token=token,
                csrf=csrf,
            )
            or {}
        )

    # --- B4: online skill marketplace ---------------------------------------

    def market_list(
        self,
        query: str = "",
        tag: str = "",
        sort: str = "hot",
        token: str | None = None,
    ) -> dict:
        params = urlencode({"query": query, "tag": tag, "sort": sort})
        return self._request(
            "GET", f"/api/central/market/packs?{params}", token=token
        ) or {}

    def market_detail(self, pack_id: str, token: str | None = None) -> dict:
        return self._request(
            "GET", f"/api/central/market/packs/{quote(pack_id, safe='')}", token=token
        ) or {}

    def market_publish(self, token: str, csrf: str, package: dict) -> dict:
        return self._request(
            "POST", "/api/central/market/packs", {"package": package},
            token=token, csrf=csrf,
        ) or {}

    def market_download(self, token: str, csrf: str, pack_id: str) -> dict:
        return self._request(
            "POST",
            f"/api/central/market/packs/{quote(pack_id, safe='')}/downloads",
            {},
            token=token,
            csrf=csrf,
        ) or {}

    def market_rate(
        self, token: str, csrf: str, pack_id: str, payload: dict
    ) -> dict:
        return self._request(
            "POST",
            f"/api/central/market/packs/{quote(pack_id, safe='')}/ratings",
            payload,
            token=token,
            csrf=csrf,
        ) or {}

    def market_unpublish(self, token: str, csrf: str, pack_id: str) -> dict:
        return self._request(
            "DELETE",
            f"/api/central/market/packs/{quote(pack_id, safe='')}",
            {},
            token=token,
            csrf=csrf,
        ) or {}

    def ai_generate(
        self,
        token: str,
        csrf: str,
        payload: dict,
        timeout: float = 90.0,
        idempotency_key: str | None = None,
    ) -> dict:
        key = (idempotency_key or "").strip() or uuid.uuid4().hex
        return (
            self._request(
                "POST",
                "/api/central/ai/generate",
                payload,
                token=token,
                csrf=csrf,
                timeout=timeout,
                extra_headers={"Idempotency-Key": key},
            )
            or {}
        )

    def ai_generate_stream(
        self,
        token: str,
        csrf: str,
        payload: dict,
        on_delta,
        timeout: float = 180.0,
        idempotency_key: str | None = None,
        total_timeout: float | None = None,
    ) -> dict:
        """POST the SSE gateway endpoint, forwarding deltas; returns the result.

        If the central service answers with a plain JSON envelope (older
        server or a non-streaming fallback) the whole text is forwarded once
        and the envelope's ``data`` is returned in the same shape.

        ``timeout`` is the socket inactivity timeout (silence between bytes);
        ``total_timeout`` is the separate wall-clock budget for the whole
        stream, defaulting to ``STREAM_TOTAL_BUDGET_SECONDS`` so a slow but
        steadily streaming generation is not cut off at the inactivity limit.
        """

        if not self.base_url:
            raise WorkbenchError(
                "CENTRAL_UNAVAILABLE", "尚未配置中心服务地址，请联系管理员", 503
            )
        key = (idempotency_key or "").strip() or uuid.uuid4().hex
        url = f"{self.base_url}/api/central/ai/generate/stream"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Accept": "text/event-stream",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
            "X-CSRF-Token": csrf,
            "Idempotency-Key": key,
        }
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        budget = STREAM_TOTAL_BUDGET_SECONDS if total_timeout is None else total_timeout
        deadline = time.monotonic() + max(budget, timeout)
        try:
            response = _OPENER.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            raise self._http_error(error) from error
        except (ValueError, urllib.error.URLError, TimeoutError, OSError) as error:
            raise WorkbenchError(
                "CENTRAL_UNAVAILABLE",
                "无法连接中心服务，请检查网络或服务地址是否正确",
                503,
            ) from error
        try:
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "text/event-stream" not in content_type:
                raw_bytes = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw_bytes) > MAX_RESPONSE_BYTES:
                    raise WorkbenchError(
                        "CENTRAL_INVALID_RESPONSE", "中心服务返回的响应过大", 502
                    )
                raw = raw_bytes.decode("utf-8", errors="replace")
                try:
                    body = json.loads(raw)
                except ValueError as error:
                    raise WorkbenchError(
                        "CENTRAL_INVALID_RESPONSE", "中心服务返回了无法识别的响应", 502
                    ) from error
                if not isinstance(body, dict):
                    raise WorkbenchError(
                        "CENTRAL_INVALID_RESPONSE", "中心服务返回了无法识别的响应", 502
                    )
                result = body.get("data")
                if isinstance(result, dict) and isinstance(result.get("text"), str):
                    on_delta(result["text"])
                return result or {}
            return self._read_stream(response, on_delta, deadline)
        finally:
            response.close()

    def _http_error(self, error: urllib.error.HTTPError) -> WorkbenchError:
        raw = error.read().decode("utf-8", errors="replace")
        message = "中心服务请求失败"
        code = "CENTRAL_REQUEST_FAILED"
        try:
            body = json.loads(raw)
            message = str(body.get("message") or message)
            code = str(body.get("code") or code)
        except (ValueError, AttributeError):
            pass
        return WorkbenchError(code, message, error.code)

    @staticmethod
    def _read_stream(response, on_delta, deadline: float) -> dict:
        event = ""
        result: dict | None = None
        for raw_line in response:
            # A heartbeat must not extend a cancelled or over-deadline stream.
            check_stream_abort()
            if time.monotonic() > deadline:
                raise WorkbenchError(
                    "CENTRAL_TIMEOUT", "中心服务响应超时，请稍后重试", 504
                )
            line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if not line:
                event = ""
                continue
            if line.startswith(":"):
                continue  # heartbeat comment
            if line.startswith("event:"):
                event = line[6:].strip()
                continue
            if not line.startswith("data:"):
                continue
            payload_text = line[5:].strip()
            if not payload_text:
                continue
            try:
                frame = json.loads(payload_text)
            except ValueError as error:
                raise WorkbenchError(
                    "CENTRAL_INVALID_RESPONSE", "中心服务返回了无法识别的响应", 502
                ) from error
            if not isinstance(frame, dict):
                continue
            if event == "delta":
                text = frame.get("text")
                if isinstance(text, str) and text:
                    on_delta(text)
            elif event == "done":
                done_result = frame.get("result")
                if isinstance(done_result, dict):
                    result = done_result
            elif event == "error":
                raise WorkbenchError(
                    str(frame.get("code") or "CENTRAL_REQUEST_FAILED"),
                    str(frame.get("message") or "中心服务请求失败"),
                    _frame_status(frame.get("status")),
                )
        if result is None:
            raise WorkbenchError(
                "CENTRAL_INVALID_RESPONSE", "中心服务返回了无法识别的响应", 502
            )
        return result


__all__ = ["CentralClient"]