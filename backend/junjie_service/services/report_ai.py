"""M5 通用报告 AI 草稿：服务端取数 → 已发布 Dify 工作流 → 严格校验 → 独立审计 → 隔离草稿。

仅支持 M5-01/M5-02/M5-03/M5-05。模型永远不接触数据库或密钥；浏览器不提交
统计口径、sql_stats、模型名或工作流地址。模型输出只按白名单重建，任何缺键、
类型错误、未知引用或不相关的内容都会整体拒绝，不截取“看起来可用”的片段。
草稿写入前必须取得 M0-04 独立审计 approved；审计未通过不会插入报告行。
"""

from __future__ import annotations

import html
import json
import logging
import re
import ssl
import urllib.error
import urllib.request
from datetime import date
from typing import Any, Callable

from config import Settings
from db import db_cursor
from services.audit_service import AuditError, check_audit
from services.report_permissions import CODE_FORBIDDEN, Actor, can_generate_report
from services.report_service import ReportServiceError
from services.report_workflow import _decode_report_row, _insert_report_row, _select_report

logger = logging.getLogger("junjie.report.ai")

CODE_UNAVAILABLE = 4004
CODE_UPSTREAM = 5020
CODE_VALIDATION = 4220
CODE_INTERNAL = 5000
MAX_MODEL_TEXT_CHARS = 30000
MAX_LIST_ITEMS = 50
MAX_ITEM_CHARS = 1500
MAX_BRIEF_CHARS = 4000

AI_REPORT_TYPES = (
    "customer_ops",
    "daily_summary",
    "weekly_summary",
    "complaint_weekly",
)
REPORT_TITLES = {
    "customer_ops": "全域客户经营分析报告",
    "daily_summary": "员工日报汇总",
    "weekly_summary": "员工日报周汇总",
    "complaint_weekly": "投诉处理周报",
}
KEY_ATTRS = {
    "customer_ops": "dify_m5_01_api_key",
    "daily_summary": "dify_m5_02_api_key",
    "weekly_summary": "dify_m5_03_api_key",
    "complaint_weekly": "dify_m5_05_api_key",
}
MODEL_ENVS = {
    "customer_ops": "DIFY_M5_01_MODEL",
    "daily_summary": "DIFY_M5_02_MODEL",
    "weekly_summary": "DIFY_M5_03_MODEL",
    "complaint_weekly": "DIFY_M5_05_MODEL",
}
DEFAULT_WORKFLOW_MODEL = "deepseek-v4-flash"
REPORT_SPECS: dict[str, tuple[tuple[str, ...], bool]] = {
    "customer_ops": (
        ("operation_overview", "key_findings", "anomaly_attribution", "action_suggestions"),
        False,
    ),
    "daily_summary": (
        ("key_outputs", "risk_points", "coordination", "mentioned_employee_ids"),
        True,
    ),
    "weekly_summary": (
        ("main_progress", "cross_week_risks", "management_focus"),
        False,
    ),
    "complaint_weekly": (
        ("common_causes", "unresolved_focus", "improvement_suggestions"),
        True,
    ),
}
COMPLAINT_CATEGORIES = frozenset(
    {
        "签证与申请",
        "院校与课程",
        "教学与师资",
        "费用与合同",
        "生活与住宿",
        "服务态度与沟通",
        "退费与售后",
        "其他",
    }
)
SECTION_TITLES = {
    "operation_overview": "经营概览",
    "key_findings": "关键发现",
    "anomaly_attribution": "异动归因",
    "action_suggestions": "行动建议",
    "key_outputs": "关键产出",
    "risk_points": "风险点",
    "coordination": "协同需求",
    "mentioned_employee_ids": "提及员工",
    "main_progress": "本周主要进展",
    "cross_week_risks": "跨周风险",
    "management_focus": "管理关注",
    "common_causes": "共性原因",
    "unresolved_focus": "未解决重点",
    "improvement_suggestions": "改进建议",
}
_STATUS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _forbidden(message: str) -> ReportServiceError:
    return ReportServiceError(CODE_FORBIDDEN, message)


def _primary_model(settings: Settings, report_type: str) -> str:
    """主模型标识是服务端配置，不能由调用方声明。"""
    import os

    return (os.getenv(MODEL_ENVS[report_type]) or DEFAULT_WORKFLOW_MODEL).strip()[:64]


def _api_key(settings: Settings, report_type: str) -> str:
    return str(getattr(settings, KEY_ATTRS[report_type], "") or "").strip()


def report_ai_available(settings: Settings, report_type: str) -> bool:
    return bool(
        report_type in AI_REPORT_TYPES
        and (settings.dify_m5_base_url or "").strip()
        and _api_key(settings, report_type)
    )


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("模型 JSON 存在重复键")
        result[key] = value
    return result


def _clean_scalar(value: Any, label: str, limit: int, *, required: bool) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} 必须是字符串")
    text = value.strip()
    if required and not text:
        raise ValueError(f"{label} 不能为空")
    if len(text) > limit:
        raise ValueError(f"{label} 超过长度上限")
    if _STATUS_RE.search(text):
        raise ValueError(f"{label} 含非法控制字符")
    return text


def _string_array(raw: Any, label: str) -> list[str]:
    if not isinstance(raw, list):
        raise ValueError(f"{label} 必须是字符串数组")
    if len(raw) > MAX_LIST_ITEMS:
        raise ValueError(f"{label} 条目过多")
    return [
        _clean_scalar(item, f"{label}[{index}]", MAX_ITEM_CHARS, required=True)
        for index, item in enumerate(raw)
    ]


def _parse_input_facts(report_type: str, inputs: dict[str, str]) -> tuple[dict[str, Any], Any]:
    """解析本次服务端实际送入工作流的事实，用于渲染与引用闭包校验。"""
    stats = json.loads(inputs["sql_stats"])
    if not isinstance(stats, dict) or not stats:
        raise ValueError("sql_stats 必须是非空对象")
    if report_type == "daily_summary":
        material = json.loads(inputs["reports_json"])
        if not isinstance(material, list):
            raise ValueError("reports_json 必须是数组")
    elif report_type == "complaint_weekly":
        material = json.loads(inputs["complaints_json"])
        if not isinstance(material, dict):
            raise ValueError("complaints_json 必须是对象")
    else:
        material = None
    return stats, material


def _authorized_employee_ids(material: list[Any]) -> frozenset[str]:
    result: set[str] = set()
    for row in material:
        if not isinstance(row, dict):
            continue
        employee_id = row.get("employee_id")
        if isinstance(employee_id, bool):
            continue
        if isinstance(employee_id, int) or (
            isinstance(employee_id, str) and employee_id.strip().isdigit()
        ):
            result.add(str(employee_id).strip())
    return frozenset(result)


def _authorized_ticket_refs(material: dict[str, Any]) -> frozenset[str]:
    result: set[str] = set()
    for name in ("period_complaints", "carryover_open_complaints", "overdue_open_complaints"):
        rows = material.get(name)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            ref = row.get("ticket_ref")
            if isinstance(ref, str) and ref.strip():
                result.add(ref.strip())
    return frozenset(result)


def _validate_complaint_classifications(raw: Any, allowed: frozenset[str]) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        raise ValueError("complaint_classifications 必须是对象数组")
    if len(raw) > max(len(allowed), MAX_LIST_ITEMS):
        raise ValueError("complaint_classifications 条目过多")
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict) or set(item) != {"ticket_ref", "standard_category", "attribution"}:
            raise ValueError(f"complaint_classifications[{index}] 字段集合不符合契约")
        ref = _clean_scalar(item["ticket_ref"], "ticket_ref", 64, required=True)
        if ref not in allowed:
            raise ValueError(f"complaint_classifications[{index}] 引用了材料之外的工单")
        if ref in seen:
            raise ValueError("complaint_classifications 存在重复工单")
        category = _clean_scalar(item["standard_category"], "standard_category", 64, required=True)
        if category not in COMPLAINT_CATEGORIES:
            raise ValueError(f"complaint_classifications[{index}] 使用未授权分类")
        attribution = _clean_scalar(item["attribution"], "attribution", 500, required=True)
        seen.add(ref)
        result.append(
            {"ticket_ref": ref, "standard_category": category, "attribution": attribution}
        )
    return result


def validate_report_output(
    report_type: str,
    raw: Any,
    *,
    employee_ids: frozenset[str] | None = None,
    ticket_refs: frozenset[str] | None = None,
) -> dict[str, Any]:
    """只按每份工作流的白名单重建结构，并校验跨材料引用。"""
    if report_type not in REPORT_SPECS:
        raise ValueError("不支持的报告类型")
    if isinstance(raw, str):
        text = raw.strip()
        if not text or len(text) > MAX_MODEL_TEXT_CHARS:
            raise ValueError("模型正文为空或超过长度上限")
        try:
            decoded = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError("模型正文不是严格且无重复键的 JSON") from exc
    else:
        decoded = raw
    if not isinstance(decoded, dict):
        raise ValueError("模型正文顶层必须是对象")
    array_keys, has_extras = REPORT_SPECS[report_type]
    expected = {"brief_summary", *array_keys}
    if report_type == "daily_summary":
        expected = expected
    elif report_type == "complaint_weekly":
        expected.add("complaint_classifications")
    if set(decoded) != expected:
        raise ValueError("模型正文字段集合不符合该工作流契约")
    normalized: dict[str, Any] = {
        "brief_summary": _clean_scalar(
            decoded["brief_summary"], "brief_summary", MAX_BRIEF_CHARS, required=True
        )
    }
    for key in array_keys:
        normalized[key] = _string_array(decoded[key], key)
    if report_type == "daily_summary":
        known = employee_ids if employee_ids is not None else frozenset()
        unknown = [item for item in normalized["mentioned_employee_ids"] if item not in known]
        if unknown:
            raise ValueError("mentioned_employee_ids 含本次材料之外的员工编号")
    if report_type == "complaint_weekly":
        normalized["complaint_classifications"] = _validate_complaint_classifications(
            decoded["complaint_classifications"],
            ticket_refs if ticket_refs is not None else frozenset(),
        )
    if len(_compact(normalized)) > MAX_MODEL_TEXT_CHARS:
        raise ValueError("规范化后的模型正文超过长度上限")
    return normalized


def _build_inputs(settings: Settings, report_type: str, day: date) -> dict[str, str]:
    if report_type == "customer_ops":
        from services.report_inputs_ext import get_m5_01_input
        return get_m5_01_input(settings, day)
    if report_type == "daily_summary":
        from services.report_input_service import get_m5_02_input
        return get_m5_02_input(settings, day)
    if report_type == "weekly_summary":
        from services.report_inputs_ext import get_m5_03_input
        return get_m5_03_input(settings, day)
    if report_type == "complaint_weekly":
        from services.report_inputs_ext import get_m5_05_input
        return get_m5_05_input(settings, day)
    raise ReportServiceError(CODE_FORBIDDEN, "该报告类型不在 AI 草稿范围内")


def _call_dify(settings: Settings, report_type: str, inputs: dict[str, str], actor: Actor) -> dict[str, Any]:
    """调用已发布的专项工作流；密钥只出现在服务端请求头，不进入日志或响应。"""
    url = settings.dify_m5_base_url.strip().rstrip("/") + "/workflows/run"
    body = {
        "inputs": {key: str(value) for key, value in inputs.items()},
        "response_mode": "blocking",
        "user": f"junjie-report-ai-{report_type}-{actor.id}",
    }
    request = urllib.request.Request(
        url,
        data=_compact(body).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {_api_key(settings, report_type)}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    context = ssl._create_unverified_context() if settings.dify_m5_insecure_tls else ssl.create_default_context()
    try:
        with urllib.request.urlopen(
            request, timeout=max(1.0, float(settings.dify_m5_timeout_seconds)), context=context
        ) as response:  # noqa: S310 - address is server configuration only
            raw = response.read().decode("utf-8", errors="replace")
        payload = json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise ReportServiceError(
            CODE_UPSTREAM,
            "Dify 报告工作流调用失败，请稍后重试",
            {"report_type": report_type, "upstream_status": exc.code},
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise ReportServiceError(
            CODE_UPSTREAM,
            "Dify 报告工作流调用失败，请稍后重试",
            {"report_type": report_type, "reason": type(exc).__name__},
        ) from exc
    if not isinstance(payload, dict):
        raise ValueError("Dify 响应不是对象")
    if payload.get("code") not in (None, 0, "0"):
        raise ValueError("Dify 返回非零业务码")
    return payload


def extract_workflow_output(payload: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """核对工作流成功态并取出唯一受信输出；传输元数据按白名单返回。"""
    if not isinstance(payload, dict):
        raise ValueError("Dify 响应不是对象")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("Dify 响应缺少 data")
    if str(data.get("status", "")).lower() != "succeeded":
        raise ValueError("Dify 工作流未成功完成")
    outputs = data.get("outputs")
    if not isinstance(outputs, dict) or "summary_report" not in outputs:
        raise ValueError("Dify 工作流未返回 summary_report")
    run_id = payload.get("workflow_run_id") or data.get("workflow_run_id") or data.get("id") or ""
    elapsed = data.get("elapsed_time")
    usage = (data.get("metadata") or {}).get("usage") if isinstance(data.get("metadata"), dict) else None
    tokens = data.get("total_tokens")
    if tokens is None and isinstance(usage, dict):
        tokens = usage.get("total_tokens")
    meta = {
        "workflow_run_id": str(run_id)[:128],
        "elapsed_time": elapsed if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool) else None,
        "total_tokens": tokens if isinstance(tokens, int) and not isinstance(tokens, bool) else None,
    }
    return outputs["summary_report"], meta


def _period_label(report_type: str, start: date, end: date) -> str:
    if report_type == "customer_ops":
        return f"{start.year}年{start.month:02d}月"
    if start == end:
        return start.isoformat()
    return f"{start.isoformat()} 至 {end.isoformat()}"


def _parse_period(report_type: str, value: str) -> tuple[date, date]:
    """M5-02 的 date_range 是单日，其余工作流可能是单日或 start~end。"""
    parts = [part.strip() for part in value.split("~")]
    if not 1 <= len(parts) <= 2 or any(not part for part in parts):
        raise ValueError("报告周期格式不合法")
    start = date.fromisoformat(parts[0])
    end = date.fromisoformat(parts[-1])
    if start > end:
        raise ValueError("报告周期起止倒置")
    if report_type == "daily_summary" and start != end:
        raise ValueError("员工日报汇总的输入必须是单日")
    return start, end


def _render_html(
    report_type: str,
    title: str,
    period_label: str,
    period_start: date,
    period_end: date,
    normalized: dict[str, Any],
    *,
    workflow_run_id: str,
    audit_log_id: int,
    primary_model: str,
) -> str:
    """纯字符串模板；所有模型文本先转义，不嵌入脚本、外链或模型原始 HTML。"""
    esc = lambda value: html.escape(str(value), quote=True)
    array_keys, _ = REPORT_SPECS[report_type]
    sections: list[str] = []
    for key in array_keys:
        items = normalized[key]
        if not items:
            body = '<p class="empty">本次模型未列出条目。</p>'
        else:
            body = "<ul>" + "".join(f"<li>{esc(item)}</li>" for item in items) + "</ul>"
        sections.append(f'<section><h2>{esc(SECTION_TITLES[key])}</h2>{body}</section>')
    if report_type == "complaint_weekly":
        rows = normalized["complaint_classifications"]
        if not rows:
            table = '<p class="empty">本次模型未给出工单分类。</p>'
        else:
            table = (
                '<div class="table-wrap"><table><thead><tr><th>工单引用</th><th>标准分类</th><th>归因</th></tr></thead><tbody>'
                + "".join(
                    f"<tr><td>{esc(row['ticket_ref'])}</td><td>{esc(row['standard_category'])}</td><td>{esc(row['attribution'])}</td></tr>"
                    for row in rows
                )
                + "</tbody></table></div>"
            )
        sections.append(f'<section><h2>工单分类与归因</h2>{table}</section>')
    meta = (
        f"报告周期：{esc(period_start.isoformat())} 至 {esc(period_end.isoformat())} · "
        f"主模型：{esc(primary_model)} · Dify 运行：{esc(workflow_run_id or '未返回')} · "
        f"独立审计日志 #{int(audit_log_id)}"
    )
    return (
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{esc(title)}</title>"
        "<style>body{margin:0;background:#f5f1e8;color:#173f35;font:15px/1.75 'Microsoft YaHei',sans-serif}"
        ".page{max-width:900px;margin:0 auto;padding:32px 24px}header{border-bottom:2px solid #173f35;padding-bottom:16px}"
        ".tag{display:inline-block;background:#fff0d6;color:#8a4b16;border:1px solid #dcb77e;border-radius:99px;padding:2px 10px;font-size:12px}"
        "h1{font-size:28px;margin:12px 0 6px}h2{font-size:17px;margin:0 0 10px}p{margin:8px 0}"
        ".meta,.foot{color:#53665c;font-size:12px}.summary{background:#fffdf7;border-left:4px solid #b48b4c;padding:14px 18px;margin:20px 0}"
        "section{background:#fffdf7;border:1px solid #d5d9ca;border-radius:6px;padding:18px 20px;margin:14px 0}"
        "ul{margin:0;padding-left:22px}li{margin:6px 0;overflow-wrap:anywhere}.empty{color:#68786f}"
        ".table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;border-bottom:1px solid #e0e2d5;padding:8px 10px;vertical-align:top}"
        "th{background:#eef2e7}.foot{border-top:1px solid #c9cfbf;margin-top:22px;padding-top:14px}"
        "@media(max-width:560px){.page{padding:20px 14px}h1{font-size:23px}section{padding:14px}}</style></head><body><main class=\"page\">"
        f'<header><span class="tag">AI 草稿 · 待人工审核 · 非正式报告</span><h1>{esc(title)}</h1>'
        f'<p class="meta">报告类型：{esc(report_type)} · 统计周期：{esc(period_label)}</p></header>'
        f'<div class="summary"><strong>摘要</strong><p>{esc(normalized["brief_summary"])}</p></div>'
        + "".join(sections)
        + '<div class="foot">本报告由 AI 按服务端提供的只读指标与材料生成，仅保存为隔离草稿，不自动确认、不生成正式版本、不参与调度或通知。'
        + f"<br>{meta}</div></main></body></html>"
    )


def _persist_ai_draft(settings: Settings, values: dict[str, Any]) -> dict[str, Any]:
    with db_cursor(settings) as cur:
        report_id = _insert_report_row(cur, **values)
    with db_cursor(settings) as cur:
        row = _select_report(cur, report_id)
        if not row:
            raise ReportServiceError(CODE_INTERNAL, "AI 草稿写入后读取失败")
        return _decode_report_row(row, include_html=True, include_stats=True)


def generate_ai_report_draft(
    settings: Settings,
    actor: Actor,
    *,
    report_type: str,
    report_date: date,
    workflow_caller: Callable[..., dict[str, Any]] | None = None,
    input_builder: Callable[..., dict[str, str]] | None = None,
    audit_checker: Callable[..., dict[str, Any]] | None = None,
    persister: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """生成四类 AI 草稿之一。调用顺序贯彻权限→配置→取数→模型→校验→审计→写库。"""
    if report_type not in AI_REPORT_TYPES or not can_generate_report(actor, report_type, None):
        raise _forbidden("当前账号无权生成该类 AI 报告草稿")
    if not report_ai_available(settings, report_type):
        raise ReportServiceError(
            CODE_UNAVAILABLE,
            "该报告的 AI 草稿服务尚未配置",
            {
                "available": False,
                "report_type": report_type,
                "required_env": ["DIFY_M5_BASE_URL", KEY_ATTRS[report_type].upper()],
            },
        )
    primary_model = _primary_model(settings, report_type)
    caller = workflow_caller or _call_dify
    builder = input_builder or _build_inputs
    try:
        inputs = builder(settings, report_type, report_date)
    except ReportServiceError:
        raise
    except Exception as exc:
        logger.warning("AI report input builder failed: %s", type(exc).__name__)
        raise ReportServiceError(CODE_VALIDATION, "报告取数未通过校验，未调用模型") from exc
    if not isinstance(inputs, dict) or not all(
        isinstance(inputs.get(key), str) for key in ("date_range", "sql_stats")
    ):
        raise ReportServiceError(CODE_VALIDATION, "报告输入结构不合法，未调用模型")
    try:
        period_start, period_end = _parse_period(report_type, inputs["date_range"])
    except (ValueError, KeyError):
        raise ReportServiceError(CODE_VALIDATION, "报告输入周期不合法，未调用模型") from None
    try:
        stats, material = _parse_input_facts(report_type, inputs)
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        raise ReportServiceError(CODE_VALIDATION, "报告输入事实结构不合法，未调用模型") from None

    payload = caller(settings, report_type, inputs, actor)
    if not isinstance(payload, dict):
        raise ReportServiceError(CODE_UPSTREAM, "Dify 返回了无法识别的结果，未保存草稿")
    try:
        raw_output, run_meta = extract_workflow_output(payload)
    except ValueError:
        raise ReportServiceError(
            CODE_UPSTREAM,
            "Dify 报告工作流未成功返回结果，未保存草稿",
            {"report_type": report_type, "draft_saved": False},
        ) from None
    try:
        employee_ids = _authorized_employee_ids(material) if report_type == "daily_summary" else None
        ticket_refs = _authorized_ticket_refs(material) if report_type == "complaint_weekly" else None
        if report_type == "daily_summary" and not employee_ids:
            raise ValueError("未找到可引用员工材料")
        normalized = validate_report_output(
            report_type, raw_output, employee_ids=employee_ids, ticket_refs=ticket_refs
        )
    except (ValueError, TypeError):
        raise ReportServiceError(
            CODE_VALIDATION,
            "AI 返回内容未通过结构或引用校验，未保存草稿",
            {
                "report_type": report_type,
                "workflow_run_id": run_meta["workflow_run_id"],
                "draft_saved": False,
            },
        ) from None

    period_label = _period_label(report_type, period_start, period_end)
    title = f"{REPORT_TITLES[report_type]}（AI 草稿 · {period_label}）"
    validation = {
        "passed": True,
        "strict_json": True,
        "schema": "whitelist-rebuild",
        "references": {
            "employee_ids": "checked" if report_type == "daily_summary" else "not_applicable",
            "ticket_refs": "checked" if report_type == "complaint_weekly" else "not_applicable",
            "complaint_categories": "checked" if report_type == "complaint_weekly" else "not_applicable",
        },
        "numeric_claims": "not_separately_verified",
    }
    ai_run: dict[str, Any] = {
        "report_type": report_type,
        "report_date": report_date.isoformat(),
        "provider": "dify",
        "primary_model": primary_model,
        **run_meta,
        "validation": validation,
    }
    audit_payload = {
        "operation": "insert_ai_report_draft",
        "report_type": report_type,
        "report_title": title,
        "report_date": report_date.isoformat(),
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "target_table": "report_generation",
        "planned_flags": {"is_formal": 0, "is_current": 0, "version_no": 0, "trigger_source": "ai_draft"},
        "operator_id": actor.id,
        "primary_model": primary_model,
        "generated_content": normalized,
    }
    checker = audit_checker or check_audit
    from schemas.audit import AuditCheckRequest
    try:
        audit_request = AuditCheckRequest(
            module_name="M5-AI-通用报告草稿",
            operator_id=actor.id,
            action_type="db_write",
            target_table="report_generation",
            primary_model=primary_model,
            payload=audit_payload,
            keywords=["AI草稿", "非正式", "需人工审核"],
        )
        audit_result = checker(settings, audit_request)
    except AuditError as exc:
        raise ReportServiceError(
            exc.code,
            exc.message or "独立审计未通过，已阻断 AI 草稿保存",
            {
                "draft_saved": False,
                "ai_verified": True,
                "ai_run": ai_run,
                "audit": exc.data,
            },
        ) from None
    except Exception as exc:
        logger.exception("AI draft audit gate failed: %s", type(exc).__name__)
        raise ReportServiceError(
            CODE_INTERNAL,
            "独立审计未能完成，未保存草稿",
            {"draft_saved": False, "ai_verified": True, "ai_run": ai_run},
        ) from None
    audit_log_id = audit_result.get("audit_log_id") if isinstance(audit_result, dict) else None
    if (
        not isinstance(audit_result, dict)
        or audit_result.get("audit_status") != "approved"
        or isinstance(audit_log_id, bool)
        or not isinstance(audit_log_id, int)
        or audit_log_id <= 0
    ):
        raise ReportServiceError(
            CODE_FORBIDDEN,
            "独立审计未明确批准，未保存草稿",
            {"draft_saved": False, "ai_verified": True, "ai_run": ai_run, "audit": audit_result},
        )
    ai_run["audit"] = {
        key: audit_result.get(key)
        for key in ("audit_log_id", "audit_status", "audit_model", "risk_level", "workflow_run_id")
    }
    ai_run["audit"]["audit_reason"] = str(audit_result.get("audit_reason") or "")[:2000]
    report_html = _render_html(
        report_type,
        title,
        period_label,
        period_start,
        period_end,
        normalized,
        workflow_run_id=run_meta["workflow_run_id"],
        audit_log_id=audit_log_id,
        primary_model=primary_model,
    )
    report_content = {
        "summary": normalized["brief_summary"],
        "report_type": report_type,
        "report_date": report_date.isoformat(),
        "header": {
            "title": title,
            "subtitle": "AI 草稿 · 待人工审核 · 非正式报告",
            "period": period_label,
        },
        "ai_report": normalized,
        "ai_run": ai_run,
    }
    values = {
        "report_type": report_type,
        "report_title": title[:255],
        "report_content": report_content,
        "report_html": report_html,
        "period_start": period_start,
        "period_end": period_end,
        "generated_by": actor.id,
        "status": "completed",
        "sql_stats": stats,
        "version_no": 0,
        "is_formal": 0,
        "is_current": 0,
        "source_report_id": None,
        "trigger_source": "ai_draft",
        "schedule_id": None,
        "template_config": None,
        "department_scope": None,
        "confirmed_by": None,
        "confirmed_at": None,
    }
    saver = persister or (lambda s, v: _persist_ai_draft(s, v))
    try:
        report = saver(settings, values)
    except ReportServiceError:
        raise
    except Exception as exc:
        logger.exception("AI draft persistence failed after approval: %s", type(exc).__name__)
        raise ReportServiceError(CODE_INTERNAL, "AI 草稿保存失败，未生成报告记录") from None
    return {"report": report, "ai_run": ai_run}


__all__ = [
    "AI_REPORT_TYPES",
    "CODE_UNAVAILABLE",
    "CODE_UPSTREAM",
    "CODE_VALIDATION",
    "generate_ai_report_draft",
    "report_ai_available",
    "validate_report_output",
]
