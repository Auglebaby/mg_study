"""M3-05 管理日报 AI 观察：真实调用、严格校验、只读返回、不落库。

权威数字/名单/已提交原文全部由服务端从数据库重新计算；浏览器只能选择
单个自然日和一个已授权对象。已发布 M3-05 的规范化 Code 节点会先输出
``normalized_json``，本模块只对这一规范化产物做二次白名单审查。AI
结论仅是管理观察，不能用于心理、绩效或正式归档。
"""

from __future__ import annotations

import hashlib
import json
import re
import ssl
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from typing import Any, Callable
from uuid import uuid4

from config import Settings
from db import db_cursor
from schemas.daily_management import ManagementSummaryRequest
from services.daily_management import (
    CODE_FORBIDDEN,
    CODE_PARAM,
    DEPT_ROWS_SQL,
    REPORT_CONTENT_COLUMNS,
    USER_ROWS_SQL,
    _ensure_internal,
    _json_list,
    _status_and_timing,
    authorize_managed_roster,
    business_today,
)
from services.report_permissions import Actor
from services.report_service import ReportServiceError
from schemas.audit import AuditCheckRequest
from services.audit_service import AuditError, check_audit

CODE_UNAVAILABLE = 4004
CODE_VALIDATION = 4220
CODE_UPSTREAM = 5020
MAX_SUMMARY_CHARS = 6000
MAX_LIST_ITEMS = 30
MAX_ITEM_CHARS = 1500
MAX_TOTAL_CHARS = 30000
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_STR_KEYS = ("summary",)
_LIST_KEYS = ("highlights", "risks", "coordination", "follow_ups")
_ALL_KEYS = frozenset(_STR_KEYS + _LIST_KEYS)


def management_ai_available(settings: Settings) -> bool:
    base = (settings.dify_m3_05_base_url or "").strip().lower()
    return bool(
        base.startswith("https://")
        and (settings.dify_m3_05_api_key or "").strip()
        and float(settings.dify_m3_05_timeout_seconds) > 0
    )


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("AI 摘要存在重复键")
        result[key] = value
    return result


def validate_normalized_summary(raw: Any) -> dict[str, Any]:
    """对上游已规范化的五键 JSON 再校验；失败抛 ValueError 供统一拒绝。"""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("normalized_json 必须是非空字符串")
    if len(raw) > 40000:
        raise ValueError("normalized_json 过长")
    try:
        decoded = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise ValueError("normalized_json 不是严格 JSON") from exc
    if not isinstance(decoded, dict) or set(decoded) != _ALL_KEYS:
        raise ValueError("AI 摘要必须严格包含五个声明字段")
    result: dict[str, Any] = {}
    for key in _STR_KEYS:
        value = decoded[key]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} 必须是非空字符串")
        if _CONTROL.search(value):
            raise ValueError(f"{key} 含控制字符")
        text = value.strip()
        if len(text) > MAX_SUMMARY_CHARS:
            raise ValueError(f"{key} 超过长度上限")
        result[key] = text
    for key in _LIST_KEYS:
        value = decoded[key]
        if not isinstance(value, list) or len(value) > MAX_LIST_ITEMS:
            raise ValueError(f"{key} 必须是有上限的字符串数组")
        items: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError(f"{key} 不允许空条目或非字符串")
            if _CONTROL.search(item):
                raise ValueError(f"{key} 含控制字符")
            text = item.strip()
            if len(text) > MAX_ITEM_CHARS:
                raise ValueError(f"{key} 单条超过长度上限")
            items.append(text)
        result[key] = items
    total = len(result["summary"]) + sum(len(item) for key in _LIST_KEYS for item in result[key])
    if total > MAX_TOTAL_CHARS:
        raise ValueError("AI 摘要总长度超过上限")
    return result


def _decimal(value: Any) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    return number.normalize()


def collect_allowed_numbers(evidence: Any) -> set[Decimal]:
    """从本次权威证据递归收集所有阿拉伯数字；只用于保守引用核对。"""
    allowed: set[Decimal] = set()
    if isinstance(evidence, bool) or evidence is None:
        return allowed
    if isinstance(evidence, (int, float, Decimal)):
        number = _decimal(evidence)
        if number is not None:
            allowed.add(number)
    elif isinstance(evidence, str):
        for token in _NUMBER.findall(evidence):
            number = _decimal(token)
            if number is not None:
                allowed.add(number)
    elif isinstance(evidence, dict):
        for key, value in evidence.items():
            allowed.update(collect_allowed_numbers(key))
            allowed.update(collect_allowed_numbers(value))
    elif isinstance(evidence, (list, tuple)):
        for item in evidence:
            allowed.update(collect_allowed_numbers(item))
    return allowed


def check_numeric_grounding(summary: dict[str, Any], authority: dict[str, Any]) -> None:
    allowed = collect_allowed_numbers(authority)
    for key in _STR_KEYS:
        texts = [summary[key]]
    for key in _LIST_KEYS:
        texts.extend(summary[key])
    for text in texts:
        for token in _NUMBER.findall(text):
            number = _decimal(token)
            if number is None or number not in allowed:
                raise ValueError("AI 摘要包含无法由本次权威证据直接确认的数字")


def _call_dify(settings: Settings, inputs: dict[str, str], actor: Actor) -> dict[str, Any]:
    url = settings.dify_m3_05_base_url.strip().rstrip("/") + "/workflows/run"
    body = {
        "inputs": inputs,
        "response_mode": "blocking",
        "user": f"junjie-management-review-{actor.id}",
    }
    request = urllib.request.Request(
        url,
        data=_compact(body).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {settings.dify_m3_05_api_key.strip()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    context = (
        ssl._create_unverified_context()
        if settings.dify_m3_05_insecure_tls
        else ssl.create_default_context()
    )
    try:
        with urllib.request.urlopen(
            request,
            timeout=max(1.0, float(settings.dify_m3_05_timeout_seconds)),
            context=context,
        ) as response:  # noqa: S310 - address comes only from server configuration
            raw = response.read().decode("utf-8", errors="replace")
        payload = json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise ReportServiceError(
            CODE_UPSTREAM,
            "管理日报摘要暂时无法生成，请稍后重试；确定性台账仍可正常查看。",
            {"available": True, "upstream_status": int(exc.code), "persisted": False},
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise ReportServiceError(
            CODE_UPSTREAM,
            "管理日报摘要暂时无法生成，请稍后重试；确定性台账仍可正常查看。",
            {"available": True, "reason": type(exc).__name__, "persisted": False},
        ) from exc
    if not isinstance(payload, dict) or payload.get("code") not in (None, 0, "0"):
        raise ReportServiceError(
            CODE_UPSTREAM,
            "管理日报摘要暂时无法生成，请稍后重试；确定性台账仍可正常查看。",
            {"available": True, "persisted": False},
        )
    return payload


def _safe_meta(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Dify 响应结构不合法")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("Dify 响应缺少 data")
    if data.get("status") != "succeeded":
        raise ReportServiceError(
            CODE_UPSTREAM,
            "管理日报摘要未成功生成，本次未展示；请稍后重试。",
            {"available": True, "workflow_failed": True, "persisted": False},
        )
    outputs = data.get("outputs")
    # 已发布工作流的结束节点把规范化 Code 节点结果绑定为 API 变量 summary_report
    # （见 dify/junjie/M3-05_management_daily_review.yml）；只认这一种已声明输出。
    if not isinstance(outputs, dict) or set(outputs) != {"summary_report"}:
        raise ValueError("M3-05 输出字段集合不符合已发布接口契约")
    run_id = payload.get("workflow_run_id") or data.get("id")
    elapsed = data.get("elapsed_time")
    tokens = data.get("total_tokens")
    return {
        "raw": outputs["summary_report"],
        "workflow_run_id": str(run_id) if isinstance(run_id, str) and run_id else "",
        "elapsed_time": float(elapsed)
        if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool) and elapsed >= 0
        else None,
        "total_tokens": int(tokens)
        if isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0
        else None,
    }


def _build_authority(
    settings: Settings,
    actor: Actor,
    request: ManagementSummaryRequest,
    *,
    now=None,
) -> tuple[str, dict[str, Any], dict[str, str]]:
    """返回 scope_name、response 中的权威元数据、Dify inputs。"""
    _ensure_internal(actor)
    day = request.report_date
    today = business_today(settings, now=now)
    if day > today:
        raise ReportServiceError(CODE_PARAM, "不能为未来日期生成管理摘要")
    is_admin = actor.user_type == "admin" or actor.role_code == "admin"
    with db_cursor(settings) as cur:
        cur.execute(USER_ROWS_SQL)
        users = list(cur.fetchall() or [])
        cur.execute(DEPT_ROWS_SQL)
        departments = list(cur.fetchall() or [])
    _, allowed, allowed_depts = authorize_managed_roster(actor, users, departments)
    if not allowed_depts and not is_admin:
        raise ReportServiceError(CODE_FORBIDDEN, "当前账号没有负责的启用部门，不能生成管理摘要")
    roster_by_id = {m["employee_id"]: m for m in allowed}
    if request.target_type == "employee":
        if not request.target_id or request.target_id not in roster_by_id:
            raise ReportServiceError(CODE_FORBIDDEN, "不能为不在管理范围内的员工生成摘要")
        selected = [roster_by_id[request.target_id]]
        target_name = selected[0]["real_name"]
        target_id = selected[0]["employee_id"]
    elif request.target_type == "department":
        if not request.target_id or request.target_id not in {d["id"] for d in allowed_depts}:
            raise ReportServiceError(CODE_FORBIDDEN, "不能为不负责的部门或未启用部门生成摘要")
        dept = next(d for d in allowed_depts if d["id"] == request.target_id)
        selected = [m for m in allowed if m["department"] == dept["name"]]
        target_name = dept["name"]
        target_id = dept["id"]
    else:
        if not is_admin:
            raise ReportServiceError(CODE_FORBIDDEN, "只有管理员可以生成全公司管理摘要")
        if request.target_id is not None:
            raise ReportServiceError(CODE_PARAM, "全公司摘要不接受 target_id")
        selected = list(allowed)
        target_name = "全公司"
        target_id = None
    if not selected:
        raise ReportServiceError(CODE_VALIDATION, "选定范围没有应交的启用内部员工，无法生成管理摘要")
    with db_cursor(settings) as cur:
        cur.execute(
            f"SELECT {REPORT_CONTENT_COLUMNS} FROM employee_daily_report WHERE report_date = %s",
            (day,),
        )
        rows = list(cur.fetchall() or [])
    by_employee = {int(row["employee_id"]): row for row in rows}
    stats = {
        "due_count": len(selected),
        "submitted_count": 0,
        "unsubmitted_count": 0,
        "on_time_count": 0,
        "late_count": 0,
        "overdue_count": 0,
        "submission_rate": 0.0,
    }
    reports: list[dict[str, Any]] = []
    for member in sorted(selected, key=lambda m: m["employee_id"]):
        row = by_employee.get(member["employee_id"])
        status, timing, submitted_at = _status_and_timing(row, day, today, settings)
        if status != "submitted":
            stats["unsubmitted_count"] += 1
            if day < today:
                stats["overdue_count"] += 1
            continue
        stats["submitted_count"] += 1
        stats["on_time_count" if timing == "on_time" else "late_count"] += 1
        reports.append(
            {
                "employee_id": member["employee_id"],
                "employee_name": member["real_name"],
                "department": member["department"],
                "position_name": member.get("position_name"),
                "timing": timing,
                "timing_label": "按时提交" if timing == "on_time" else "迟交",
                "submitted_at": submitted_at,
                "completed_today": str(row.get("content") or "").strip(),
                "key_progress": _json_list(row.get("key_progress")),
                "risks": _json_list(row.get("risks")),
                "tomorrow_plan": str(row.get("next_plan") or "").strip(),
            }
        )
    if not reports:
        raise ReportServiceError(CODE_VALIDATION, "选定范围当日没有已提交日报，无法生成管理摘要")
    stats["submission_rate"] = round(stats["submitted_count"] * 100.0 / stats["due_count"], 2)
    evidence = {
        "stats": stats,
        "reports": reports,
    }
    reports_json = _compact(evidence)
    inputs = {
        "period_type": "day",
        "scope_name": target_name,
        "date_range": day.isoformat(),
        "reports_json": reports_json,
        "unsubmitted_count": str(stats["unsubmitted_count"]),
    }
    meta = {
        "target": {"type": request.target_type, "id": target_id, "name": target_name},
        "report_date": day.isoformat(),
        "stats": stats,
        "submitted_employee_count": len(reports),
        "roster_employee_ids": sorted(int(m["employee_id"]) for m in selected),
        "inputs_sha256": hashlib.sha256(reports_json.encode("utf-8")).hexdigest(),
    }
    return target_name, {"evidence": evidence, "meta": meta}, inputs


def generate_management_summary(
    settings: Settings,
    actor: Actor,
    request: ManagementSummaryRequest,
    *,
    workflow_caller: Callable[[Settings, dict[str, str], Actor], dict[str, Any]] | None = None,
    now=None,
) -> dict[str, Any]:
    _ensure_internal(actor)
    if not isinstance(request, ManagementSummaryRequest):
        raise ReportServiceError(CODE_PARAM, "管理摘要请求不合法")
    if not management_ai_available(settings):
        raise ReportServiceError(
            CODE_UNAVAILABLE,
            "M3-05 管理日报摘要服务尚未配置，请联系管理员；确定性台账不受影响。",
            {"available": False, "persisted": False},
        )
    _, authority, inputs = _build_authority(settings, actor, request, now=now)
    caller = workflow_caller or _call_dify
    payload = caller(settings, inputs, actor)
    try:
        meta = _safe_meta(payload)
        normalized = validate_normalized_summary(meta.pop("raw"))
        check_numeric_grounding(normalized, authority["evidence"])
    except ReportServiceError:
        raise
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ReportServiceError(
            CODE_VALIDATION,
            "管理摘要未通过结构/数字依据校验，本次未展示；请以确定性台账和员工原文为准。",
            {"available": True, "validation_failed": True, "persisted": False},
        ) from exc
    configured_model = (settings.dify_m3_05_model or "").strip()
    result = {
        "source": "m3_05_management_review",
        "summary_report": normalized,
        "ledger_summary": authority["meta"]["stats"],
        "scope": authority["meta"]["target"],
        "date_range": authority["meta"]["report_date"],
        "ai_run": {
            "provider": "dify",
            "workflow_run_id": meta["workflow_run_id"],
            "model": configured_model or "未配置模型名",
            "model_note": "M3-05 请求声明模型；上游阻塞响应未返回实际模型名",
            "elapsed_time": meta["elapsed_time"],
            "total_tokens": meta["total_tokens"],
            "inputs_sha256": authority["meta"]["inputs_sha256"],
            "validation_passed": True,
            "persisted": False,
        },
        "notice": "AI 仅归纳本次已授权范围内已提交日报的自述内容；不是心理评估、绩效评级或正式归档，可能有遗漏，以台账和原文为准。",
    }
    return result
