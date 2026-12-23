"""Minimal stdlib HTTP client for the central account service."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from app.models import WorkbenchError


class CentralClient:
    """Call the central service using the shared JSON API envelope."""

    def __init__(self, base_url: str, timeout: float = 10.0):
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
        try:
            request = urllib.request.Request(url, data=data, headers=headers, method=method)
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                raw = response.read().decode("utf-8")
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

    def health(self) -> dict:
        return self._request("GET", "/api/central/health") or {}

    def config(self) -> dict:
        return self._request("GET", "/api/central/auth/config") or {}

    def setup(self, payload: dict) -> dict:
        return self._request("POST", "/api/central/auth/setup", payload) or {}

    def login(self, payload: dict) -> dict:
        return self._request("POST", "/api/central/auth/login", payload) or {}

    def register(self, payload: dict) -> dict:
        return self._request("POST", "/api/central/auth/register", payload) or {}

    def logout(self, token: str, csrf: str) -> None:
        self._request("POST", "/api/central/auth/logout", {}, token=token, csrf=csrf)

    def me(self, token: str) -> dict:
        return self._request("GET", "/api/central/auth/me", token=token) or {}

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

    def ai_generate(
        self, token: str, csrf: str, payload: dict, timeout: float = 90.0
    ) -> dict:
        return (
            self._request(
                "POST",
                "/api/central/ai/generate",
                payload,
                token=token,
                csrf=csrf,
                timeout=timeout,
            )
            or {}
        )


__all__ = ["CentralClient"]