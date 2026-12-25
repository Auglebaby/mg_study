"""M4-07 调用泽南 M3-12。确认凭证只在服务内短时保留。"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from hashlib import sha256
from urllib.parse import urlsplit

import httpx

from clients import _receipt, _valid_id
from config import settings
from exceptions import ApiError

_ACTION = "crm.lead.create"
_APPEND = "crm.lead.append_inquiry"
_lock = threading.Lock()
_previews = {}


def _request(path, session, payload=None):
    base = settings.zenan_base_url.rstrip("/")
    endpoint = urlsplit(base)
    if settings.mock_base_services or not base:
        raise ApiError("未启用真实 CRM，已保留本地登记。", http_status=503)
    if (not endpoint.hostname or endpoint.username is not None or endpoint.password is not None
            or endpoint.query or endpoint.fragment or endpoint.scheme not in ("http", "https")
            or (endpoint.scheme == "http" and endpoint.hostname not in ("127.0.0.1", "localhost", "::1"))):
        raise ApiError("CRM 地址必须是本机或 HTTPS。", http_status=503)
    if not session:
        raise ApiError("请通过统一工作台登录后操作。", http_status=401)
    progress = path == "student-progress" and payload is None
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=5 if progress else 40) as client:
        url = base + ("/api/zenan/leads/" if progress else "/api/zenan/write-ops/") + path
        headers = {"X-Session-Token": session}
        response = (client.get(url, headers=headers) if payload is None
                    else client.post(url, headers=headers, json=payload))
        response.raise_for_status()
        return _receipt(response.json())


def _identity(user, lead_id):
    return dict(operator_id=user.id, operator_role=user.role_code,
                conversation_id=f"qimei-upsell-{lead_id}")


def _matches(data, request_id, lead_id, operator):
    return ((data.get("action_id"), data.get("target_table")) in
            ((_ACTION, "crm_lead"), (_APPEND, "crm_follow_up"))
            and data.get("conversation_id") == f"qimei-upsell-{lead_id}"
            and data.get("request_id") == request_id and _valid_id(data.get("operator_id"))
            and data["operator_id"] == operator and data.get("success", True) is True)


def executed_id(data, request_id, lead_id, operator):
    result = data.get("result")
    follow = data.get("action_id") == _APPEND
    if not isinstance(result, dict):
        raise ValueError("缺少操作结果")
    target = result.get("follow_up_id" if follow else "lead_id")
    actor = result.get("employee_id" if follow else "owner_employee_id")
    if follow and (not isinstance(data.get("after"), dict)
                   or data["after"].get("lead_id") != result.get("lead_id")
                   or data["after"].get("employee_id") != actor
                   or not str(data["after"].get("content", "")).startswith(f"[QIMEI-{lead_id}] ")):
        raise ValueError("跟进记录与原登记不一致")
    if (not _matches(data, request_id, lead_id, operator)
            or data.get("status") != "executed" or data.get("audit_status") != "approved"
            or not _valid_id(data.get("confirmed_by")) or data["confirmed_by"] != operator
            or result.get("created") is not True
            or not _valid_id(result.get("lead_id")) or not _valid_id(data.get("audit_log_id"))
            or str(data.get("audit_model", "")).lower().startswith("mock")
            # 确认返回数字，按申请号回读时 target_id 是字符串列。
            or not _valid_id(target) or str(data.get("target_id")) != str(target)
            or not _valid_id(actor) or actor != operator):
        raise ValueError("未收到本次操作的有效 CRM 回执")
    return result["lead_id"]


def _binding(user, session, lead_id, params):
    return sha256(json.dumps([user.id, user.role_code, session, lead_id, params],
                             sort_keys=True).encode()).digest()


def _matches_params(received, sent):
    """M1-08 masks contact_info on outbound JSON. All other fields must agree."""
    if received == sent:
        return True
    contact = sent.get("contact_info", "")
    masked = re.sub(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)", r"\1****\2", contact)
    masked = re.sub(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})",
                    r"\1***\2", masked)
    return received == {**sent, "contact_info": masked}


def preview(user, session, lead_id, params):
    body = dict(**_identity(user, lead_id), action_id=_ACTION, params=params,
                turn_id=secrets.token_hex(16), primary_model="qimei-staff-form",
                reason="学生授权后由员工登记升学咨询意向", user_message="预览新增升学咨询线索")
    try:
        try:
            data = _request("preview", session, body)
        except httpx.HTTPStatusError as error:
            if error.response.status_code != 400:
                raise
            info = error.response.json()
            if not isinstance(info, dict) or info.get("code") != 4001 or info.get("data") != {"reason": "existing_contact"}:
                raise
            body.update(action_id=_APPEND, turn_id=secrets.token_hex(16),
                        params={key: value for key, value in params.items()
                                if value is not None and key not in ("owner_employee_id", "remark")},
                        user_message="预览为已有客户追加升学咨询，保留原负责人和状态")
            data = _request("preview", session, body)
        follow = body["action_id"] == _APPEND
        after = data.get("after")
        if (data.get("action_id") != body["action_id"] or
                (follow and (not isinstance(after, dict) or not _valid_id(after.get("lead_id"))
                             or after.get("employee_id") != user.id
                             or not str(after.get("content", "")).startswith(f"[QIMEI-{lead_id}] ")))):
            raise ValueError
        rid = data.get("request_id")
        ttl = data.get("confirm_ttl_seconds")
        token = data.get("confirm_token")
        if (not isinstance(rid, str) or not re.fullmatch("[a-f0-9]{32}", rid)
                or not _matches(data, rid, lead_id, user.id) or data.get("status") != "pending_confirm"
                or not isinstance(token, str) or not token or not _valid_id(ttl)
                or data.get("operator_role") != user.role_code or not _matches_params(data.get("params"), body["params"])):
            raise ValueError
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (400, 409, 422):
            raise ApiError("CRM 未接受预览，请核对是否已有相同联系人及必填字段。", http_status=409) from None
        if exc.response.status_code in (401, 403):
            raise ApiError("当前登录身份未获 CRM 授权。", http_status=403) from None
        raise ApiError("CRM 预览服务暂不可用，未提交。", http_status=502) from None
    except (httpx.HTTPError, ValueError):
        raise ApiError("CRM 预览不可用或回执不匹配，未提交。", http_status=502) from None

    now = time.monotonic()
    with _lock:
        for key, (expiry, _, _, _) in list(_previews.items()):
            if expiry <= now:
                del _previews[key]
        if len(_previews) >= 1024:
            _previews.pop(next(iter(_previews)))
        _previews[rid] = (now + min(ttl, 600), _binding(user, session, lead_id, params), token, after["lead_id"] if follow else None)
    return {"request_id": rid, "expires_in": min(ttl, 600),
            "has_warnings": bool(data.get("warnings")),
            "existing_lead_id": after["lead_id"] if follow else None}


def take_preview(user, session, lead_id, params, rid, retain_demo_follow_up_for=None):
    with _lock:
        entry = _previews.get(rid)
        if (not entry or entry[0] <= time.monotonic()
                or entry[1] != _binding(user, session, lead_id, params)):
            raise ApiError("预览已失效、内容有变或非本人操作，请重新预览。", http_status=409)
        if retain_demo_follow_up_for is not None:
            if (not settings.local_demo_stack or user.role_code != "manager"
                    or urlsplit(settings.zenan_base_url).hostname not in ("127.0.0.1", "localhost", "::1")
                    or not _valid_id(retain_demo_follow_up_for) or retain_demo_follow_up_for != entry[3]
                    or "联调样例" not in params.get("intended_major", "")):
                raise ApiError("仅本机演示经理可确认保留预览所指档案的联调样例。", http_status=403)
        _previews.pop(rid)
        return entry[2], entry[3] is not None


def resolve(user, session, lead_id, rid, token=None, follow=False, *, retain_demo=False):
    """确认只发一次。异常时按相同申请号只读核对，不能重建。"""
    if not isinstance(rid, str) or not re.fullmatch("[a-f0-9]{32}", rid):
        return {}
    if token:
        body = dict(**_identity(user, lead_id), request_id=rid, confirm_token=token,
                    confirm_turn_id=secrets.token_hex(16), user_confirmation="确认追加升学咨询，保留原负责人和状态" if follow else "确认新增本次升学咨询线索")
        if follow and retain_demo:
            body["user_confirmation"] += "。经理已核对本次预览，确认该档案仅用于本机非生产演示，授权持久化一条标明联调样例的跟进，保留供后续演示，无需清理，不发通知。"
        try:
            data = _request("confirm", session, body)
            if _matches(data, rid, lead_id, user.id):
                return data
        except (httpx.HTTPError, ValueError, ApiError):
            pass
    try:
        data = _request(rid, session)
        if _matches(data, rid, lead_id, user.id):
            return data
    except (httpx.HTTPError, ValueError, ApiError):
        pass
    return {}
