"""员工本人日报的真实写入服务。

身份只取统一会话解析出的 ``Actor``；写入对象恒为本人、日期不能晚于服务端
业务时区今日。草稿和确认提交共用同一张 ``employee_daily_report`` 表，通过
唯一键 (employee_id, report_date) 与不透明 revision 做乐观并发控制。
本模块不调用模型、不自动把草稿改为已提交，也不允许修改他人日报。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pymysql

from config import Settings
from db import db_cursor
from services.report_permissions import Actor
from services.report_service import ReportServiceError

CODE_PARAM = 4001
CODE_FORBIDDEN = 4003
CODE_CONFLICT = 4090
CODE_INTERNAL = 5000
INTERNAL_ROLES = frozenset({"admin", "manager", "team_leader", "employee"})
MAX_LINES = 50
MAX_CONTENT_LINE = 1000
MAX_PLAN_LINE = 1000
MAX_RISK_LINE = 500
_BAD_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
COLUMNS = """
id, employee_id, report_date, raw_content, structured_sections, content, key_progress, risks,
next_plan, status, create_time, update_time
"""


def _forbidden(message: str = "当前账号不能操作员工日报") -> ReportServiceError:
    return ReportServiceError(CODE_FORBIDDEN, message)


def _ensure_internal(actor: Actor) -> None:
    if (
        not isinstance(actor, Actor)
        or actor.status != "normal"
        or actor.user_type not in {"employee", "admin"}
        or actor.role_code not in INTERNAL_ROLES
        or actor.role_status != 1
    ):
        raise _forbidden()


def _business_today(settings: Settings) -> date:
    try:
        tz = ZoneInfo(settings.report_timezone or "Asia/Shanghai")
    except (ZoneInfoNotFoundError, ValueError):
        tz = timezone(timedelta(hours=8))
    return datetime.now(tz).date()


def _coerce_day(value: Any) -> date:
    if isinstance(value, datetime) or isinstance(value, bool):
        raise ReportServiceError(CODE_PARAM, "日报日期不合法")
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or "").strip())
    except ValueError as exc:
        raise ReportServiceError(CODE_PARAM, "日报日期不合法") from exc


def _checked_day(settings: Settings, value: Any) -> date:
    day = _coerce_day(value)
    if day > _business_today(settings):
        raise ReportServiceError(CODE_PARAM, "不能填写未来日期的日报")
    return day


def _parse_lines(raw: str, label: str, *, required: bool, max_chars: int) -> list[str]:
    if not isinstance(raw, str):
        raise ReportServiceError(CODE_PARAM, f"{label}必须是文本")
    text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(text) > 4000:
        raise ReportServiceError(CODE_PARAM, f"{label}超过长度上限")
    if _BAD_CONTROL.search(text):
        raise ReportServiceError(CODE_PARAM, f"{label}含非法控制字符")
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if required and not lines:
        raise ReportServiceError(CODE_PARAM, f"请填写{label}")
    if len(lines) > MAX_LINES:
        raise ReportServiceError(CODE_PARAM, f"{label}最多 {MAX_LINES} 条")
    if any(len(line) > max_chars for line in lines):
        raise ReportServiceError(CODE_PARAM, f"{label}单条不能超过 {max_chars} 字")
    return lines


def normalize_daily_payload(payload: Any) -> dict[str, Any]:
    """按白名单取文本并规范化；拒绝控制字符，行数与单行长度有上限。"""
    raw_text = getattr(payload, "raw_text", None)
    if raw_text is not None:
        if not isinstance(raw_text, str):
            raise ReportServiceError(CODE_PARAM, "日报原文必须是文本")
        if str(getattr(payload, "content", "") or "").strip() or str(getattr(payload, "risks", "") or "").strip() or str(getattr(payload, "next_plan", "") or "").strip():
            raise ReportServiceError(CODE_PARAM, "单框日报与旧版分栏不能混用")
        text = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text:
            raise ReportServiceError(CODE_PARAM, "请填写日报原文")
        if len(text) > 4000:
            raise ReportServiceError(CODE_PARAM, "日报原文不能超过 4000 字")
        if _BAD_CONTROL.search(text):
            raise ReportServiceError(CODE_PARAM, "日报原文含非法控制字符")
        structured = None
        if getattr(payload, "structured_sections", None) is not None:
            from services.voice_draft import normalize_draft

            try:
                structured = normalize_draft(json.dumps(payload.structured_sections, ensure_ascii=False))
            except (TypeError, ValueError):
                raise ReportServiceError(CODE_PARAM, "AI 结构化建议格式不合格；请重新整理，或改为仅保存原文") from None
            if not structured["completed_today"]:
                raise ReportServiceError(CODE_PARAM, "AI 结构化建议没有提取到已完成事项；请重试或改为仅保存原文")
        # 原文是单框模式的唯一事实来源；不按行拆成多栏，也不增加标题或推断结构。
        return {
            "content": "\n".join(structured["completed_today"]) if structured else text,
            "risks": "\n".join(structured["issues_and_risks"]) if structured else "",
            "next_plan": "\n".join(structured["tomorrow_plan"]) if structured else "",
            "key_progress": json.dumps(structured["key_progress"] if structured else [text], ensure_ascii=False),
            "risks_json": json.dumps(structured["issues_and_risks"] if structured else [], ensure_ascii=False),
            "raw_content": text,
            "structured_sections": json.dumps(structured, ensure_ascii=False) if structured else None,
        }
    content_raw = getattr(payload, "content", None)
    risks_raw = getattr(payload, "risks", "")
    plan_raw = getattr(payload, "next_plan", "")
    content = _parse_lines(content_raw, "今日完成的工作", required=True, max_chars=MAX_CONTENT_LINE)
    risks = _parse_lines(risks_raw, "问题与风险", required=False, max_chars=MAX_RISK_LINE)
    plan = _parse_lines(plan_raw, "明日计划", required=False, max_chars=MAX_PLAN_LINE)
    snapshot_parts = ["今日完成的工作：\n" + "\n".join(content)]
    if risks:
        snapshot_parts.append("问题与风险：\n" + "\n".join(risks))
    if plan:
        snapshot_parts.append("明日计划：\n" + "\n".join(plan))
    raw_content = "\n\n".join(snapshot_parts)
    return {
        "content": "\n".join(content),
        "risks": "\n".join(risks),
        "next_plan": "\n".join(plan),
        "key_progress": json.dumps(content, ensure_ascii=False),
        "risks_json": json.dumps(risks, ensure_ascii=False),
        "raw_content": raw_content,
        "structured_sections": None,
    }


def _json_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)] if str(value).strip() else []


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")


def _revision(row: dict[str, Any]) -> str:
    """由整行内容计算的不透明修订令牌，避免秒级 update_time 无法区分连续编辑。"""
    material = [
        str(row.get("id", "")),
        str(row.get("employee_id", "")),
        _iso(row.get("report_date")),
        str(row.get("raw_content") or ""),
        str(row.get("structured_sections") or ""),
        str(row.get("content") or ""),
        str(row.get("key_progress") or ""),
        str(row.get("risks") or ""),
        str(row.get("next_plan") or ""),
        str(row.get("status") or ""),
        _iso(row.get("create_time")),
        _iso(row.get("update_time")),
    ]
    return hashlib.sha256("\x1f".join(material).encode("utf-8")).hexdigest()[:32]


def _append_revision(cur: Any, row: dict[str, Any], event_type: str) -> int:
    """在同一事务内追加提交/撤回快照；失败则整个状态变更回滚。"""
    if event_type not in {"submitted", "withdrawn"}:
        raise ReportServiceError(CODE_INTERNAL, "日报修订事件类型不合法")
    cur.execute(
        "INSERT INTO employee_daily_report_revision "
        "(report_id, employee_id, report_date, event_type, raw_content, structured_sections, "
        "content, key_progress, risks, next_plan, event_time) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())",
        (
            int(row["id"]),
            int(row["employee_id"]),
            _coerce_day(row.get("report_date")),
            event_type,
            str(row.get("raw_content") or ""),
            row.get("structured_sections"),
            str(row.get("content") or ""),
            row.get("key_progress") or "[]",
            row.get("risks") or "[]",
            str(row.get("next_plan") or ""),
        ),
    )
    if not cur.lastrowid:
        raise ReportServiceError(CODE_INTERNAL, "日报修订留痕写入失败，请刷新后核实")
    return int(cur.lastrowid)


def _row_to_item(row: dict[str, Any]) -> dict[str, Any]:
    progress = _json_list(row.get("key_progress"))
    risks = _json_list(row.get("risks"))
    plan = str(row.get("next_plan") or "").strip()
    content = str(row.get("content") or "").strip()
    raw_content = str(row.get("raw_content") or "").strip()
    structured_sections = None
    stored_sections = row.get("structured_sections")
    if stored_sections:
        try:
            parsed_sections = json.loads(stored_sections) if isinstance(stored_sections, str) else stored_sections
            section_keys = ("completed_today", "key_progress", "issues_and_risks", "coordination_needed", "tomorrow_plan")
            if isinstance(parsed_sections, dict) and set(parsed_sections) == set(section_keys) and all(
                isinstance(parsed_sections[k], list) and all(isinstance(v, str) for v in parsed_sections[k]) for k in section_keys
            ):
                structured_sections = parsed_sections
        except (TypeError, ValueError):
            structured_sections = None
    if raw_content and (raw_content == content or structured_sections is not None):
        raw_text = raw_content
    else:
        # 旧版三栏记录：仅用于把既有内容无损放回单框继续编辑，不添加模型推断。
        raw_text = "\n".join(part for part in (content, "\n".join(risks), plan) if part)
    return {
        "id": int(row["id"]),
        "report_date": _iso(row.get("report_date")),
        "status": str(row.get("status") or ""),
        "raw_text": raw_text,
        "structured_sections": structured_sections,
        "completed_today": content,
        "key_progress": progress,
        "risks": risks,
        "risks_text": "\n".join(risks),
        "tomorrow_plan": plan,
        "revision": _revision(row),
        "update_time": _revision(row),
        "created_at": _iso(row.get("create_time")),
        "updated_at": _iso(row.get("update_time")),
        "submitted_at": _iso(row.get("update_time")) if row.get("status") == "submitted" else None,
    }


def get_my_report(settings: Settings, actor: Actor, report_date: date | str) -> dict[str, Any] | None:
    _ensure_internal(actor)
    day = _coerce_day(report_date)
    with db_cursor(settings) as cur:
        cur.execute(
            f"SELECT {COLUMNS} FROM employee_daily_report WHERE employee_id = %s AND report_date = %s LIMIT 1",
            (actor.id, day),
        )
        row = cur.fetchone()
    return _row_to_item(row) if row else None


def list_my_reports(
    settings: Settings,
    actor: Actor,
    *,
    limit: int = 14,
    offset: int = 0,
) -> dict[str, Any]:
    _ensure_internal(actor)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ReportServiceError(CODE_PARAM, "limit 必须在 1 到 50 之间")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 10000:
        raise ReportServiceError(CODE_PARAM, "offset 不合法")
    with db_cursor(settings) as cur:
        cur.execute(
            "SELECT COUNT(*) AS total FROM employee_daily_report WHERE employee_id = %s",
            (actor.id,),
        )
        total = int((cur.fetchone() or {}).get("total") or 0)
        cur.execute(
            f"SELECT {COLUMNS} FROM employee_daily_report WHERE employee_id = %s "
            "ORDER BY report_date DESC, id DESC LIMIT %s OFFSET %s",
            (actor.id, limit, offset),
        )
        rows = cur.fetchall() or []
    return {
        "items": [_row_to_item(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "today": _business_today(settings).isoformat(),
    }


def _write_my_report(
    settings: Settings,
    actor: Actor,
    report_date: date | str,
    payload: Any,
    *,
    submit: bool,
) -> dict[str, Any]:
    _ensure_internal(actor)
    day = _checked_day(settings, report_date)
    fields = normalize_daily_payload(payload)
    expected = getattr(payload, "expected_update_time", None)
    if expected == "":
        expected = None
    target_status = "submitted" if submit else "draft"
    with db_cursor(settings) as cur:
        cur.execute(
            f"SELECT {COLUMNS} FROM employee_daily_report "
            "WHERE employee_id = %s AND report_date = %s FOR UPDATE",
            (actor.id, day),
        )
        row = cur.fetchone()
        if row:
            if row.get("status") != "draft":
                raise ReportServiceError(CODE_CONFLICT, "该日期日报已提交，不能再次保存或重复提交")
            current = _revision(row)
            if not expected or not hmac.compare_digest(str(expected), current):
                raise ReportServiceError(CODE_CONFLICT, "日报已被其他操作更新，请刷新后重新核对")
            if submit:
                cur.execute(
                    "UPDATE employee_daily_report SET raw_content = %s, structured_sections = %s, content = %s, "
                    "key_progress = %s, risks = %s, next_plan = %s, status = 'submitted', "
                    "create_time = NOW(), update_time = NOW() WHERE id = %s AND employee_id = %s AND status = 'draft'",
                    (
                        fields["raw_content"],
                        fields["structured_sections"],
                        fields["content"],
                        fields["key_progress"],
                        fields["risks_json"],
                        fields["next_plan"],
                        int(row["id"]),
                        actor.id,
                    ),
                )
            else:
                cur.execute(
                    "UPDATE employee_daily_report SET raw_content = %s, structured_sections = %s, content = %s, "
                    "key_progress = %s, risks = %s, next_plan = %s, update_time = NOW() "
                    "WHERE id = %s AND employee_id = %s AND status = 'draft'",
                    (
                        fields["raw_content"],
                        fields["structured_sections"],
                        fields["content"],
                        fields["key_progress"],
                        fields["risks_json"],
                        fields["next_plan"],
                        int(row["id"]),
                        actor.id,
                    ),
                )
            if cur.rowcount != 1:
                raise ReportServiceError(CODE_CONFLICT, "日报状态已变更，请刷新后重试")
            row_id = int(row["id"])
        else:
            if expected is not None:
                raise ReportServiceError(CODE_CONFLICT, "日报尚未保存或已被移除，请刷新后重试")
            try:
                cur.execute(
                    "INSERT INTO employee_daily_report "
                    "(employee_id, report_date, raw_content, structured_sections, content, key_progress, risks, next_plan, status) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        actor.id,
                        day,
                        fields["raw_content"],
                        fields["structured_sections"],
                        fields["content"],
                        fields["key_progress"],
                        fields["risks_json"],
                        fields["next_plan"],
                        target_status,
                    ),
                )
            except pymysql.err.IntegrityError as exc:
                raise ReportServiceError(CODE_CONFLICT, "该日期日报已存在，请刷新后重新核对") from exc
            row_id = int(cur.lastrowid)
        cur.execute(
            f"SELECT {COLUMNS} FROM employee_daily_report WHERE id = %s AND employee_id = %s",
            (row_id, actor.id),
        )
        saved = cur.fetchone()
        if not saved:
            raise ReportServiceError(CODE_INTERNAL, "日报写入后读取失败，请刷新核实")
        result: dict[str, Any] = {"report": _row_to_item(saved), "saved": True, "submitted": submit}
        if submit:
            result["revision_event_id"] = _append_revision(cur, saved, "submitted")
        return result


def save_my_draft(
    settings: Settings, actor: Actor, report_date: date | str, payload: Any
) -> dict[str, Any]:
    return _write_my_report(settings, actor, report_date, payload, submit=False)


def submit_my_report(
    settings: Settings, actor: Actor, report_date: date | str, payload: Any
) -> dict[str, Any]:
    return _write_my_report(settings, actor, report_date, payload, submit=True)


def withdraw_my_report(
    settings: Settings, actor: Actor, report_date: date | str, payload: Any
) -> dict[str, Any]:
    """本人仅可撤回归属日为今天、当前确为已提交的日报，恢复为原内容的草稿。"""
    _ensure_internal(actor)
    day = _coerce_day(report_date)
    if day != _business_today(settings):
        raise ReportServiceError(CODE_CONFLICT, "仅今天提交的日报可以撤回修改；历史日期已归档，不能撤回")
    expected = str(getattr(payload, "expected_update_time", "") or "").strip()
    if not expected:
        raise ReportServiceError(CODE_PARAM, "请刷新日报并确认当前修订版本后再撤回")
    with db_cursor(settings) as cur:
        cur.execute(
            f"SELECT {COLUMNS} FROM employee_daily_report "
            "WHERE employee_id = %s AND report_date = %s FOR UPDATE",
            (actor.id, day),
        )
        row = cur.fetchone()
        if not row or row.get("status") != "submitted":
            raise ReportServiceError(CODE_CONFLICT, "该日期当前没有可撤回的已提交日报；请刷新后核对")
        if not hmac.compare_digest(expected, _revision(row)):
            raise ReportServiceError(CODE_CONFLICT, "日报状态已被其他操作更新，请刷新后重新核对")
        cur.execute(
            "UPDATE employee_daily_report SET status = 'draft', update_time = NOW() "
            "WHERE id = %s AND employee_id = %s AND status = 'submitted'",
            (int(row["id"]), actor.id),
        )
        if cur.rowcount != 1:
            raise ReportServiceError(CODE_CONFLICT, "日报状态已变更，请刷新后重试")
        event_id = _append_revision(cur, row, "withdrawn")
        cur.execute(
            f"SELECT {COLUMNS} FROM employee_daily_report WHERE id = %s AND employee_id = %s",
            (int(row["id"]), actor.id),
        )
        saved = cur.fetchone()
        if not saved or saved.get("status") != "draft":
            raise ReportServiceError(CODE_INTERNAL, "日报撤回后读取失败，请刷新核实")
        return {
            "report": _row_to_item(saved),
            "withdrawn": True,
            "withdrawn_at": _iso(saved.get("update_time")),
            "revision_event_id": event_id,
        }
