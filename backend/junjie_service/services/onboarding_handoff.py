"""M3-07 explicit handoff records and real post-commit system notifications."""
from __future__ import annotations
from datetime import datetime
from typing import Any
from config import Settings
from db import db_cursor
from services.notification_client import send_notification
from services.report_permissions import Actor
from services.report_service import ReportServiceError

FORBIDDEN, UNAVAILABLE, VALIDATION, CONFLICT = 4003, 4004, 422, 4090
_INTERNAL = {"admin", "manager", "team_leader", "employee"}


def _internal(actor: Actor) -> None:
    if not (actor.status == "normal" and actor.role_status == 1 and actor.user_type in {"employee", "admin"} and actor.role_code in _INTERNAL):
        raise ReportServiceError(FORBIDDEN, "当前账号不能使用入职人工交接")


def _iso(v: Any) -> str | None:
    return v.isoformat(timespec="seconds") if isinstance(v, datetime) else (str(v) if v is not None else None)


def _mask(name: str | None) -> str:
    raw = str(name or "").strip()
    return raw[0] + "…" if len(raw) > 1 else raw


def _valid_assignee(cur: Any, uid: int, requester: int) -> dict[str, Any] | None:
    if uid <= 0 or uid == requester:
        return None
    cur.execute("SELECT u.id,u.real_name,u.user_type,u.department,u.status,r.role_code,r.status AS role_status,p.position_name FROM sys_user u LEFT JOIN sys_role r ON r.id=u.role_id LEFT JOIN org_position p ON p.user_id=u.id WHERE u.id=%s LIMIT 1", (uid,))
    row = cur.fetchone()
    if not row or row["status"] != "normal" or row.get("role_status") != 1 or row.get("role_code") not in _INTERNAL or row.get("user_type") not in {"employee", "admin"}:
        return None
    return dict(row)


def _fallback_ids(settings: Settings) -> list[int]:
    out = []
    for piece in str(getattr(settings, "onboarding_handoff_fallback_user_ids", "") or "").split(","):
        try:
            uid = int(piece.strip())
        except ValueError:
            continue
        if uid > 0 and uid not in out:
            out.append(uid)
    return out


def _choose_assignee(cur: Any, settings: Settings, actor: Actor) -> dict[str, Any]:
    department = str(actor.department or "").strip()
    if department:
        cur.execute("SELECT manager_id,org_name FROM sys_organization WHERE org_name=%s AND status=1 ORDER BY id ASC", (department,))
        for dep in list(cur.fetchall() or []):
            if dep.get("manager_id") is not None:
                candidate = _valid_assignee(cur, int(dep["manager_id"]), actor.id)
                if candidate:
                    return candidate
    for uid in _fallback_ids(settings):
        candidate = _valid_assignee(cur, uid, actor.id)
        if candidate:
            return candidate
    cur.execute("SELECT u.id FROM sys_user u LEFT JOIN sys_role r ON r.id=u.role_id WHERE u.status='normal' AND r.status=1 AND (u.user_type='admin' OR r.role_code='admin') AND u.id<>%s ORDER BY u.id ASC LIMIT 1", (actor.id,))
    row = cur.fetchone()
    if row:
        candidate = _valid_assignee(cur, int(row["id"]), actor.id)
        if candidate:
            return candidate
    raise ReportServiceError(CONFLICT, "当前没有可用的内部处理人；未创建交接单，请联系管理员配置处理人")


def _fetch(cur: Any, handoff_id: int) -> dict[str, Any] | None:
    cur.execute("SELECT h.*,ru.real_name AS requester_name,au.real_name AS assignee_name,au.department AS assignee_department FROM onboarding_handoff h JOIN sys_user ru ON ru.id=h.requester_user_id JOIN sys_user au ON au.id=h.assignee_user_id WHERE h.id=%s", (handoff_id,))
    row = cur.fetchone()
    return dict(row) if row else None


def _view(row: dict[str, Any], actor: Actor) -> dict[str, Any]:
    is_admin = actor.user_type == "admin" or actor.role_code == "admin"
    can_see_summary = is_admin or int(row["requester_user_id"]) == actor.id or int(row["assignee_user_id"]) == actor.id
    return {
        "id": int(row["id"]), "status": row["status"], "version": int(row["version"]),
        "requester_display_name": _mask(row.get("requester_name")),
        "assignee_display_name": _mask(row.get("assignee_name")),
        "assignee_position": row.get("assignee_position") or "未记录岗位",
        "department": row.get("requester_department") or "未记录部门",
        "handoff_summary": row.get("summary") if can_see_summary else None,
        "notification_status": row.get("notification_status") or "pending",
        "notification_log_id": int(row["notification_log_id"]) if row.get("notification_log_id") is not None else None,
        "notification_attempts": int(row.get("notification_attempts") or 0),
        "notification_error": row.get("notification_error"),
        "created_at": _iso(row.get("created_at")), "claimed_at": _iso(row.get("claimed_at")),
        "resolved_at": _iso(row.get("resolved_at")), "updated_at": _iso(row.get("updated_at")),
        "can_handle": is_admin or int(row["assignee_user_id"]) == actor.id,
        "can_retry_notification": (is_admin or int(row["assignee_user_id"]) == actor.id or int(row["requester_user_id"]) == actor.id) and row.get("notification_status") != "sent",
        "mine": "assigned" if int(row["assignee_user_id"]) == actor.id else ("sent" if int(row["requester_user_id"]) == actor.id else "admin"),
    }


def _deliver(settings: Settings, actor: Actor, row: dict[str, Any]) -> dict[str, Any]:
    handoff_id = int(row["id"]); assignee = int(row["assignee_user_id"])
    result = send_notification(
        settings, user_id=assignee, notification_type="system",
        title=f"入职交接待跟进 #{handoff_id}"[:200],
        content=f"{_mask(row.get('requester_name'))}提交了入职咨询交接 #{handoff_id}，请登录工作台助手查看并跟进。",
        target_url="/workbench/", related_type="onboarding_handoff", related_id=handoff_id,
        channels=["system"], idempotency_key=f"junjie-handoff-{handoff_id}-assignee-{assignee}",
    )
    status = result.get("status") if result.get("status") in {"sent", "pending", "failed"} else "failed"
    log_id = result.get("log_id") if isinstance(result.get("log_id"), int) and result["log_id"] > 0 else None
    accepted = log_id is not None and result.get("mock") is not True
    if status == "sent" and not accepted:
        status = "pending" if log_id is not None and not result.get("mock") else "failed"
    if not accepted:
        log_id = None
    category = result.get("error_category") or ("unconfirmed_receipt" if status != "sent" else None)
    with db_cursor(settings) as cur:
        cur.execute("UPDATE onboarding_handoff SET notification_status=%s,notification_log_id=COALESCE(%s,notification_log_id),notification_attempts=notification_attempts+1,notification_error=%s,updated_at=NOW() WHERE id=%s", (status, log_id, category[:64] if category else None, handoff_id))
    out = public_result(row, status, accepted, log_id, category)
    if actor.status == "normal":
        with db_cursor(settings) as cur:
            fresh = _fetch(cur, handoff_id)
        if fresh:
            return {**out, "handoff": _view(fresh, actor)}
    return out


def public_result(row: dict[str, Any], status: str, accepted: bool, log_id: int | None, error_category: str | None = None) -> dict[str, Any]:
    return {"id": int(row["id"]), "status": row["status"], "notification_status": status, "notification_log_id": log_id, "notification_accepted": accepted, "notification_error": error_category, "notice": "站内通知已由通知服务确认送达。" if status == "sent" else "交接单已保存，但站内通知尚未确认送达；可稍后使用同一幂等键重试。"}


def create_handoff(settings: Settings, actor: Actor, summary: str, idempotency_key: str) -> dict[str, Any]:
    _internal(actor)
    summary = str(summary or "").strip(); idempotency_key = str(idempotency_key or "").strip()
    if not 1 <= len(summary) <= 2000 or not 8 <= len(idempotency_key) <= 64:
        raise ReportServiceError(VALIDATION, "交接说明不能为空且不超过 2000 字；幂等键需为 8~64 个字符")
    with db_cursor(settings) as cur:
        cur.execute("SELECT id FROM onboarding_handoff WHERE requester_user_id=%s AND idempotency_key=%s FOR UPDATE", (actor.id, idempotency_key))
        existing = cur.fetchone()
        if existing:
            row = _fetch(cur, int(existing["id"]))
            return {"created": False, "duplicate": True, "id": int(row["id"]), "status": row["status"], "notification_status": row["notification_status"], "assignee_display_name": _mask(row.get("assignee_name")), "assignee_position": row.get("assignee_position"), "handoff": _view(row, actor), "notice": "该幂等键已创建过交接单，本次未重复建单或重复通知。"}
        assignee = _choose_assignee(cur, settings, actor)
        cur.execute("INSERT INTO onboarding_handoff (requester_user_id,assignee_user_id,idempotency_key,summary,requester_department,assignee_position,status,version,notification_status,notification_attempts,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s,'pending',1,'pending',0,NOW(),NOW())", (actor.id, int(assignee["id"]), idempotency_key, summary, actor.department or None, assignee.get("position_name")))
        handoff_id = int(cur.lastrowid)
    with db_cursor(settings) as cur:
        row = _fetch(cur, handoff_id)
    delivered = _deliver(settings, actor, row)
    return {"created": True, "duplicate": False, **delivered}


def _authorized(actor: Actor, row: dict[str, Any], *, write: bool = False) -> None:
    admin = actor.user_type == "admin" or actor.role_code == "admin"
    if admin:
        return
    if write and int(row["assignee_user_id"]) != actor.id:
        raise ReportServiceError(FORBIDDEN, "仅当前处理人可更新交接单")
    if int(row["requester_user_id"]) != actor.id and int(row["assignee_user_id"]) != actor.id:
        raise ReportServiceError(4004, "交接单不存在或无权查看")


def list_handoffs(settings: Settings, actor: Actor, *, status: str | None = None, box: str | None = None, limit: int = 50) -> dict[str, Any]:
    _internal(actor)
    if status and status not in {"pending", "processing", "resolved"}:
        raise ReportServiceError(VALIDATION, "交接状态筛选不合法")
    where: list[str] = []; args: list[Any] = []
    admin = actor.user_type == "admin" or actor.role_code == "admin"
    if not admin:
        where.append("(requester_user_id=%s OR assignee_user_id=%s)"); args += [actor.id, actor.id]
    if box == "sent":
        where.append("requester_user_id=%s"); args.append(actor.id)
    elif box == "assigned":
        where.append("assignee_user_id=%s"); args.append(actor.id)
    if status:
        where.append("status=%s"); args.append(status)
    clause = " WHERE " + " AND ".join(where) if where else ""
    with db_cursor(settings) as cur:
        cur.execute("SELECT id FROM onboarding_handoff" + clause + " ORDER BY id DESC LIMIT %s", tuple(args + [max(1, min(limit, 100))]))
        ids = [int(r["id"]) for r in list(cur.fetchall() or [])]
        items = []
        for ident in ids:
            row = _fetch(cur, ident)
            if row:
                items.append(_view(row, actor))
    return {"items": items, "notice": "仅显示本人发出或分配给本人的交接单；管理员可查看全部。"}


def get_handoff(settings: Settings, actor: Actor, handoff_id: int) -> dict[str, Any]:
    _internal(actor)
    with db_cursor(settings) as cur:
        row = _fetch(cur, handoff_id)
    if not row:
        raise ReportServiceError(4004, "交接单不存在或无权查看")
    _authorized(actor, row)
    return {"handoff": _view(row, actor)}


def update_handoff(settings: Settings, actor: Actor, handoff_id: int, status: str, version: int) -> dict[str, Any]:
    _internal(actor)
    if status not in {"processing", "resolved"} or version < 1:
        raise ReportServiceError(VALIDATION, "交接状态或版本不合法")
    with db_cursor(settings) as cur:
        cur.execute("SELECT * FROM onboarding_handoff WHERE id=%s FOR UPDATE", (handoff_id,))
        row = cur.fetchone()
        if not row:
            raise ReportServiceError(4004, "交接单不存在或无权更新")
        _authorized(actor, dict(row), write=True)
        if int(row["version"]) != version or row["status"] == "resolved" or (row["status"] == "processing" and status == "processing"):
            raise ReportServiceError(CONFLICT, "交接单状态已变化或当前状态不允许此操作，请刷新后重试")
        cur.execute("UPDATE onboarding_handoff SET status=%s,version=version+1,claimed_at=CASE WHEN %s='processing' THEN COALESCE(claimed_at,NOW()) ELSE claimed_at END,resolved_at=CASE WHEN %s='resolved' THEN NOW() ELSE resolved_at END,updated_at=NOW() WHERE id=%s AND version=%s", (status, status, status, handoff_id, version))
        if cur.rowcount != 1:
            raise ReportServiceError(CONFLICT, "交接单状态已变化，请刷新后重试")
        fresh = _fetch(cur, handoff_id)
    return {"handoff": _view(fresh, actor), "notice": "状态已更新；请求人可在交接列表看到最新进展。"}


def retry_handoff_notification(settings: Settings, actor: Actor, handoff_id: int) -> dict[str, Any]:
    _internal(actor)
    with db_cursor(settings) as cur:
        cur.execute("SELECT id,requester_user_id,assignee_user_id,notification_status,status,notification_log_id FROM onboarding_handoff WHERE id=%s FOR UPDATE", (handoff_id,))
        row = cur.fetchone()
        if not row:
            raise ReportServiceError(4004, "交接单不存在或无权操作")
        _authorized(actor, dict(row))
        if row["notification_status"] == "sent":
            return {"id": handoff_id, "status": row["status"], "notification_status": "sent", "notification_log_id": row.get("notification_log_id"), "accepted": True, "notice": "该交接单站内通知已确认送达，无需重发。"}
    with db_cursor(settings) as cur:
        full = _fetch(cur, handoff_id)
    return _deliver(settings, actor, full)
