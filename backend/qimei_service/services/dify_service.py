"""仅隔离演示使用的 Dify 对话绑定。进程重启后必须重新绑定。"""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from dataclasses import dataclass
from threading import Lock
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from deps import AuthUser, _load_user, require_own_student
from exceptions import ApiError
from models import (
    StudentChatFlow,
    StudentChatMessage,
    StudentInfo,
    StudentNotifyOutbox,
    SysUser,
)
from services import action_guard, assistant_policy, chat_service, complaint_service, workflow_service
from utils import now, to_iso


@dataclass
class _Binding:
    user_id: int
    student_id: int
    redeem_by: int
    expires_at: int
    conversation: tuple[str, str] | None = None
    session_id: int | None = None
    busy: bool = False
    pending: tuple[str, str, str, int] | None = None


_bindings: dict[bytes, _Binding] = {}
_lock = Lock()


def _require_demo() -> None:
    if not (settings.dify_demo_enabled and settings.dev_login_enabled and settings.mock_base_services
            and len(settings.dify_api_key) >= 32):
        raise ApiError("Dify 隔离演示未启用", code=4001, http_status=403)


def _prune(now: int) -> None:
    for key, item in list(_bindings.items()):
        if now >= item.expires_at or (item.conversation is None and now >= item.redeem_by):
            del _bindings[key]


def issue(db: Session, user: AuthUser, login_expiry: int) -> dict:
    _require_demo()
    now = int(time.time())
    if not user.is_student or login_expiry <= now:
        raise ApiError("请先使用有效的演示学生账号登录", code=4001, http_status=401)
    student = require_own_student(db, user)
    code = secrets.token_urlsafe(32)
    expires = min(login_expiry, now + 900)
    redeem_by = min(expires, now + 90)
    with _lock:
        _prune(now)
        if len(_bindings) >= 1024:
            raise ApiError("演示会话已满，请稍后再试", code=4001, http_status=429)
        _bindings[hashlib.sha256(code.encode()).digest()] = _Binding(user.id, student.id, redeem_by, expires)
    return {"binding_code": code, "redeem_by": redeem_by, "expires_at": expires}


def _user_names(db: Session, user_ids: set[int]) -> dict[int, str]:
    if not user_ids:
        return {}
    rows = db.scalars(select(SysUser).where(SysUser.id.in_(user_ids))).all()
    return {row.id: (row.real_name or row.username or f"用户{row.id}") for row in rows}


def _confirmation(
    db: Session,
    user: AuthUser,
    *,
    session_id: int | None,
    message_id: int | None,
) -> dict[str, Any]:
    confirmed_at = to_iso(now())
    if message_id:
        message = db.get(StudentChatMessage, message_id)
        if message is not None and message.create_time:
            confirmed_at = to_iso(message.create_time)
    return {
        "operator_id": str(user.id),
        "operator_role": "student",
        "confirm_turn_id": f"session:{session_id or 0}:message:{message_id or 0}",
        "confirmed_at": confirmed_at,
    }


def _review_metadata(
    db: Session,
    user: AuthUser,
    student: StudentInfo,
    result: dict[str, Any],
    *,
    content: str,
    conversation_id: str,
) -> dict[str, Any] | None:
    """为写操作生成 EX-01 所需的真实范围、权限与确认说明。"""
    data = result.get("data") if isinstance(result.get("data"), dict) else {}
    intent = result.get("intent")

    if intent == "feedback_submit":
        complaint = data.get("complaint")
        if not isinstance(complaint, dict) or not complaint.get("id"):
            return None
        complaint_id = int(complaint["id"])
        outbox_rows = db.scalars(
            select(StudentNotifyOutbox)
            .where(
                StudentNotifyOutbox.related_type == "student_complaint",
                StudentNotifyOutbox.related_id == complaint_id,
            )
            .order_by(StudentNotifyOutbox.id)
        ).all()
        relations = {int(item["user_id"]): item["relation"] for item in complaint_service.staff_targets(db, student)}
        names = _user_names(db, {int(row.user_id) for row in outbox_rows if row.user_id})
        scope = [{
            "table": "student_complaint",
            "target_id": str(complaint_id),
            "purpose": "新增当前学生本人的投诉/反馈记录（含原始描述、分类摘要、会话与消息编号）",
        }]
        changes = [{
            "table": "student_complaint",
            "action": "insert",
            "target_id": str(complaint_id),
            "after": {
                "student_id": complaint.get("student_id"),
                "session_id": complaint.get("session_id"),
                "message_id": complaint.get("message_id"),
                "content": complaint.get("content") or content,
                "summary": complaint.get("summary"),
                "category": complaint.get("category"),
                "summary_source": complaint.get("summary_source"),
                "status": complaint.get("status"),
            },
        }]
        for row in outbox_rows:
            relation = relations.get(int(row.user_id), "服务团队成员")
            name = names.get(int(row.user_id), f"用户{row.user_id}")
            scope.append({
                "table": "student_notify_outbox",
                "target_id": str(row.id),
                "purpose": f"向{relation}{name}（user_id={row.user_id}）发送投诉处理通知",
            })
            changes.append({
                "table": "student_notify_outbox",
                "action": "insert",
                "target_id": str(row.id),
                "after": {
                    "user_id": row.user_id,
                    "notification_type": row.notification_type,
                    "title": row.title,
                    "related_type": row.related_type,
                    "related_id": row.related_id,
                },
            })
        payload = {
            "user_input": content,
            "candidate_reply": result.get("reply", ""),
            "language": result.get("language") or "auto",
            "conversation_id": conversation_id,
            "scope": scope,
            "permission_check": (
                f"当前登录用户为学生本人（user_id={user.id}，student_id={student.id}）；"
                "仅登记本人反馈；仅向该学生的班主任、服务团队成员及进度负责人发送通知；"
                "无跨学生或未授权表写入。"
            ),
            "confirmation": _confirmation(
                db, user,
                session_id=result.get("session_id"),
                message_id=complaint.get("message_id") or result.get("message_id"),
            ),
            "changes": changes,
            "write_performed": True,
        }
        return {
            "action_type": "student_complaint_submit",
            "operator_id": f"student:{user.id}",
            "target_table": "student_complaint",
            "target_id": str(complaint_id),
            "keywords": "投诉,退款,退费",
            "confidence_threshold": "0.85",
            "context_text": "",
            "payload": payload,
        }

    if intent == "profile_info":
        profile = data.get("profile_update")
        if not isinstance(profile, dict) or not profile.get("pending_confirmation") or not profile.get("profile_id"):
            return None
        fields = profile.get("fields") if isinstance(profile.get("fields"), dict) else {}
        before = profile.get("before") if isinstance(profile.get("before"), dict) else {}
        labels = "、".join(str(item) for item in (profile.get("updated") or []))
        after = dict(fields)
        after["confirmed_by_student"] = 0
        message_id = profile.get("message_id") or result.get("message_id")
        payload = {
            "user_input": content,
            "candidate_reply": result.get("reply", ""),
            "language": result.get("language") or "auto",
            "conversation_id": conversation_id,
            "scope": [{
                "table": "student_profile_detail",
                "target_id": str(profile["profile_id"]),
                "purpose": f"更新当前学生本人的待确认数字档案字段：{labels}",
            }],
            "permission_check": (
                f"当前登录用户为学生本人（user_id={user.id}，student_id={student.id}）；"
                "仅更新本人数字档案并标记为待本人确认；无越权写入。"
            ),
            "confirmation": _confirmation(
                db, user,
                session_id=result.get("session_id"),
                message_id=message_id,
            ),
            "changes": [{
                "table": "student_profile_detail",
                "action": "insert" if profile.get("created") else "update",
                "target_id": str(profile["profile_id"]),
                "before": before,
                "after": after,
            }],
            "write_performed": True,
        }
        return {
            "action_type": "student_profile_update",
            "operator_id": f"student:{user.id}",
            "target_table": "student_profile_detail",
            "target_id": str(profile["profile_id"]),
            "keywords": "档案,GPA,语言成绩,目标国家,目标专业",
            "confidence_threshold": "0.85",
            "context_text": "",
            "payload": payload,
        }

    return None


def _semantic_text(content):
    """只向分类器提供短句中的业务线索，不发送原始姓名、数字、联系方式或历史。"""
    if (len(content) > 160 or assistant_policy.local_only(content)
            or assistant_policy.third_party_record(content) or assistant_policy.peer_emergency(content)
            or chat_service._mood_signal(content) or chat_service.agent_tools_service.detect_tool(content)
            or re.search(r"[0-9@]|他人|别人|同学|室友|朋友|代查|电话|邮箱|姓名|地址|住址|证件|"
                         r"评分|成绩|考号|微信|病|生气|难受|想哭|压力|失眠|转人工|确认|取消|继续第|同时|顺便", content)):
        return ""
    # 仅使用匹配到的固定词汇，保留否定和语序。未命中业务场景时不调用模型。
    if not re.search(r"材料|原件|表格|提交|交的|交了|交齐|办得|办到|上次|那件事|"
                     r"出国|留学|申请|服务|顾问|老师|回复|回我|回消息|工作人员", content):
        return ""
    words = re.findall(
        r"之前|上次|那件事|那个|东西|现在|目前|我的|我们|我|本人|已经|还没|别|不|没|无需|"
        r"一般|通常|需要|准备|提供|必须|什么|哪些|多少|咋样|怎么样|怎样|如何|哪里|哪一步|"
        r"怎么|为啥|能办|交齐|齐了|交的|交了|交过|交|提交|查|办得|办到|处理|审核|有消息|有进展|进展|进度|"
        r"材料|原件|表格|纸质|申请|硕士|本科|出国|留学|顾问|老师|服务|工作人员|窗口|"
        r"等候|太久|太慢|体验|不好|不满|满意|一直|回复|回我|回消息|受够了|联系|"
        r"吗|了|还|要|得|备|啥|[，。？！]", content)
    return "".join(words) if len(words) >= 3 else ""


def _plan(item, content, *, semantic=False):
    # 只有本人的明确写入请求才能触发独立抽取。紧急、拒绝记录及敏感证件不送外部工作流。
    item.pending = None
    intent = chat_service.classify_intent(content)
    route = action_guard.action(content, intent)
    if not route and semantic and intent == "emotion_chat" and (clues := _semantic_text(content)):
        route = "semantic"
    if not route:
        return None
    ticket = secrets.token_urlsafe(24)
    item.pending = (ticket, route, content, int(time.time()) + 120)
    if route == "semantic":
        return {"route": route, "ticket": ticket, "text": clues}
    return {"route": route, "ticket": ticket, "text": workflow_service._mask_contacts(content),
            "fields_hint": workflow_service.PROFILE_FIELDS_HINT if route == "ex02" else ""}


def _receive(item, ticket, content, outputs):
    pending = item.pending
    if (not pending or not secrets.compare_digest(ticket.encode(), pending[0].encode())
            or pending[2] != content or int(time.time()) >= pending[3]):
        raise ApiError("本次预览已过期或与当前会话不符，请重新发起。", code=4001, http_status=409)
    item.pending = None
    if pending[1] == "semantic":
        hint = outputs.get("intent_hint")
        if hint not in ("progress", "materials", "service", "clarify") or not _semantic_text(content):
            hint = "clarify"
        return {"intent_hint": hint}
    if pending[1] == "m403":
        text = outputs.get("summary")
        category = outputs.get("category")
        if (isinstance(text, str) and text.strip() and isinstance(category, str)
                and category in workflow_service.COMPLAINT_CATEGORIES):
            return {"summary": {"summary": workflow_service._clean_summary(text), "category": category}}
        return {}  # 只允许本地摘要，不再发起第二次工作流请求
    return {"fields": workflow_service._parse_extraction(outputs.get("extraction_result"))}


def _profile_review_evidence(content, reply):
    """仅附与拟变更值一致的本轮字段片段，不发送原消息或历史。"""
    from services.language_library import COUNTRY_LANGUAGE
    if action_guard.action(content, "profile_info") != "ex02":
        return {}
    changes = dict(re.findall(r"(目标国家|GPA|语言成绩)由“[^”]*”改为“([^”]*)”", reply))
    snippets = [action_guard.PROFILE.search(content).group()]
    country = changes.get("目标国家")
    if country in COUNTRY_LANGUAGE:
        match = re.search(r"(?:目标国家|意向国家|目标地区)\s*(?:为|是|改为|[:：])?\s*" + re.escape(country), content)
        if match:
            snippets.append(match.group())
    for match in re.finditer(r"(?P<name>GPA|绩点|雅思|IELTS|托福|TOEFL)\s*(?:为|是|改为|[:：])?\s*"
                             r"(?P<score>\d{1,3}(?:\.\d{1,2})?)(?![\d.])", content, re.I):
        key = "GPA" if match["name"].upper() in ("GPA", "绩点") else "语言成绩"
        if re.search(r"(?<![\d.])" + re.escape(match["score"]) + r"(?![\d.])", changes.get(key, "")):
            snippets.append(match.group())
    if len(snippets) == 1:
        return {}
    return {"query": "，".join(snippets),
            "context": "本轮学生原文节选见 user_input。后端已核验本人身份和字段来源，旧值来自本人档案。"
                       "本轮仅展示待确认差异，尚未提交，学生核对后需另行确认。"}


def _response(result, content):
    intent = result.get("intent")
    risk = result.get("risk") or {}
    data = result.get("data") or {}
    route = "review"
    if intent == "emergency" or risk.get("triggered") or data.get("resources"):
        route = "safe"
    elif (intent in ("knowledge_query", "overseas_life", "policy_query", "upselling", "emotion_chat")
          and not assistant_policy.local_only(content)
          and not re.search(r"我的|本人|电话|邮箱|住址|姓名|压力|失眠|睡不|烦躁|难受|焦虑|抑郁|GPA|@\w|\d{6}", content, re.I)
          and re.search(r"留学政策|政策|签证|交通|租房|入学要求|院校|学费|奖学金|申请材料|招生|visa|tuition|scholarship", content, re.I)):
        route = "public"
    response = {"route": route, "reply": result["reply"], "intent": intent, "language": result.get("language"),
                "query": workflow_service._mask_contacts(content) if route == "public" else "",
                "submitted": bool(data.get("submitted")), "preview": bool(data.get("preview"))}
    if route == "review" and intent == "profile_info" and response["preview"] and not response["submitted"]:
        response.update(_profile_review_evidence(content, result["reply"]))
    if (route == "review" and intent == "cancel" and content.strip() in ("取消", "取消操作", "放弃")
            and not response["submitted"] and "已退出当前操作" in result["reply"]):
        response["query"] = content.strip()
    return response


def send(db: Session, authorization: str, code: str, dify_user: str, conversation_id: str, content: str,
         language: str | None = None, *, stage="legacy", ticket="", outputs=None, semantic_fallback=False) -> dict:
    _require_demo()
    expected = "Bearer " + settings.dify_api_key
    if not secrets.compare_digest(authorization.encode(), expected.encode()):
        raise ApiError("工作流认证失败", code=4001, http_status=401)
    if not all(v.strip() and len(v) <= 128 for v in (code, dify_user, conversation_id)):
        raise ApiError("缺少有效的工作流会话信息", code=4001, http_status=400)
    if not content.strip() or len(content.strip()) > 2000:
        raise ApiError("消息长度应为 1 至 2000 字", code=4001, http_status=400)
    # 门户匿名只读回调先完成服务鉴权，不绑定或读取任何演示学生。
    if code.startswith("p1."):
        from services import portal_chatflow
        return portal_chatflow.callback(code, content, dify_user, conversation_id, stage, ticket, outputs)
    pair = (dify_user, conversation_id)
    key = hashlib.sha256(code.encode()).digest()
    with _lock:
        _prune(int(time.time()))
        item = _bindings.get(key)
        if item is None or item.conversation not in (None, pair):
            raise ApiError("绑定无效或已到期，请重新绑定", code=4001, http_status=403)
        if item.conversation is None:
            if any(b.conversation and b.conversation[1] == conversation_id for b in _bindings.values()):
                raise ApiError("请新建 Dify 对话后再绑定", code=4001, http_status=409)
            item.conversation = pair
        if item.busy:
            raise ApiError("上一轮仍在处理，请稍后再试", code=4001, http_status=409)
        item.busy = True
    try:
        # 每轮重查账号与档案。外部用户编号、对话编号均不能指定本地用户或会话。
        user = _load_user(db, item.user_id)
        if not user.is_student:
            raise ApiError("学生身份已变化，请重新绑定", code=4001, http_status=403)
        student = require_own_student(db, user)
        if student.id != item.student_id:
            raise ApiError("学生身份已变化，请重新绑定", code=4001, http_status=403)
        extra = {}
        if stage == "dispatch":
            if semantic_fallback and item.session_id is not None:
                pending_flow = db.scalar(select(StudentChatFlow.id).where(
                    StudentChatFlow.student_id == student.id, StudentChatFlow.session_id == item.session_id,
                    StudentChatFlow.status.in_(("active", "queued"))).limit(1))
                semantic_fallback = pending_flow is None
            plan = _plan(item, content, semantic=semantic_fallback)
            if plan:
                return plan
            extra["supplied_workflow"] = {}
        elif stage == "preview":
            extra["supplied_workflow"] = _receive(item, ticket, content, outputs or {})
        else:
            item.pending = None
        result = chat_service.handle_chat(db, user, content=content, session_id=item.session_id,
                                          language=language, **extra)
        item.session_id = result["session_id"]
        if stage in ("dispatch", "preview"):
            return _response(result, content)
        response = {"reply": result["reply"]}
        review = _review_metadata(
            db, user, student, result, content=content, conversation_id=conversation_id,
        )
        if review is not None:
            response["review"] = review
        return response
    finally:
        with _lock:
            item.busy = False
