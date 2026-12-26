"""日报分层管理：仅本人台账、负责人只读范围、管理员全局只读。

权限由角色与启用部门的 ``manager_id`` 实时决定，不信任前端筛选。管理接口
只返回已提交日报正文；下属草稿只出现在名册状态中，不读取为可展示内容。
本模块全部是确定性查询/计算，不调用模型、不写入任何表。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from config import Settings
from db import db_cursor
from services.report_permissions import Actor
from services.report_service import ReportServiceError

CODE_PARAM = 4001
CODE_FORBIDDEN = 4003
INTERNAL_ROLES = frozenset({"admin", "manager", "team_leader", "employee"})
MAX_LEDGER_DAYS = 31

USER_ROWS_SQL = """
SELECT u.id AS user_id, u.real_name, u.department, u.user_type,
       u.status AS user_status, u.contact_info,
       r.role_code, r.role_name, r.status AS role_status,
       p.position_name, p.job_duty
FROM sys_user u
LEFT JOIN sys_role r ON r.id = u.role_id
LEFT JOIN org_position p ON p.user_id = u.id
ORDER BY u.id ASC
"""
DEPT_ROWS_SQL = """
SELECT id, org_name, duty, parent_id, org_level, manager_id, sort_order, status
FROM sys_organization
ORDER BY sort_order ASC, id ASC
"""
REPORT_CONTENT_COLUMNS = """
id, employee_id, report_date, raw_content, content, key_progress, risks,
next_plan, status, create_time, update_time
"""


def _ensure_internal(actor: Actor) -> None:
    if (
        not isinstance(actor, Actor)
        or actor.status != "normal"
        or actor.user_type not in {"employee", "admin"}
        or actor.role_code not in INTERNAL_ROLES
        or actor.role_status != 1
    ):
        raise ReportServiceError(CODE_FORBIDDEN, "当前账号不能使用日报管理功能")


def _zone(settings: Settings) -> ZoneInfo | timezone:
    try:
        return ZoneInfo(settings.report_timezone or "Asia/Shanghai")
    except (ZoneInfoNotFoundError, ValueError):
        return timezone(timedelta(hours=8))


def business_today(settings: Settings, now: datetime | None = None) -> date:
    moment = now or datetime.now(_zone(settings))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_zone(settings))
    return moment.astimezone(_zone(settings)).date()


def _coerce_date(value: Any, label: str = "日期") -> date:
    if isinstance(value, datetime) or isinstance(value, bool):
        raise ReportServiceError(CODE_PARAM, f"{label}不合法")
    if isinstance(value, date):
        return value
    try:
        result = date.fromisoformat(str(value or "").strip())
    except ValueError as exc:
        raise ReportServiceError(CODE_PARAM, f"{label}不合法") from exc
    if result.year < 2000 or result.year > 2100:
        raise ReportServiceError(CODE_PARAM, f"{label}超出支持范围")
    return result


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")


def _json_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _submitted_local_date(value: Any, settings: Settings) -> date | None:
    """提交时间在业务时区的日历日；数据库 DATETIME 无时区，按业务时区解释。"""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, datetime):
        return None
    tz = _zone(settings)
    if value.tzinfo is not None:
        return value.astimezone(tz).date()
    return value.date()


def completeness(row: dict[str, Any] | None) -> dict[str, Any]:
    """只统计真实模型中的三个独立区块，所有区块都是本人已写内容。"""
    if not row:
        return {
            "filled": 0,
            "total": 3,
            "fields": [
                {"key": "completed_today", "label": "今日完成的工作", "filled": False},
                {"key": "risks", "label": "问题与风险", "filled": False},
                {"key": "tomorrow_plan", "label": "明日计划", "filled": False},
            ],
        }
    content = str(row.get("content") or "").strip()
    risks = _json_list(row.get("risks"))
    plan = str(row.get("next_plan") or "").strip()
    values = [bool(content), bool(risks), bool(plan)]
    return {
        "filled": sum(1 for value in values if value),
        "total": 3,
        "fields": [
            {"key": "completed_today", "label": "今日完成的工作", "filled": values[0]},
            {"key": "risks", "label": "问题与风险", "filled": values[1]},
            {"key": "tomorrow_plan", "label": "明日计划", "filled": values[2]},
        ],
    }


def _own_content(row: dict[str, Any]) -> dict[str, Any]:
    progress = _json_list(row.get("key_progress"))
    completed = str(row.get("content") or "").strip()
    risks = _json_list(row.get("risks"))
    return {
        "completed_today": completed,
        "key_progress": progress,
        "risks": risks,
        "risks_text": "\n".join(risks),
        "tomorrow_plan": str(row.get("next_plan") or "").strip(),
        "completeness": completeness(row),
    }


def build_my_ledger(
    rows: list[dict[str, Any]],
    actor: Actor,
    start: date,
    end: date,
    today: date,
    settings: Settings,
) -> dict[str, Any]:
    """从仅属于本人（调用端已限定 employee_id）的行生成逐日台账。"""
    by_day: dict[date, dict[str, Any]] = {}
    for row in rows:
        if int(row.get("employee_id") or 0) != actor.id:
            continue
        rd = row.get("report_date")
        if isinstance(rd, datetime):
            rd = rd.date()
        if isinstance(rd, date):
            by_day[rd] = row
    items: list[dict[str, Any]] = []
    counts = {"submitted": 0, "draft": 0, "missing": 0, "on_time": 0, "late": 0, "overdue": 0, "today_pending": 0}
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        row = by_day.get(day)
        status = str(row.get("status")) if row else "missing"
        if status not in {"submitted", "draft"}:
            status = "missing"
        timing = "not_applicable"
        submitted_at = None
        if status == "submitted":
            counts["submitted"] += 1
            submitted_at = _iso(row.get("update_time")) if row else None
            submitted_day = _submitted_local_date(row.get("update_time"), settings) if row else None
            if submitted_day is not None and submitted_day <= day:
                timing = "on_time"
                counts["on_time"] += 1
            else:
                timing = "late"
                counts["late"] += 1
        elif day < today:
            counts["overdue"] += 1
            timing = "overdue"
            if status == "draft":
                counts["draft"] += 1
            else:
                counts["missing"] += 1
        elif day == today:
            timing = "pending"
            counts["today_pending"] += 1
            if status == "draft":
                counts["draft"] += 1
            else:
                counts["missing"] += 1
        item: dict[str, Any] = {
            "date": day.isoformat(),
            "status": status,
            "timing": timing,
            "report_id": int(row["id"]) if row else None,
            "submitted_at": submitted_at,
            "updated_at": _iso(row.get("update_time")) if row else None,
            "completeness": completeness(row),
        }
        if row:
            item.update(_own_content(row))
        items.append(item)
    items.reverse()
    counts["total_days"] = len(items)
    counts["today"] = today.isoformat()
    return {"range": {"start_date": start.isoformat(), "end_date": end.isoformat()}, "summary": counts, "items": items}


def get_my_ledger(settings: Settings, actor: Actor, start_date: Any, end_date: Any) -> dict[str, Any]:
    _ensure_internal(actor)
    start = _coerce_date(start_date, "开始日期")
    end = _coerce_date(end_date, "结束日期")
    today = business_today(settings)
    if start > end:
        raise ReportServiceError(CODE_PARAM, "开始日期不能晚于结束日期")
    if end > today:
        raise ReportServiceError(CODE_PARAM, "结束日期不能晚于今天")
    if (end - start).days + 1 > MAX_LEDGER_DAYS:
        raise ReportServiceError(CODE_PARAM, "个人台账一次最多查询 31 天")
    with db_cursor(settings) as cur:
        cur.execute(
            f"SELECT {REPORT_CONTENT_COLUMNS} FROM employee_daily_report "
            "WHERE employee_id = %s AND report_date >= %s AND report_date <= %s "
            "ORDER BY report_date DESC, id DESC",
            (actor.id, start, end),
        )
        rows = list(cur.fetchall() or [])
    return build_my_ledger(rows, actor, start, end, today, settings)


def _active_internal_users(user_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for row in user_rows:
        if (
            str(row.get("user_status") or row.get("status") or "") == "normal"
            and row.get("user_type") in {"employee", "admin"}
            and row.get("role_code") in INTERNAL_ROLES
            and int(row.get("role_status") or 0) == 1
        ):
            result.append(row)
    return result


def roster_from_rows(user_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """应交/下属员工名册：正常启用的 employee 账号且角色启用；不含 admin。"""
    result = []
    for row in _active_internal_users(user_rows):
        if row.get("user_type") != "employee":
            continue
        result.append(
            {
                "employee_id": int(row["user_id"]),
                "real_name": str(row.get("real_name") or ""),
                "department": str(row.get("department") or ""),
                "role_code": row.get("role_code"),
                "role_label": row.get("role_name"),
                "position_name": row.get("position_name"),
                "job_duty": row.get("job_duty"),
            }
        )
    return result


def managed_departments_for(actor: Actor, departments: list[dict[str, Any]], roster: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """仅 `manager_id=actor.id` 的启用部门；不凭角色、部门文字或上级继承。"""
    _ensure_internal(actor)
    is_admin = actor.user_type == "admin" or actor.role_code == "admin"
    if is_admin:
        selected = [d for d in departments if int(d.get("status") or 0) == 1]
    else:
        selected = [
            d for d in departments
            if int(d.get("status") or 0) == 1
            and d.get("manager_id") is not None
            and int(d["manager_id"]) == actor.id
        ]
    names = {str(d.get("org_name") or "") for d in selected}
    member_counts: dict[str, int] = {}
    for member in roster:
        if member["employee_id"] == actor.id and not is_admin:
            continue
        if member["department"] in names:
            member_counts[member["department"]] = member_counts.get(member["department"], 0) + 1
    return [
        {
            "id": int(d["id"]),
            "name": str(d.get("org_name") or ""),
            "duty": d.get("duty"),
            "member_count": int(member_counts.get(str(d.get("org_name") or ""), 0)),
        }
        for d in selected
    ]


def authorize_managed_roster(
    actor: Actor,
    user_rows: list[dict[str, Any]],
    departments: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """返回 (全部内部用户、授权下属名册、授权的启用部门)。"""
    _ensure_internal(actor)
    active_users = _active_internal_users(user_rows)
    roster = roster_from_rows(user_rows)
    departments = managed_departments_for(actor, departments, roster)
    is_admin = actor.user_type == "admin" or actor.role_code == "admin"
    allowed = []
    for member in roster:
        if not is_admin and member["employee_id"] == actor.id:
            continue
        if is_admin or member["department"] in {d["name"] for d in departments}:
            allowed.append(member)
    return active_users, allowed, departments


def _status_and_timing(row: dict[str, Any] | None, report_date: date, today: date, settings: Settings) -> tuple[str, str, str | None]:
    if row and row.get("status") == "submitted":
        submitted = _iso(row.get("update_time"))
        submitted_day = _submitted_local_date(row.get("update_time"), settings)
        return "submitted", ("on_time" if submitted_day is not None and submitted_day <= report_date else "late"), submitted
    if row and row.get("status") == "draft":
        return "draft", ("overdue" if report_date < today else "pending"), None
    return "missing", ("overdue" if report_date < today else "pending"), None


def build_management_ledger(
    allowed_roster: list[dict[str, Any]],
    departments: list[dict[str, Any]],
    report_rows: list[dict[str, Any]],
    report_date: date,
    today: date,
    settings: Settings,
    *,
    department_id: int | None = None,
    status_filter: str | None = None,
) -> dict[str, Any]:
    if status_filter not in {None, "", "submitted", "draft", "missing"}:
        raise ReportServiceError(CODE_PARAM, "status 只支持 submitted、draft、missing")
    dept_names = {d["name"]: int(d["id"]) for d in departments}
    if department_id is not None:
        if department_id not in dept_names.values():
            raise ReportServiceError(CODE_FORBIDDEN, "当前账号不能管理该部门")
        selected_names = {name for name, ident in dept_names.items() if ident == department_id}
    else:
        selected_names = set(dept_names)
    scope_members = [m for m in allowed_roster if m["department"] in selected_names]
    rows_by_employee: dict[int, dict[str, Any]] = {}
    for row in report_rows:
        if row.get("report_date") == report_date or _iso(row.get("report_date")) == report_date.isoformat():
            rows_by_employee[int(row["employee_id"])] = row
    members = []
    counts = {"due": 0, "submitted": 0, "unsubmitted": 0, "on_time": 0, "late": 0, "overdue": 0, "draft": 0, "missing": 0}
    for member in scope_members:
        row = rows_by_employee.get(member["employee_id"])
        status, timing, submitted_at = _status_and_timing(row, report_date, today, settings)
        counts["due"] += 1
        if status == "submitted":
            counts["submitted"] += 1
            counts["on_time" if timing == "on_time" else "late"] += 1
        else:
            counts["unsubmitted"] += 1
            counts["draft" if status == "draft" else "missing"] += 1
            if report_date < today:
                counts["overdue"] += 1
        item = {
            "employee_id": member["employee_id"],
            "real_name": member["real_name"],
            "department_id": dept_names.get(member["department"]),
            "department_name": member["department"],
            "position_name": member.get("position_name"),
            "status": status,
            "timing": timing,
            "submitted_at": submitted_at,
            "updated_at": _iso(row.get("update_time")) if row else None,
        }
        members.append(item)
    counts["submission_rate"] = round(counts["submitted"] * 100.0 / counts["due"], 2) if counts["due"] else 0.0
    visible = members if not status_filter else [m for m in members if m["status"] == status_filter]
    return {
        "report_date": report_date.isoformat(),
        "today": today.isoformat(),
        "summary": counts,
        "departments": departments,
        "selected_department_id": department_id,
        "status_filter": status_filter or None,
        "members": visible,
        "scope_member_count": len(members),
        "visible_count": len(visible),
    }


def _load_rows(settings: Settings) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    with db_cursor(settings) as cur:
        cur.execute(USER_ROWS_SQL)
        users = list(cur.fetchall() or [])
        cur.execute(DEPT_ROWS_SQL)
        departments = list(cur.fetchall() or [])
    return users, departments


def get_manage_scope(settings: Settings, actor: Actor) -> dict[str, Any]:
    _ensure_internal(actor)
    users, departments = _load_rows(settings)
    _, allowed, allowed_depts = authorize_managed_roster(actor, users, departments)
    is_admin = actor.user_type == "admin" or actor.role_code == "admin"
    return {
        "today": business_today(settings).isoformat(),
        "is_admin": is_admin,
        "can_manage": bool(allowed_depts or is_admin),
        "departments": allowed_depts,
        "employee_count": len(allowed),
        "members": [{"employee_id": m["employee_id"], "real_name": m["real_name"], "department": m["department"]} for m in allowed],
    }


def get_manage_ledger(
    settings: Settings,
    actor: Actor,
    report_date: Any,
    *,
    department_id: int | None = None,
    status_filter: str | None = None,
) -> dict[str, Any]:
    _ensure_internal(actor)
    day = _coerce_date(report_date, "日报日期")
    today = business_today(settings)
    if day > today:
        raise ReportServiceError(CODE_PARAM, "不能查看未来日期的管理台账")
    users, departments = _load_rows(settings)
    _, allowed, allowed_depts = authorize_managed_roster(actor, users, departments)
    if not allowed_depts:
        raise ReportServiceError(CODE_FORBIDDEN, "当前账号没有负责的启用部门，不能查看管理台账")
    if department_id is not None and department_id not in {d["id"] for d in allowed_depts}:
        raise ReportServiceError(CODE_FORBIDDEN, "当前账号不能管理该部门")
    with db_cursor(settings) as cur:
        cur.execute(
            f"SELECT {REPORT_CONTENT_COLUMNS} FROM employee_daily_report WHERE report_date = %s",
            (day,),
        )
        rows = list(cur.fetchall() or [])
    result = build_management_ledger(
        allowed, allowed_depts, rows, day, today, settings,
        department_id=department_id, status_filter=status_filter,
    )
    result["is_admin"] = actor.user_type == "admin" or actor.role_code == "admin"
    return result


def get_managed_report(
    settings: Settings,
    actor: Actor,
    employee_id: int,
    report_date: Any,
) -> dict[str, Any]:
    _ensure_internal(actor)
    if isinstance(employee_id, bool) or not isinstance(employee_id, int) or employee_id <= 0:
        raise ReportServiceError(CODE_PARAM, "员工编号不合法")
    day = _coerce_date(report_date, "日报日期")
    today = business_today(settings)
    if day > today:
        raise ReportServiceError(CODE_PARAM, "不能查看未来日期的日报")
    users, departments = _load_rows(settings)
    _, allowed, _ = authorize_managed_roster(actor, users, departments)
    # 下属、缺失、越权统一同一业务错误，避免以错误差异探测他人日报状态。
    target = next((m for m in allowed if m["employee_id"] == employee_id), None)
    if target is None:
        raise ReportServiceError(CODE_FORBIDDEN, "不能查看该员工该日期的已提交日报")
    with db_cursor(settings) as cur:
        cur.execute(
            f"SELECT {REPORT_CONTENT_COLUMNS} FROM employee_daily_report "
            "WHERE employee_id = %s AND report_date = %s LIMIT 1",
            (employee_id, day),
        )
        row = cur.fetchone()
    if not row or row.get("status") != "submitted":
        raise ReportServiceError(CODE_FORBIDDEN, "不能查看该员工该日期的已提交日报")
    status, timing, submitted_at = _status_and_timing(row, day, today, settings)
    content = _own_content(row)
    return {
        "employee_id": employee_id,
        "real_name": target["real_name"],
        "department_name": target["department"],
        "position_name": target.get("position_name"),
        "report_date": day.isoformat(),
        "status": status,
        "timing": timing,
        "submitted_at": submitted_at,
        "read_only": True,
        **content,
    }
