"""M3-07 新人入职指引真实问答胶水。

浏览器只向同源后端提交问题文本；App Key、Dify 地址与是否校验证书均由服务端
配置决定。只接受已发布工作流 `outputs.answer` 的严格纯 JSON，并按白名单重建。
本模块只回答与提示转人工，不创建工单、不保存知识库或聊天记录。
"""

from __future__ import annotations

import json
import re
import ssl
import urllib.error
import urllib.request
from typing import Any, Callable

from config import Settings
from services.report_permissions import Actor
from services.report_service import ReportServiceError

CODE_FORBIDDEN = 4003
CODE_UNAVAILABLE = 4004
CODE_VALIDATION = 4220
CODE_UPSTREAM = 5020
ALLOWED_ROLES = frozenset({"admin", "manager", "team_leader", "employee"})
MAX_QUERY_CHARS = 1000
MAX_ANSWER_CHARS = 12000
MAX_CITATION_CHARS = 500
MAX_CITATIONS = 20
MAX_HANDOFF_CHARS = 2000
_BAD_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _ensure_role(actor: Actor) -> None:
    if (
        not isinstance(actor, Actor)
        or actor.status != "normal"
        or actor.user_type not in {"employee", "admin"}
        or actor.role_code not in ALLOWED_ROLES
        or actor.role_status != 1
    ):
        raise ReportServiceError(CODE_FORBIDDEN, "当前账号不能使用新人入职指引")


def normalize_query(value: Any) -> str:
    if not isinstance(value, str):
        raise ReportServiceError(CODE_VALIDATION, "请输入要咨询的入职问题")
    if _BAD_CONTROL.search(value):
        raise ReportServiceError(CODE_VALIDATION, "问题含非法控制字符，请重新输入")
    text = " ".join(value.split())
    if not text:
        raise ReportServiceError(CODE_VALIDATION, "请输入要咨询的入职问题")
    if len(text) > MAX_QUERY_CHARS:
        raise ReportServiceError(CODE_VALIDATION, "问题不能超过 1000 字")
    return text


def onboarding_available(settings: Settings) -> bool:
    base = (settings.dify_m3_07_base_url or "").strip().lower()
    return bool(
        base.startswith("https://")
        and (settings.dify_m3_07_api_key or "").strip()
        and float(settings.dify_m3_07_timeout_seconds) > 0
    )


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _call_dify(settings: Settings, query: str, actor: Actor) -> dict[str, Any]:
    if not onboarding_available(settings):
        raise ReportServiceError(
            CODE_UNAVAILABLE,
            "新人入职指引服务尚未配置，请联系管理员",
            {"available": False},
        )
    url = settings.dify_m3_07_base_url.strip().rstrip("/") + "/workflows/run"
    body = {
        "inputs": {"user_query": query},
        "response_mode": "blocking",
        "user": f"junjie-onboarding-{actor.id}",
    }
    request = urllib.request.Request(
        url,
        data=_compact(body).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {settings.dify_m3_07_api_key.strip()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    context = (
        ssl._create_unverified_context()
        if settings.dify_m3_07_insecure_tls
        else ssl.create_default_context()
    )
    try:
        with urllib.request.urlopen(
            request,
            timeout=max(1.0, float(settings.dify_m3_07_timeout_seconds)),
            context=context,
        ) as response:  # noqa: S310 - address comes only from server configuration
            raw = response.read().decode("utf-8", errors="replace")
        payload = json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise ReportServiceError(
            CODE_UPSTREAM,
            "入职指引暂时无法回答，请稍后重试或联系人工",
            {"available": True, "upstream_status": int(exc.code)},
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise ReportServiceError(
            CODE_UPSTREAM,
            "入职指引暂时无法回答，请稍后重试或联系人工",
            {"available": True, "reason": type(exc).__name__},
        ) from exc
    if not isinstance(payload, dict):
        raise ReportServiceError(
            CODE_UPSTREAM,
            "入职指引暂时无法回答，请稍后重试或联系人工",
            {"available": True},
        )
    if payload.get("code") not in (None, 0, "0"):
        raise ReportServiceError(
            CODE_UPSTREAM,
            "入职指引暂时无法回答，请稍后重试或联系人工",
            {"available": True},
        )
    return payload


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("回答 JSON 存在重复键")
        result[key] = value
    return result


def _clean_text(value: Any, label: str, *, limit: int, required: bool) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} 必须是字符串")
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if _BAD_CONTROL.search(text):
        raise ValueError(f"{label} 含非法控制字符")
    if required and not text:
        raise ValueError(f"{label} 不能为空")
    if len(text) > limit:
        raise ValueError(f"{label} 超过长度上限")
    return text


def validate_onboarding_answer(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str):
        raise ValueError("answer 输出必须是字符串")
    text = raw.strip()
    if not text or len(text) > 60000:
        raise ValueError("answer 输出为空或过长")
    decoded = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    if not isinstance(decoded, dict) or set(decoded) != {
        "answer",
        "citations",
        "need_human_handoff",
        "handoff_summary",
    }:
        raise ValueError("回答字段集合不符合契约")
    answer = _clean_text(decoded["answer"], "answer", limit=MAX_ANSWER_CHARS, required=True)
    raw_citations = decoded["citations"]
    if not isinstance(raw_citations, list) or len(raw_citations) > MAX_CITATIONS:
        raise ValueError("citations 必须是有上限的字符串数组")
    citations: list[str] = []
    for item in raw_citations:
        citation = _clean_text(item, "citation", limit=MAX_CITATION_CHARS, required=True)
        citation = " ".join(citation.split())
        if citation not in citations:
            citations.append(citation)
    handoff = decoded["need_human_handoff"]
    if type(handoff) is not bool:
        raise ValueError("need_human_handoff 必须是布尔值")
    summary = _clean_text(
        decoded["handoff_summary"], "handoff_summary", limit=MAX_HANDOFF_CHARS, required=False
    )
    result = {
        "answer": answer,
        "citations": citations,
        "need_human_handoff": handoff,
        "handoff_summary": summary,
    }
    if len(_compact(result)) > 60000:
        raise ValueError("规范化后的回答超过长度上限")
    return result


def _safe_meta(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("Dify 响应缺少 data")
    if data.get("status") != "succeeded":
        raise ReportServiceError(
            CODE_UPSTREAM,
            "入职指引暂时无法回答，请稍后重试或联系人工",
            {"available": True, "workflow_failed": True},
        )
    outputs = data.get("outputs")
    if not isinstance(outputs, dict) or set(outputs) != {"answer"}:
        raise ValueError("工作流输出集合不符合契约")
    run_id = payload.get("workflow_run_id") or data.get("id")
    elapsed = data.get("elapsed_time")
    tokens = data.get("total_tokens")
    return {
        "raw": outputs["answer"],
        "workflow_run_id": str(run_id) if isinstance(run_id, str) and run_id else "",
        "elapsed_time": float(elapsed)
        if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool) and elapsed >= 0
        else None,
        "total_tokens": int(tokens)
        if isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0
        else None,
    }


def answer_onboarding_question(
    settings: Settings,
    actor: Actor,
    query: Any,
    *,
    workflow_caller: Callable[[Settings, str, Actor], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    _ensure_role(actor)
    cleaned = normalize_query(query)
    if not onboarding_available(settings):
        raise ReportServiceError(
            CODE_UNAVAILABLE,
            "新人入职指引服务尚未配置，请联系管理员",
            {"available": False},
        )
    caller = workflow_caller or _call_dify
    payload = caller(settings, cleaned, actor)
    try:
        meta = _safe_meta(payload)
        normalized = validate_onboarding_answer(meta.pop("raw"))
    except ReportServiceError:
        raise
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ReportServiceError(
            CODE_VALIDATION,
            "入职指引回答未通过校验，本次未展示。请稍后重试或联系人工。",
            {"available": True},
        ) from exc
    result = {
        **normalized,
        "source": "onboarding_guide",
        **meta,
        "notice": "回答来自新人入职指南知识问答，仅供查阅；需要确认或办理请转人工。",
    }
    if normalized.get("need_human_handoff"):
        result["handoff_offer"] = {
            "available": True,
            "requires_confirmation": True,
            "recommended_summary": normalized["handoff_summary"],
        }
    return result
