"""M1-01 语音转写客户端：调用 Dify 内置语音转文字接口（工作空间默认 STT 模型）。

接口：POST {dify_base_url_normalized}/audio-to-text，multipart（file + user），
返回 {"text": "..."}；官方支持 mp3/mp4/mpeg/mpga/m4a/wav/webm，大小上限以 Dify 实例为准
（官方文档 15MB；本服务默认限制 10MB）。转写后的文本再由 EX-02 抽取工作流做 LLM 字段抽取。
"""
from __future__ import annotations

import mimetypes
import time
from dataclasses import dataclass

import httpx

from backend.zenan_service.config import Settings


@dataclass
class AsrResult:
    transcript: str
    language: str | None = None
    model: str | None = None
    latency_ms: int = 0


class AsrError(Exception):
    def __init__(self, message: str, *, code: str = "asr_failed", http_status: int = 502):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


class DifyAsrClient:
    """调用 Dify /audio-to-text；失败抛 AsrError，由服务层转明确错误。"""

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None):
        self.settings = settings
        self._http = http_client

    def transcribe(self, content: bytes, filename: str, *, operator_id: str | None = None) -> AsrResult:
        started = time.perf_counter()
        base = self.settings.dify_base_url_normalized
        key = self.settings.asr_api_key
        if not base or not key:
            raise AsrError(
                "ASR 未配置：请先在 .env 配置 DIFY_BASE_URL 与 DIFY_API_KEY_ZENAN_ASR"
                "（Dify 工作空间需已配置默认语音转文字模型）",
                code="not_configured",
                http_status=503,
            )
        user = f"zenan-voice-{operator_id or 'system'}"
        headers = {"Authorization": f"Bearer {key}"}
        mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        url = f"{base}/audio-to-text"
        try:
            if self._http is not None:
                resp = self._http.post(
                    url,
                    headers=headers,
                    files={"file": (filename, content, mime)},
                    data={"user": user},
                    timeout=self.settings.asr_timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self.settings.asr_timeout_seconds) as client:
                    resp = client.post(url, headers=headers, files={"file": (filename, content, mime)}, data={"user": user})
        except httpx.TimeoutException as exc:
            raise AsrError("Dify 语音转文字调用超时", code="timeout") from exc
        except httpx.HTTPError as exc:
            raise AsrError(f"Dify 语音转文字网络异常: {exc}", code="network") from exc
        latency = int((time.perf_counter() - started) * 1000)
        if resp.status_code != 200:
            raise AsrError(
                f"Dify 语音转文字返回 HTTP {resp.status_code}: {resp.text[:200]}",
                code=f"http_{resp.status_code}",
            )
        try:
            body = resp.json()
        except ValueError as exc:
            raise AsrError("Dify 语音转文字返回不是 JSON", code="bad_response") from exc
        text = body.get("text") if isinstance(body, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise AsrError("Dify 语音转文字未返回 text", code="bad_response")
        model = body.get("model") if isinstance(body, dict) else None
        return AsrResult(
            transcript=text.strip(),
            language=None,
            model=str(model or self.settings.asr_app_name),
            latency_ms=latency,
        )
