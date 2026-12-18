"""企微身份绑定、对话续接与主动回复。"""

import logging
import re
from threading import Lock

import httpx
from fastapi import HTTPException
from pymysql.err import MySQLError

from app.adapters import wecom
from app.adapters.base import DeliveryFailure
from app.core.auth import profile
from app.core.config import settings
from app.core.db import transaction
from app.repositories import accounts
from app.repositories import integration as repo
from app.schemas.dify import Chat
from app.services import assistant, auth

logger = logging.getLogger(__name__)
_roles = {
    "张明宇": "student",
    "林班主任": "team_leader",
    "张经理": "manager",
    "管理员": "admin",
    "陈顾问": "employee",
}
_h5 = re.compile(r"/wechat_app/h5/\?view=[a-zA-Z0-9_&=%-]+")
# 同一成员串行处理切换和对话，避免串号。每个本地账号仅缓存最近一次登录。
_locks = [Lock() for _ in range(64)]
_sessions = {}


def _switch(sender, name):
    role = _roles.get(name)
    if not role:
        return "可切换的演示身份有" + "、".join(_roles) + "。"
    with transaction() as db:
        account = accounts.find_account(db, username=auth.ACCOUNTS[role])
        if (
            not account
            or account["role_code"] != role
            or not repo.bind_wecom(db, account["user_id"], sender)
        ):
            return "演示账号不可用。"
    return f"已切换为{name}，可以开始新的对话。"


def _chat(sender, text):
    if settings.demo_enabled and text.startswith("切换 "):
        return _switch(sender, text[3:].strip())
    with transaction() as db:
        account = repo.find_user_by_wecom(db, sender)
        if not account:
            return "尚未绑定账号，" + (
                "请发送「切换 张明宇」体验。"
                if settings.demo_enabled
                else "请联系管理员。"
            )
        user = profile(account)
        uid = user["user_id"]
        key = repo.conversation_key(sender, uid)
        cached_key, token = _sessions.get(uid, (None, None))
        if cached_key != key or not accounts.session_user(db, token):
            token = auth.issue(db, account, "wecom")["session_token"]
            _sessions[uid] = (key, token)
        body = Chat(query=text, conversation_id=repo.wecom_conversation(db, key))

    # Dify 通过独立连接回调鉴权，必须先提交新会话。
    with transaction() as db:
        result = assistant.chat(db, user, token, body)
        # 远程处理期间，另一台演示手机可能已接管该账号。
        if repo.wecom_userid(db, uid) != sender or not accounts.session_user(db, token):
            return "绑定或登录状态已变更，请重新发送。"
        if conversation := result.get("conversation_id"):
            repo.remember_wecom(db, key, uid, conversation)
    return result["answer"]


def handle_text(sender, text):
    with _locks[hash(sender) % len(_locks)]:
        try:
            answer = _chat(sender, text)
        except HTTPException as exc:
            answer = exc.detail
        except (MySQLError, ValueError) as exc:
            logger.error("企微对话失败 (%s)", type(exc).__name__)
            answer = "暂时无法处理，请稍后核对办理进度。"
        try:
            link = _h5.search(answer)
            if link and settings.wecom_public_url:
                wecom.push(
                    sender, "留学服务助手", answer.replace(link[0], "").strip(), link[0]
                )
            else:
                wecom.send_text(sender, answer)
        except (
            DeliveryFailure,
            httpx.HTTPError,
            httpx.InvalidURL,
            ValueError,
            LookupError,
        ) as exc:
            logger.error("企微回复投递失败 (%s)", type(exc).__name__)
