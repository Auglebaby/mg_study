"""门户 M4 只读问答。外发限定为公共短句，无登录令牌、档案、会话或查询结果。"""
import hashlib
import hmac
import json
import re
import secrets
import ssl
import time
from threading import Lock

import httpx

from config import settings
from exceptions import ApiError

SERVICE = "你希望了解如何联系老师，还是要正式反馈服务问题？本次没有提交投诉。"
PROGRESS = "请在已登录的学生门户查看本人的申请进度。材料审核结果以负责老师核实为准。"
MATERIALS = "请补充申请国家、院校、项目和入学季，以便核对适用的材料清单。"
CLARIFY = "你想查自己的申请进度、了解材料要求，还是反馈服务问题？"
# 规范问句同时作为外发白名单，不能把原文里的姓名、号码或附带指令送到共享应用。
QUESTIONS = {
    "materials": "申请要交哪些材料？",
    "progress": "我交的材料有进展吗？",
    "service": "老师一直没回我。",
}


def topic(text: str) -> str | None:
    """只接受单一只读诉求。复合句、否定、他人和详细业务资料留给原有处理流程。"""
    q = re.sub(r"\s+", "", text).rstrip("。？?!！")
    q = re.sub(r"^(?:请问|想问一下|麻烦问一下)[，,]?", "", q)
    if re.fullmatch(r"(?:留学|院校|学校)?申请(?:时|一般)?(?:都)?(?:需要|要|需)?(?:准备|提交|交|提供)?"
                    r"(?:什么|哪些|啥)(?:材料|资料)(?:呢|呀)?|申请(?:所需)?材料(?:清单)?有哪些", q):
        return "materials"
    if re.fullmatch(r"(?:请帮我查一下|帮我查一下|我|本人)(?:之前|昨天|已经|上次|刚刚)?"
                    r"(?:提交|交|上传|递交)(?:过|了)?的?(?:申请)?材料[，,]?(?:现在|最近)?"
                    r"(?:有(?:新)?(?:进展|进度|消息)了?吗|(?:办理|审核)?进度怎么样了?|审核完了?吗|到哪一步了?|办得怎么样了?)", q):
        return "progress"
    if re.fullmatch(r"(?:负责|我的)?(?:班主任|顾问|老师|顾问老师)(?:一直|总是|还|很久|好几天)?"
                    r"(?:都)?(?:没有|没|不)(?:回复|回)(?:我|我的消息|消息)?(?:了|怎么办)?", q):
        return "service"
    return None


def _tag(prefix: str, question: str) -> str:
    raw = f"m4-portal-readonly:{prefix}:{question}".encode()
    return hmac.new(settings.dify_api_key.encode(), raw, hashlib.sha256).hexdigest()[:32]


def _issue(question: str) -> str:
    prefix = f"p1.{int(time.time())}.{secrets.token_hex(7)}"
    return f"{prefix}.{_tag(prefix, question)}"


_lock = Lock()
_pending = {}


def callback(code, content, user, conversation, stage, ticket, outputs):
    """仅由已鉴权的回调入口调用。一次分流、至多一次分类回传，不访问学生库。"""
    prefix, _, tag = code.rpartition(".")
    now = int(time.time())
    if (not re.fullmatch(r"p1\.\d{10}\.[a-f0-9]{14}", prefix)
            or not 0 <= now - int(prefix.split(".")[1]) < 60
            or content not in QUESTIONS.values()
            or not secrets.compare_digest(tag.encode(), _tag(prefix, content).encode())):
        raise ApiError("门户请求无效或已过期", http_status=403)
    kind = topic(content)
    with _lock:
        for key in [k for k, v in _pending.items() if v[0] <= now]:
            del _pending[key]
        if stage == "dispatch" and code not in _pending:
            challenge = "" if kind == "materials" else secrets.token_urlsafe(24)
            _pending[code] = (now + 60, user, conversation, challenge)
            if challenge:
                return {"route": "semantic", "text": content, "ticket": challenge}
            return {"route": "public", "intent": "knowledge_query", "language": "zh",
                    "query": ("申请要交哪些材料？学生未指定国家。仅以首条资料中的一份入学材料清单举例，"
                              "注明适用地区和依据，限列前三项，不推断其他地区要求。最后追问国家和项目。"),
                    "reply": MATERIALS, "submitted": False, "preview": False}
        pending = _pending.get(code)
        if (stage != "preview" or not pending or not pending[3] or pending[1:3] != (user, conversation)
                or not secrets.compare_digest(ticket.encode(), pending[3].encode())):
            raise ApiError("门户回执与本轮请求不匹配", http_status=409)
        _pending[code] = (pending[0], user, conversation, "")
    intent, reply = "clarify_request", CLARIFY
    if (outputs or {}).get("intent_hint") == kind:
        if kind == "progress":
            intent, reply = "progress_query", PROGRESS
        elif kind == "service":
            intent, reply = "clarify_service", SERVICE
    return {"route": "review", "intent": intent, "reply": reply, "language": "zh",
            "submitted": False, "preview": False}


def _read_events(lines):
    """只读最后的答复、执行编号和公开来源名，不存储节点参数或调试内容。"""
    answer, sources, run = [], [], ""
    completed = ended = approved = False
    deadline = time.monotonic() + 36
    for line in lines:
        if time.monotonic() > deadline:
            raise TimeoutError()
        if not line.startswith("data:"):
            continue
        event = json.loads(line[5:])
        kind = event.get("event")
        data = event.get("data") or {}
        if kind == "error":
            raise ValueError("workflow error")
        if kind == "workflow_started":
            run = event.get("workflow_run_id") or data.get("id")
        elif kind == "node_finished" and data.get("node_type") == "answer":
            # 发布版 M4 的“回复学生”只连接审核通过分支，异常提示节点不得当成答案。
            approved = data.get("node_id") == "1734431100004" and data.get("status") == "succeeded"
        elif kind == "workflow_finished":
            completed = data.get("status") == "succeeded"
        elif kind in ("message", "message_replace"):
            if kind == "message_replace":
                answer.clear()
            answer.append(event["answer"])
        elif kind == "message_end":
            ended = True
            for ref in (event.get("metadata") or {}).get("retriever_resources") or []:
                title = ref.get("document_name")
                if isinstance(title, str) and title not in sources and re.fullmatch(r"[\w .（）()【】《》-]{1,100}", title):
                    sources.append(title)
        if completed and ended:
            break
    text = "".join(answer).strip()
    if not (run and completed and ended and text):
        raise ValueError("incomplete chatflow")
    return text if approved else "", run, sources[:3]


def _call(question):
    base = settings.student_chat_base_url
    key = settings.student_chat_api_key
    if not base.startswith("https://") or not key or len(settings.dify_api_key) < 32:
        raise ValueError("missing chatflow settings")
    payload = {"inputs": {"binding_code": _issue(question), "language": "zh"},
               "response_mode": "streaming", "query": question,
               "user": "portal-" + secrets.token_hex(12), "auto_generate_name": False}
    tls = ssl.create_default_context(cafile=settings.student_chat_ca or None)
    with httpx.Client(verify=tls, trust_env=False, timeout=22) as client:
        with client.stream("POST", base + "/chat-messages", json=payload,
                           headers={"Authorization": "Bearer " + key}) as response:
            response.raise_for_status()
            return _read_events(response.iter_lines())


def resolve(kind):
    try:
        text, run, sources = _call(QUESTIONS[kind])
    except (httpx.HTTPError, OSError, ValueError, TypeError, AttributeError, KeyError):
        return "clarify_request", "学生助手工作流暂时不可用，请稍后重试。本次没有提交任何事项。", {"status": "unavailable"}
    trace = {"run_id": run, "status": "completed"}
    if kind == "progress" and text == PROGRESS:
        return "progress_query", text, trace
    if kind == "service" and text == SERVICE:
        return "clarify_service", text, trace
    if kind == "materials" and text and (sources or text == MATERIALS):
        trace["sources"] = sources
        if sources and text != MATERIALS:
            text += "\n检索来源：" + "、".join(sources)
        return "knowledge_query", text, trace
    trace["status"] = "unconfirmed"
    if kind == "materials":
        return "clarify_request", "暂时没有可核实的通用清单。" + MATERIALS, trace
    return "clarify_request", text if text == CLARIFY else "本轮未取得可核实的工作流回复，请稍后重试。", trace
