"""M5-08 看板按需 AI 解读：只把服务端评估后的注册指标交给外部 Dify 工作流。

本服务不模拟模型输出。只有同时配置 DIFY_M5_08_API_URL 与 DIFY_M5_08_API_KEY
才发起请求；未配置时返回明确业务错误。M5-08 通用工作流不由本模块创建/发布。
模型输出必须通过严格的结构护栏和数值护栏；不合格的响应只重跑一次，仍不合格
则整体失败，不会向调用方返回原始推理、截断文本、缺少字段或数字不可信的半成品。
"""

from __future__ import annotations

import json
import re
import ssl
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from config import Settings
from services.dashboard_service import evaluate_dashboard
from services.numeric_guard import assert_summary_numbers_grounded
from services.report_permissions import CODE_FORBIDDEN, Actor
from services.report_service import ReportServiceError

CODE_UNAVAILABLE = 4004
CODE_UPSTREAM = 5020
MAX_SUMMARY_REPORT_CHARS = 12000
MAX_SUMMARY_ATTEMPTS = 2
SUMMARY_KEYS = ("summary", "highlights", "risks", "suggestions")
_SUMMARY_LIST_KEYS = ("highlights", "risks", "suggestions")
_MAX_LIST_ITEMS = 50
_REASONING_TAG_RE = re.compile(r"<\s*/?\s*(?:think|thinking|reasoning)\b", re.IGNORECASE)


def summary_available(settings: Settings) -> bool:
    return bool((settings.dify_m5_08_api_url or "").strip() and (settings.dify_m5_08_api_key or "").strip())


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def build_summary_inputs(evaluation: dict[str, Any], dashboard_id: int) -> dict[str, str]:
    """将单次看板评估转为外部工作流的字符串入参；不接受自由文本/SQL。"""
    period = evaluation.get("period") or {}
    metrics = evaluation.get("metrics") or []
    facts = {
        "dashboard_id": dashboard_id,
        "report_type": evaluation["dashboard"]["report_type"],
        "report_date": evaluation.get("report_date"),
        "period": period,
        "metrics": [
            {
                "metric_key": metric.get("metric_key"),
                "label": metric.get("label"),
                "value": metric.get("value"),
                "unit": metric.get("unit"),
            }
            for metric in metrics
        ],
    }
    definitions = [
        {
            "metric_key": metric.get("metric_key"),
            "label": metric.get("label"),
            "unit": metric.get("unit"),
            "description": metric.get("description"),
            "formula": metric.get("formula"),
            "source_tables": metric.get("source_tables"),
        }
        for metric in metrics
    ]
    return {
        "dashboard_title": str(evaluation["dashboard"].get("title") or ""),
        "report_type": str(evaluation["dashboard"].get("report_type") or ""),
        "date_range": f"{period.get('start_date', '')}~{period.get('end_date', '')}",
        "sql_stats": _compact(facts),
        "metric_definitions": _compact(definitions),
    }


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("M5-08 摘要 JSON 存在重复键")
        result[key] = value
    return result


def _normalize_summary_report(raw: Any) -> str:
    """按白名单重建摘要；任何偏离契约的情况都显式失败，不使用默认值补齐。"""
    if not isinstance(raw, str):
        raise TypeError("M5-08 summary_report 必须是字符串")
    text = raw.strip()
    if not text:
        raise ValueError("M5-08 summary_report 为空")
    if len(text) > MAX_SUMMARY_REPORT_CHARS:
        raise ValueError("M5-08 summary_report 超过长度上限")
    if _REASONING_TAG_RE.search(text):
        raise ValueError("M5-08 summary_report 含推理标签")
    try:
        decoded = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise ValueError("M5-08 summary_report 不是严格 JSON") from exc
    if not isinstance(decoded, dict):
        raise ValueError("M5-08 summary_report 顶层必须是对象")
    if set(decoded) != set(SUMMARY_KEYS):
        raise ValueError("M5-08 summary_report 字段集合不符合契约")
    summary = decoded["summary"]
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("M5-08 summary 必须是非空字符串")
    normalized: dict[str, Any] = {"summary": summary.strip()}
    for key in _SUMMARY_LIST_KEYS:
        items = decoded[key]
        if not isinstance(items, list):
            raise TypeError(f"M5-08 {key} 必须是字符串数组")
        if len(items) > _MAX_LIST_ITEMS:
            raise ValueError(f"M5-08 {key} 条目过多")
        cleaned: list[str] = []
        for item in items:
            if not isinstance(item, str):
                raise TypeError(f"M5-08 {key} 必须是字符串数组")
            value = item.strip()
            if not value:
                raise ValueError(f"M5-08 {key} 不允许空条目")
            cleaned.append(value)
        normalized[key] = cleaned
    compact = _compact(normalized)
    if len(compact) > MAX_SUMMARY_REPORT_CHARS:
        raise ValueError("M5-08 规范化摘要超过长度上限")
    return compact


def _extract_summary(payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("Dify 响应缺少 data")
    status = data.get("status")
    if status != "succeeded":
        raise ValueError(f"Dify 工作流状态为 {status or 'unknown'}")
    outputs = data.get("outputs")
    if not isinstance(outputs, dict) or "summary_report" not in outputs:
        raise ValueError("Dify 工作流未返回 summary_report")
    summary = _normalize_summary_report(outputs["summary_report"])
    run_id = str(data.get("workflow_run_id") or data.get("id") or "")
    elapsed = data.get("elapsed_time")
    usage = (data.get("metadata") or {}).get("usage") if isinstance(data.get("metadata"), dict) else None
    tokens = data.get("total_tokens")
    if tokens is None and isinstance(usage, dict):
        tokens = usage.get("total_tokens")
    return summary, {
        "workflow_run_id": run_id,
        "elapsed_time": elapsed,
        "total_tokens": tokens,
    }


def _call_dify(settings: Settings, inputs: dict[str, str], actor: Actor) -> dict[str, Any]:
    body = _compact(
        {
            "inputs": inputs,
            "response_mode": "blocking",
            "user": f"junjie-m5-08-{actor.id}",
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        settings.dify_m5_08_api_url.strip(),
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {settings.dify_m5_08_api_key.strip()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    timeout = max(1.0, float(settings.dify_m5_08_timeout_seconds))
    context = ssl._create_unverified_context() if settings.dify_m5_08_insecure_tls else None
    with urllib.request.urlopen(request, timeout=timeout, context=context) as response:  # noqa: S310 - configured URL only
        raw = response.read().decode("utf-8", errors="replace")
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("Dify 响应不是 JSON 对象")
    if payload.get("code") not in (None, 0, "0"):
        raise ValueError("Dify 返回非零业务码")
    return payload


def generate_dashboard_summary(
    settings: Settings,
    actor: Actor,
    dashboard_id: int,
    report_date: Any = None,
) -> dict[str, Any]:
    # 权限、看板归属、注册指标和日期都先由同一评估入口校验；未授权/
    # 参数非法的调用方不应借配置状态探测上游是否启用。
    if not (actor.is_admin or actor.is_manager):
        raise ReportServiceError(CODE_FORBIDDEN, "当前账号只读查看看板，不能触发 AI 解读")
    evaluation = evaluate_dashboard(settings, actor, dashboard_id, report_date)
    if not summary_available(settings):
        raise ReportServiceError(
            CODE_UNAVAILABLE,
            "AI 解读服务尚未配置，请联系管理员配置 M5-08 通用分析工作流",
            {
                "available": False,
                "required_env": ["DIFY_M5_08_API_URL", "DIFY_M5_08_API_KEY"],
            },
        )
    inputs = build_summary_inputs(evaluation, int(dashboard_id))
    try:
        for attempt in range(MAX_SUMMARY_ATTEMPTS):
            payload = _call_dify(settings, inputs, actor)
            try:
                summary, meta = _extract_summary(payload)
                # 只信任本次服务端评估的指标原值与区间；模型文字里的每个数字
                # 都必须回指这些事实，改写、四舍五入或换单位均按不合格输出处理。
                assert_summary_numbers_grounded(json.loads(summary), evaluation)
                break
            except (ValueError, TypeError):
                # 只有“调用已成功但输出不合格”才重跑一次；传输/HTTP/业务码错误
                # 直接走下方失败分支，避免重复执行带来的额外费用与副作用。
                if attempt + 1 >= MAX_SUMMARY_ATTEMPTS:
                    raise
    except urllib.error.HTTPError as exc:
        raise ReportServiceError(
            CODE_UPSTREAM,
            "AI 解读服务调用失败，请稍后重试",
            {"available": True, "upstream_status": exc.code},
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as exc:
        raise ReportServiceError(
            CODE_UPSTREAM,
            "AI 解读服务调用失败，请稍后重试",
            {"available": True, "reason": type(exc).__name__},
        ) from exc
    return {
        "available": True,
        "summary": summary,
        "dashboard_id": int(dashboard_id),
        "report_date": evaluation.get("report_date"),
        "period": evaluation.get("period"),
        "triggered_at": datetime.now(ZoneInfo(settings.report_timezone)).isoformat(timespec="seconds"),
        "number_guard": {"passed": True, "basis": "server_metric_values"},
        **meta,
    }


__all__ = [
    "CODE_UNAVAILABLE",
    "CODE_UPSTREAM",
    "MAX_SUMMARY_ATTEMPTS",
    "MAX_SUMMARY_REPORT_CHARS",
    "SUMMARY_KEYS",
    "build_summary_inputs",
    "generate_dashboard_summary",
    "summary_available",
]
