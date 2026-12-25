"""企微学生端适配。M0-05 验签并转发，本模块复核绑定、串行接续和业务权限。"""
from datetime import timedelta
from hashlib import sha256
import logging
import re

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from deps import require_own_student
from exceptions import ApiError
from models import StudentChatFlow, StudentChatSession, StudentInfo, StudentWecomTurn, SysUser
from services import chat_service
from utils import now

logger = logging.getLogger("qimei.wecom")

PAGES = {
    "chat": "学生智能助手", "memory": "我的记忆", "academic": "学业考务",
    "progress": "进度追踪", "workspace": "申请中心", "docai": "AI文书",
    "lifecycle": "全链路", "fees": "费用明细", "psych": "心理关怀",
    "life": "生活支持", "forum": "留学圈", "upsell": "增值服务", "inbox": "消息中心",
}
SHORTCUTS = {label: view for view, label in PAGES.items()}
SHORTCUTS.update({
    "历史会话": "chat", "我的档案": "workspace", "我的顾问": "progress",
    "材料与文书": "progress", "文书确认": "progress", "上传材料": "workspace",
    "我的任务": "workspace", "待办与提醒": "academic", "我的提醒": "academic",
    "我的私信": "forum", "我的账单": "fees", "邀请同学": "upsell",
    "录取结果": "lifecycle", "行前准备": "lifecycle", "我的通知": "inbox", "老师答复": "inbox",
})
SUBPAGES = {"上传材料": "materials", "我的任务": "tasks", "我的档案": "profile",
            "行前准备": "predeparture", "录取结果": "offers"}
INTENTS = {
    "academic_query": "academic", "custom_reminder": "academic", "exam_apply": "academic",
    "profile_info": "workspace", "fees_query": "fees", "progress_query": "progress",
    "consultant_query": "progress", "forum_query": "forum", "overseas_life": "life",
    "life_interest": "life", "upselling": "upsell", "referral": "upsell",
    "memory_recall": "memory", "memory_save": "memory", "support_status": "chat",
    "human_handover": "chat", "knowledge_query": "chat",
}


def _digest(*fields):
    return sha256("\0".join(str(x) for x in fields).encode()).hexdigest()


def _verify_binding(db, user, sender):
    account = db.get(SysUser, user.id, populate_existing=True)
    if (not user.is_student or not account or account.user_type != "student"
            or account.status not in ("normal", "active") or account.wecom_userid != sender):
        raise ApiError("企微身份已变化，请重新绑定", http_status=403)


def _duplicate(row, binding, request_hash):
    if row.binding_hash != binding or row.request_hash != request_hash:
        raise ApiError("消息编号冲突", http_status=409)
    # M0-05 不得再次推送聊天回复，也不得重放原办理请求。
    return {"duplicate": True, "answer": "", "status": row.status}


def _claim(db, user, body):
    student = require_own_student(db, user)
    # 同一学生的不同消息也须排队。业务层中途会提交，故先持久化认领状态。
    locked = db.scalar(select(StudentInfo).filter_by(id=student.id, user_id=user.id)
                       .with_for_update().execution_options(populate_existing=True))
    if not locked or locked.status != "active":
        raise ApiError("学生档案不可用", http_status=403)
    _verify_binding(db, user, body.sender)
    binding = _digest(user.id, student.id, body.sender, body.binding_id)
    message = _digest(body.sender, body.message_id)
    request_hash = _digest(body.content, body.language or "")
    by_message = select(StudentWecomTurn).filter_by(message_hash=message)
    existing = db.scalar(by_message.with_for_update())
    if existing:
        return _duplicate(existing, binding, request_hash)
    last = db.scalar(select(StudentWecomTurn).filter_by(binding_hash=binding)
                     .order_by(StudentWecomTurn.id.desc()).limit(1).with_for_update())
    current = now()
    sid = None
    if last and last.create_time > current - timedelta(minutes=30):
        if last.status == "processing" and last.create_time > current - timedelta(minutes=2):
            raise ApiError("上一条消息正在处理，请稍后再试", http_status=409)
        if last.status == "done" and last.session_id:
            sid = db.scalar(select(StudentChatSession.id).filter_by(
                id=last.session_id, student_id=student.id, status="active"))
    turn = StudentWecomTurn(binding_hash=binding, message_hash=message, request_hash=request_hash,
                            session_id=sid, status="processing", create_time=current)
    db.add(turn)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(by_message)
        if existing:
            return _duplicate(existing, binding, request_hash)
        raise
    return turn


def _pending(db, sid):
    if not sid:
        return False
    return db.scalar(select(StudentChatFlow.id).where(
        StudentChatFlow.session_id == sid, StudentChatFlow.status.in_(("active", "queued")),
        StudentChatFlow.expires_at > now()).limit(1)) is not None


def _respond(db, user, body, turn):
    text = body.content.strip()
    shortcut = text.removeprefix("打开").strip()
    tab = None
    if text in ("功能菜单", "全部功能", "学生服务"):
        answer = "回复「打开」加功能名即可进入。\n" + "、".join(PAGES.values())
        view = None
    elif text == "新建对话":
        turn.session_id = None
        answer, view = "已切换到新对话。", None
    elif shortcut in SHORTCUTS and (text.startswith("打开") or not _pending(db, turn.session_id)):
        view, tab = SHORTCUTS[shortcut], SUBPAGES.get(shortcut)
        answer = f"请在下方打开「{shortcut}」。"
    else:
        result = chat_service.handle_chat(db, user, content=text, language=body.language,
                                          session_id=turn.session_id)
        turn.session_id = result.get("session_id")
        view = INTENTS.get(result.get("intent"))
        answer = re.sub(r"\s*🔗 对应页面：/qimei/\?view=\w+", "", result["reply"]).strip()
        if (result.get("risk") or {}).get("triggered") or result.get("intent") == "emergency":
            view = None
        elif result.get("intent") == "fees_query":
            answer = "请打开费用明细查看本人账单和收费说明。"
        elif result.get("intent") == "memory_recall":
            answer = "请打开我的记忆，查看或管理已保存的信息。"
        elif (result.get("data") or {}).get("preview") and result.get("intent") in ("profile_info", "feedback_submit"):
            answer = "已生成预览，尚未提交。请打开本次对话，核对详情后按提示确认或取消。"
            view = "chat"
        answer = re.sub(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)", r"\1****\2", answer)
        answer = re.sub(r"[\w.+-]+@[\w.-]+\.\w+", "[邮箱已隐藏]", answer)
    if len(answer.encode()) > 1800:
        answer = answer.encode()[:1700].decode(errors="ignore") + "\n完整回复请查看对话记录。"
        view = "chat"
    return {"answer": answer, "session_id": turn.session_id, "pending": _pending(db, turn.session_id),
            "view": view, "tab": tab, "label": PAGES.get(view), "duplicate": False}


def dispatch(db, user, body):
    turn = _claim(db, user, body)
    if isinstance(turn, dict):
        return turn
    try:
        response = _respond(db, user, body, turn)
        _verify_binding(db, user, body.sender)
        turn.status = "done"
        db.commit()
        return response
    except Exception as exc:
        db.rollback()
        turn.status = "unknown"
        db.commit()
        if isinstance(exc, ApiError):
            raise
        logger.warning("企微消息结果待核实 (%s)", type(exc).__name__)
        raise ApiError("处理结果待核实，请先查看办理记录", http_status=503) from exc
