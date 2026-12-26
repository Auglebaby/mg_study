"""真实组织目录与 M3-06 确定性查询（不调用模型）。

目录仅向已登录内部账号开放，输出字段全为白名单；负责人以启用部门
``manager_id`` 明确指定为准。员工直接负责人只由其所属启用部门的唯一
负责人推导，不猜测、不继承、不输出原始联系方式或 wecom_userid。
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from config import Settings
from db import db_cursor
from services.daily_management import USER_ROWS_SQL, DEPT_ROWS_SQL, CODE_FORBIDDEN
from services.org_service import mask_contact_info
from services.report_permissions import Actor
from services.report_service import ReportServiceError

CODE_PARAM = 4001
INTERNAL_ROLES = frozenset({"admin", "manager", "team_leader", "employee"})
MAX_QUERY_CHARS = 500
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _ensure_internal(actor: Actor) -> None:
    if (
        not isinstance(actor, Actor)
        or actor.status != "normal"
        or actor.user_type not in {"employee", "admin"}
        or actor.role_code not in INTERNAL_ROLES
        or actor.role_status != 1
    ):
        raise ReportServiceError(CODE_FORBIDDEN, "当前账号不能查看企业组织信息")


def _safe_contact(value: Any) -> str | None:
    """只展示能确认已经掩码的工作联系方式，不把普通字符串原样输出。"""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    masked = mask_contact_info(raw)
    if masked and "*" in masked:
        return masked
    return "已登记（已脱敏）"


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _valid_people(user_rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    valid: dict[int, dict[str, Any]] = {}
    for row in user_rows:
        if (
            str(row.get("user_status") or row.get("status") or "") == "normal"
            and row.get("user_type") in {"employee", "admin"}
            and row.get("role_code") in INTERNAL_ROLES
            and int(row.get("role_status") or 0) == 1
        ):
            valid[int(row["user_id"])] = row
    return valid


def build_directory(
    departments: list[dict[str, Any]],
    user_rows: list[dict[str, Any]],
    *,
    generated_at: str | None = None,
) -> dict[str, Any]:
    people = _valid_people(user_rows)
    active = sorted(
        [d for d in departments if int(d.get("status") or 0) == 1],
        key=lambda d: (int(d.get("sort_order") or 0), int(d.get("id") or 0)),
    )
    active_ids = {int(d["id"]) for d in active}
    name_count: dict[str, int] = {}
    for d in active:
        name = str(d.get("org_name") or "")
        name_count[name] = name_count.get(name, 0) + 1
    name_to_dept = {
        str(d.get("org_name") or ""): int(d["id"])
        for d in active
        if name_count.get(str(d.get("org_name") or "")) == 1
    }
    employees = [
        row for row in people.values() if row.get("user_type") == "employee"
    ]
    by_dept_name: dict[str, list[dict[str, Any]]] = {}
    for row in employees:
        by_dept_name.setdefault(str(row.get("department") or ""), []).append(row)
    for rows in by_dept_name.values():
        rows.sort(key=lambda r: int(r["user_id"]))

    def person_public(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {
            "user_id": int(row["user_id"]),
            "real_name": str(row.get("real_name") or ""),
            "position_name": row.get("position_name"),
            "job_duty": row.get("job_duty"),
            "role_code": row.get("role_code"),
            "role_label": row.get("role_name"),
            "contact_info_masked": _safe_contact(row.get("contact_info")),
        }

    def department_ref(ident: int) -> dict[str, Any] | None:
        found = next((d for d in active if int(d["id"]) == ident), None)
        if not found:
            return None
        raw_manager = people.get(_optional_int(found.get("manager_id")) or 0)
        if raw_manager is None:
            raw_manager = None
        return {
            "id": ident,
            "name": str(found.get("org_name") or ""),
            "duty": found.get("duty"),
            "manager_id": int(raw_manager["user_id"]) if raw_manager else None,
            "manager_name": str(raw_manager.get("real_name") or "") if raw_manager else None,
            "manager_available": raw_manager is not None,
        }

    flat: list[dict[str, Any]] = []
    for d in active:
        ident = int(d["id"])
        parent_id = _optional_int(d.get("parent_id"))
        if parent_id not in active_ids or parent_id == ident:
            parent_id = None
        manager_row = people.get(_optional_int(d.get("manager_id")) or 0)
        name = str(d.get("org_name") or "")
        children = [
            {"id": int(c["id"]), "name": str(c.get("org_name") or "")}
            for c in active
            if _optional_int(c.get("parent_id")) == ident and int(c["id"]) != ident
        ]
        members = [
            {
                "user_id": int(row["user_id"]),
                "real_name": str(row.get("real_name") or ""),
                "position_name": row.get("position_name"),
                "job_duty": row.get("job_duty"),
                "role_label": row.get("role_name"),
                "contact_info_masked": _safe_contact(row.get("contact_info")),
            }
            for row in by_dept_name.get(name, [])
        ]
        flat.append(
            {
                "id": ident,
                "name": name,
                "duty": d.get("duty"),
                "parent_id": parent_id,
                "parent": department_ref(parent_id) if parent_id is not None else None,
                "level": _optional_int(d.get("org_level")),
                "sort_order": int(d.get("sort_order") or 0),
                "manager_id": int(manager_row["user_id"]) if manager_row else None,
                "manager_name": str(manager_row.get("real_name") or "") if manager_row else None,
                "manager_available": manager_row is not None,
                "manager": person_public(manager_row),
                "member_count": len(members),
                "members": members,
                "children": children,
            }
        )
    leaders: list[dict[str, Any]] = []
    manager_ids: list[int] = []
    for d in active:
        row = people.get(_optional_int(d.get("manager_id")) or 0)
        if row is not None and int(row["user_id"]) not in manager_ids:
            manager_ids.append(int(row["user_id"]))
    for mid in sorted(manager_ids):
        row = people[mid]
        managed = []
        for d in active:
            if _optional_int(d.get("manager_id")) != mid:
                continue
            parent_id = _optional_int(d.get("parent_id"))
            if parent_id not in active_ids or parent_id == int(d["id"]):
                parent_id = None
            managed.append(
                {
                    "id": int(d["id"]),
                    "name": str(d.get("org_name") or ""),
                    "parent": department_ref(parent_id) if parent_id is not None else None,
                    "child_departments": [
                        {"id": int(c["id"]), "name": str(c.get("org_name") or "")}
                        for c in active
                        if _optional_int(c.get("parent_id")) == int(d["id"]) and int(c["id"]) != int(d["id"])
                    ],
                }
            )
        base = person_public(row) or {}
        leaders.append({**base, "managed_departments": managed})
    now = generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "generated_at": now,
        "data_mode": "database",
        "stats": {
            "department_count": len(active),
            "employee_count": len(employees),
            "leader_count": len(leaders),
            "configured_manager_slots": sum(1 for d in active if people.get(_optional_int(d.get("manager_id")) or 0) is not None),
        },
        "departments": flat,
        "leaders": leaders,
        "name_to_department_id": name_to_dept,
    }


def get_org_directory(settings: Settings, actor: Actor) -> dict[str, Any]:
    _ensure_internal(actor)
    with db_cursor(settings) as cur:
        cur.execute(DEPT_ROWS_SQL)
        departments = list(cur.fetchall() or [])
        cur.execute(USER_ROWS_SQL)
        users = list(cur.fetchall() or [])
    return build_directory(departments, users)


def _public_people(directory: dict[str, Any]) -> list[dict[str, Any]]:
    """用于查询的目录人物（内部员工+有效负责人），不含原始敏感字段。"""
    merged: dict[int, dict[str, Any]] = {}
    for dept in directory.get("departments", []):
        for member in dept.get("members", []):
            merged.setdefault(int(member["user_id"]), {**member, "department_name": dept.get("name")})
        manager = dept.get("manager")
        if manager and int(manager["user_id"]) not in merged:
            merged[int(manager["user_id"])] = {**manager, "department_name": None}
    # 负责人在 leader 中有职务信息；补全已有人员记录。
    for leader in directory.get("leaders", []):
        mid = int(leader["user_id"])
        merged.setdefault(mid, dict(leader))
        if not merged[mid].get("job_duty"):
            merged[mid]["job_duty"] = leader.get("job_duty")
        if not merged[mid].get("contact_info_masked"):
            merged[mid]["contact_info_masked"] = leader.get("contact_info_masked")
    return list(merged.values())


def _find_department(directory: dict[str, Any], query: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    found = [d for d in directory.get("departments", []) if d.get("name") and str(d["name"]) in query]
    if found:
        # 名称互相包含时取最长的一个；若仍有多个不同部门，由调用端要求澄清。
        max_len = max(len(str(d["name"])) for d in found)
        found = [d for d in found if len(str(d["name"])) == max_len]
        return (found[0] if len(found) == 1 else None), found
    return None, []


def _find_people(directory: dict[str, Any], query: str) -> list[dict[str, Any]]:
    found = []
    for person in _public_people(directory):
        name = str(person.get("real_name") or "")
        if name and name in query:
            found.append(person)
    # 同时提到多人时不擅自挑一个。
    found.sort(key=lambda p: query.index(str(p["real_name"])))
    # 同一姓名会被合并；不同 id 同名保留为歧义。
    return found


def _dept_card(dept: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "department",
        "id": int(dept["id"]),
        "name": dept.get("name"),
        "manager_name": dept.get("manager_name"),
        "member_count": int(dept.get("member_count") or 0),
        "parent_name": (dept.get("parent") or {}).get("name"),
    }


def _person_card(person: dict[str, Any], directory: dict[str, Any]) -> dict[str, Any]:
    leader = next((x for x in directory.get("leaders", []) if int(x["user_id"]) == int(person["user_id"])), None)
    return {
        "kind": "leader" if leader else "employee",
        "id": int(person["user_id"]),
        "name": person.get("real_name"),
        "department_name": person.get("department_name"),
        "position_name": person.get("position_name"),
        "role_label": person.get("role_label"),
        "managed_departments": [x["name"] for x in (leader or {}).get("managed_departments", [])],
    }


def query_org_directory(actor: Actor, query: Any, directory: dict[str, Any]) -> dict[str, Any]:
    _ensure_internal(actor)
    if not isinstance(query, str):
        raise ReportServiceError(CODE_PARAM, "请输入要查询的组织问题")
    if _CONTROL.search(query):
        raise ReportServiceError(CODE_PARAM, "问题含非法控制字符，请重新输入")
    text = " ".join(query.split()).strip()
    if not text:
        raise ReportServiceError(CODE_PARAM, "请输入要查询的组织问题")
    if len(text) > MAX_QUERY_CHARS:
        raise ReportServiceError(CODE_PARAM, f"组织查询一次不能超过 {MAX_QUERY_CHARS} 字")
    departments = directory.get("departments", [])
    leaders = directory.get("leaders", [])
    suggestions = ["公司有哪些部门？", "教务与学生服务部的负责人是谁？", "林班主任负责哪些部门？"]
    data_mode = directory.get("data_mode", "database")

    def reply(intent: str, answer: str, matches: list[dict[str, Any]], suggestions_out: list[str] | None = None, citations: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        return {
            "intent": intent,
            "answer_text": answer,
            "matches": matches,
            "citations": citations if citations is not None else [
                {"type": m.get("kind"), "id": m.get("id"), "name": m.get("name") or m.get("title")} for m in matches
            ],
            "suggestions": suggestions_out if suggestions_out is not None else suggestions,
            "data_mode": data_mode,
        }

    # “我/我的”仅以服务器会话 actor.id 解析，不接受前端指定身份。
    if any(word in text for word in ("我的", "我负责", "我所在", "我在哪", "我向谁", "我的上级", "我的负责人", "我的部门")):
        me = next((p for p in _public_people(directory) if int(p["user_id"]) == actor.id), None)
        if me is None:
            return reply("not_found", "当前账号没有可匹配的组织目录信息。", [], suggestions)
        if "我负责" in text or "我的部门" in text and "在" not in text:
            mine = next((l for l in leaders if int(l["user_id"]) == actor.id), None)
            if mine and mine.get("managed_departments") and ("负责" in text or "管理" in text):
                names = "、".join(x["name"] for x in mine["managed_departments"])
                return reply("person", f"你（{actor.real_name}）目前明确负责：{names}。", [{"kind": "leader", **{k: mine.get(k) for k in ("id", "name")}, "id": int(mine["user_id"]), "name": mine["real_name"], "managed_departments": [x["name"] for x in mine["managed_departments"]]}], suggestions, [{"type": "employee", "id": actor.id, "name": actor.real_name}])
        if "负责人" in text or "上级" in text or "向谁" in text or "汇报" in text or "主管" in text:
            person_detail = _detail_for_person(actor.id, directory)
            if person_detail is None:
                return reply("not_found", "暂无该账号的组织关系信息。", [], suggestions)
            return _person_reply(person_detail, directory, text, reply, suggestions)
        person_detail = _detail_for_person(actor.id, directory)
        if person_detail is None:
            return reply("not_found", "暂无该账号的组织关系信息。", [], suggestions)
        return _person_reply(person_detail, directory, text, reply, suggestions)

    mentioned_dept, multi_dept = _find_department(directory, text)
    people_mentioned = _find_people(directory, text)
    if len(multi_dept) > 1:
        names = "、".join(str(d["name"]) for d in multi_dept)
        return reply("clarify", f"你同时提到了多个部门：{names}。请一次询问一个部门或一位负责人。", [_dept_card(d) for d in multi_dept], suggestions)
    if len(people_mentioned) > 1 and len({int(p["user_id"]) for p in people_mentioned}) > 1:
        names = "、".join(str(p.get("real_name")) for p in people_mentioned)
        return reply("clarify", f"你同时提到了多位人员：{names}。请一次询问一位负责人或员工。", [_person_card(p, directory) for p in people_mentioned], suggestions)
    # 若同时出现人名与部门名，带“负责该部门是谁”通常部门更相关；问人名负责部门则人名优先。
    person_question = any(w in text for w in ("负责", "管理", "上级", "汇报", "主管", "岗位", "职责", "联系", "在哪个部门", "属于"))
    if people_mentioned and (mentioned_dept is None or person_question or "谁" not in text):
        person = people_mentioned[0]
        detail = _detail_for_person(int(person["user_id"]), directory)
        if detail is None:
            return reply("not_found", "未在当前组织目录中找到该人员的详细信息。", [], suggestions)
        return _person_reply(detail, directory, text, reply, suggestions)
    if mentioned_dept is not None:
        dept_id = int(mentioned_dept["id"])
        dept = mentioned_dept
        # 优先使用目录最新记录，避免重复对象字段不同。
        dept = next((d for d in departments if int(d["id"]) == dept_id), dept)
        return _department_reply(dept, directory, text, reply, suggestions)
    if any(w in text for w in ("有哪些部门", "组织架构", "组织架构图", "部门列表", "人员名单", "组织概览", "多少个部门", "多少人", "多少人", "公司结构")):
        names = "、".join(str(d["name"]) for d in departments)
        stats = directory.get("stats", {})
        answer = f"当前组织目录共有 {stats.get('department_count', len(departments))} 个启用部门、{stats.get('employee_count', 0)} 名内部员工；部门包括：{names}。"
        return reply("overview", answer, [_dept_card(d) for d in departments[:5]], ["教务与学生服务部的负责人是谁？", "教务与学生服务部有哪些成员？"], [{"type": "directory", "id": "overview", "name": "组织目录"}])
    return reply("clarify", "我还不能确定你想查询哪个部门或哪位负责人。请补充部门全称（如“教务与学生服务部”）或姓名（如“林班主任”）。", [], suggestions)


def _person_dept(directory: dict[str, Any], person: dict[str, Any]) -> dict[str, Any] | None:
    dept_name = person.get("department_name")
    if dept_name:
        exact = [d for d in directory.get("departments", []) if d.get("name") == dept_name]
        if len(exact) == 1:
            return exact[0]
    uid = int(person["user_id"])
    member_depts = [d for d in directory.get("departments", []) if any(int(m["user_id"]) == uid for m in d.get("members", []))]
    if len(member_depts) == 1:
        return member_depts[0]
    return None


def _detail_for_person(user_id: int, directory: dict[str, Any]) -> dict[str, Any] | None:
    person = next((p for p in _public_people(directory) if int(p["user_id"]) == user_id), None)
    if person is None:
        return None
    dept = _person_dept(directory, person)
    leader = next((l for l in directory.get("leaders", []) if int(l["user_id"]) == user_id), None)
    return {"person": person, "department": dept, "leader": leader}


def _person_reply(detail: dict[str, Any], directory: dict[str, Any], text: str, reply: Any, suggestions: list[str]) -> dict[str, Any]:
    person = detail["person"]
    dept = detail.get("department")
    leader = detail.get("leader")
    name = person.get("real_name")
    position = person.get("position_name") or "岗位暂无登记"
    role = person.get("role_label") or person.get("role_code") or "内部成员"
    contact = person.get("contact_info_masked") or "暂无已登记工作联系方式"
    duty = person.get("job_duty") or "暂无职责说明"
    managed = (leader or {}).get("managed_departments", [])
    pieces: list[str] = []
    if managed:
        pieces.append(f"{name}（{position}，{role}）明确负责：" + "、".join(f"{d['name']}（负责人；{d.get('duty') or '暂无部门职责说明'}）" for d in managed) + "。")
    else:
        pieces.append(f"{name}（{position}，{role}）当前不是任何启用部门明确指定的负责人。")
    if dept:
        parent = dept.get("parent")
        manager = dept.get("manager") or {}
        manager_self = dept.get("manager_id") == int(person["user_id"])
        dept_line = f"所属部门：{dept['name']}，部门负责人：{dept.get('manager_name') or '暂无有效负责人'}"
        if manager_self:
            dept_line += "（本人）"
        if parent:
            parent_mgr = parent.get("manager_name") or "暂无有效负责人"
            dept_line += f"；上级部门：{parent.get('name')}（负责人：{parent_mgr}）"
        pieces.append(dept_line + "。")
    else:
        pieces.append("所属部门：暂无与启用组织精确匹配的部门。")
    pieces.append(f"岗位职责：{duty}。工作联系方式（脱敏）：{contact}。")
    if any(w in text for w in ("上级", "向谁", "汇报")):
        if dept and dept.get("manager_id") and dept.get("manager_id") != int(person["user_id"]) and dept.get("manager"):
            pieces.append(f"直接负责人为：{dept.get('manager_name')}。")
        else:
            pieces.append("组织数据未登记其本人的直接上级负责人；负责人卡会分别列出所负责部门及其上级部门。")
    card = _person_card(person, directory)
    citations = [{"type": "employee", "id": int(person["user_id"]), "name": name}]
    if dept:
        citations.append({"type": "department", "id": int(dept["id"]), "name": dept["name"]})
    return reply("person", "".join(pieces), [card], suggestions, citations)


def _department_reply(dept: dict[str, Any], directory: dict[str, Any], text: str, reply: Any, suggestions: list[str]) -> dict[str, Any]:
    name = dept.get("name")
    manager_name = dept.get("manager_name")
    manager = dept.get("manager")
    manager_line = f"负责人：{manager_name}（{manager.get('position_name') or '岗位暂无登记'}，{manager.get('role_label') or '内部成员'}）" if manager else "当前未配置有效负责人"
    contact = (manager or {}).get("contact_info_masked") if manager else None
    duty = dept.get("duty") or "暂无部门职责说明"
    parent = dept.get("parent")
    children = dept.get("children", [])
    members = dept.get("members", [])
    parent_line = f"上级部门：{parent['name']}（负责人：{parent.get('manager_name') or '暂无有效负责人'}）" if parent else "上级部门：无或暂无"
    child_line = "、".join(f"{c['name']}（负责人：{next((x.get('manager_name') or '暂无有效负责人' for x in directory.get('departments', []) if x['id'] == c['id']), '暂无有效负责人')}）" for c in children) if children else "暂无下级部门"
    if any(w in text for w in ("哪些人", "有哪些人", "成员", "人员名单", "都有谁", "员工名单")):
        roster = "、".join(f"{m['real_name']}（{m.get('position_name') or '岗位暂无'}）" for m in members) if members else "暂无直属员工"
        answer = f"{name}共有 {len(members)} 名直属员工：{roster}。负责人：{manager_name or '暂无有效负责人'}。"
        intent = "department_members"
    elif any(w in text for w in ("职责", "负责什么", "主要工作", "工作内容")):
        answer = f"{name}的部门职责：{duty}。{manager_line}。"
        intent = "department_duty"
    elif any(w in text for w in ("下属部门", "下级部门", "子部门")):
        answer = f"{name}的直属下级部门：{child_line}。"
        intent = "department_children"
    elif any(w in text for w in ("谁", "负责人", "主管", "领导", "联系")):
        answer = f"{name}的负责人：{manager_name or '暂无有效负责人'}。" + (f"{manager_line}。工作联系方式（脱敏）：{contact or '暂无已登记工作联系方式'}。" if manager else "")
        intent = "department_leader"
    else:
        answer = f"{name}：{duty}。{manager_line}。直属员工 {len(members)} 人；{parent_line}；直属下级部门：{child_line}。"
        intent = "department_overview"
    card = _dept_card(dept)
    if manager:
        card["manager_position"] = manager.get("position_name")
        card["manager_role"] = manager.get("role_label")
        card["manager_contact_masked"] = manager.get("contact_info_masked")
    citations = [{"type": "department", "id": int(dept["id"]), "name": name}]
    if manager:
        citations.append({"type": "employee", "id": int(manager["user_id"]), "name": manager_name})
    return reply(intent, answer, [card], ["该部门有哪些成员？", "该部门的职责是什么？"], citations)


def answer_org_query(settings: Settings, actor: Actor, query: Any) -> dict[str, Any]:
    _ensure_internal(actor)
    directory = get_org_directory(settings, actor)
    return query_org_directory(actor, query, directory)
