"""M1-02 抽取 LLM 通道：调用 Dify 工作流 EX-02_profile_extract（blocking 模式）。"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from backend.zenan_service.config import Settings
from backend.zenan_service.services.profile_fields import FIELD_ORDER


@dataclass
class LlmExtractResult:
    fields: dict[str, Any] = field(default_factory=dict)
    model: str = ""
    error: str | None = None
    error_message: str | None = None
    latency_ms: int = 0
    raw_text: str = ""


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S | re.I)
    if m:
        return m.group(1).strip()
    return text


def parse_llm_json(raw_text: str) -> dict[str, Any] | None:
    """尽力从 LLM 文本中取第一个 JSON 对象（去 markdown 代码块/前后废话）。"""
    text = _strip_code_fence(raw_text)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        parsed = None
        if start >= 0:
            depth = 0
            in_string = False
            escape = False
            for i in range(start, len(text)):
                ch = text[i]
                if in_string:
                    if escape:
                        escape = False
                    elif ch == "\\":
                        escape = True
                    elif ch == '"':
                        in_string = False
                    continue
                if ch == '"':
                    in_string = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            parsed = json.loads(text[start : i + 1])
                        except json.JSONDecodeError:
                            parsed = None
                        break
    if isinstance(parsed, dict):
        return parsed
    return None


class DifyExtractClient:
    """Dify 工作流调用；任何失败都不抛异常，由上层降级为规则结果。"""

    app_type = "extract"

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None):
        self.settings = settings
        self._http = http_client

    def extract(self, text: str, *, operator_id: str | None = None) -> LlmExtractResult:
        started = time.perf_counter()
        base = self.settings.dify_base_url_normalized
        key = self.settings.extract_api_key
        if not base or not key:
            return LlmExtractResult(error="not_configured", error_message="未配置 Dify 抽取应用地址或 Key", latency_ms=0)

        truncated = text[: max(self.settings.extract_max_chars, 0)]
        payload = {
            "inputs": {
                "text": truncated,
                "fields_hint": "、".join(FIELD_ORDER),
            },
            "response_mode": "blocking",
            "user": f"zenan-extract-{operator_id or 'system'}",
        }
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        url = f"{base}/workflows/run"

        try:
            if self._http is not None:
                resp = self._http.post(url, json=payload, headers=headers, timeout=self.settings.extract_timeout_seconds)
            else:
                with httpx.Client(timeout=self.settings.extract_timeout_seconds) as client:
                    resp = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException:
            return self._fail("timeout", "Dify 抽取工作流调用超时", started)
        except httpx.HTTPError as exc:
            return self._fail("network", f"Dify 抽取工作流网络异常: {exc}", started)

        latency = int((time.perf_counter() - started) * 1000)
        if resp.status_code != 200:
            return LlmExtractResult(
                error=f"http_{resp.status_code}",
                error_message=f"Dify 抽取工作流返回 HTTP {resp.status_code}: {resp.text[:200]}",
                latency_ms=latency,
            )
        try:
            body = resp.json()
        except ValueError:
            return LlmExtractResult(error="bad_response", error_message="Dify 抽取工作流返回不是 JSON", latency_ms=latency)
        if not isinstance(body, dict):
            return LlmExtractResult(error="bad_response", error_message="Dify 抽取工作流返回结构异常", latency_ms=latency)
        data = body.get("data") or {}
        if not isinstance(data, dict) or data.get("status") != "succeeded":
            err = body.get("message") or (data.get("error") if isinstance(data, dict) else None) or "工作流执行失败"
            return LlmExtractResult(error="workflow_failed", error_message=str(err)[:300], latency_ms=latency)
        outputs = data.get("outputs") or {}
        if not isinstance(outputs, dict):
            return LlmExtractResult(error="bad_response", error_message="Dify 抽取工作流 outputs 结构异常", latency_ms=latency)
        raw = outputs.get("extraction_result")
        if raw is None:
            raw = outputs.get("result", outputs.get("extraction"))
        if raw is None:
            return LlmExtractResult(error="bad_response", error_message="Dify 抽取工作流缺少 extraction_result 输出", latency_ms=latency)
        if isinstance(raw, str):
            parsed = parse_llm_json(raw)
            if parsed is None:
                return LlmExtractResult(
                    error="invalid_json",
                    error_message="Dify 抽取工作流输出不是合法 JSON",
                    latency_ms=latency,
                    raw_text=raw[:2000],
                )
            raw_text = raw
        elif isinstance(raw, dict):
            parsed = raw
            raw_text = json.dumps(raw, ensure_ascii=False)
        else:
            return LlmExtractResult(error="bad_response", error_message="Dify 抽取工作流输出类型异常", latency_ms=latency)
        fields = parsed.get("fields") if isinstance(parsed.get("fields"), dict) else parsed
        model = str(outputs.get("extraction_model") or outputs.get("model") or "")
        return LlmExtractResult(fields=fields, model=model, latency_ms=latency, raw_text=raw_text)

    def _fail(self, code: str, message: str, started: float) -> LlmExtractResult:
        return LlmExtractResult(
            error=code,
            error_message=message,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
