"""跨组服务客户端：俊杰审计 / 吕清 LLM / 文浩通知 / 泽南 CRM 线索。

约定（见 docs/TEAM_DEV_GUIDE.md）：
- 审计 POST /api/junjie/audit/check
- LLM  POST /api/lvqing/llm/invoke
- 通知 POST /api/wenhao/notify/send
- 仅当 MOCK_BASE_SERVICES=true 时模拟审计、通知；真实回包异常不自动放行，
  Mock 调用会打印 [MOCK] 日志以便演示确认。
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any
from urllib import error as urlerror
from urllib import request as urlrequest
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from services.assistant_policy import local_only, public_prompt
from exceptions import ApiError
from models import StudentNotifyOutbox, SysUser
from hashlib import sha256

logger = logging.getLogger("qimei.clients")


def _mock_log(service: str, action: str, payload: dict[str, Any]) -> None:
    logger.warning("[MOCK] %s %s %s", service, action, payload)


def _post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    req = urlrequest.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    audit = url == settings.junjie_base_url.rstrip("/") + "/api/junjie/audit/check"
    notify = url == settings.wenhao_base_url.rstrip("/") + "/api/wenhao/notify/send"
    if audit or (notify and settings.wenhao_notify_key):
        endpoint = urlsplit(url)
        if (endpoint.username is not None or endpoint.password is not None or not endpoint.hostname
                or endpoint.query or endpoint.fragment or endpoint.scheme not in ("http", "https")
                or (endpoint.scheme == "http" and endpoint.hostname not in ("localhost", "127.0.0.1", "::1"))):
            raise ValueError("服务凭据只允许用于本机或 HTTPS 服务地址")
        if audit:
            if not settings.audit_service_token:
                raise ValueError("未配置审计服务调用凭证")
            req.add_unredirected_header("X-Audit-Token", settings.audit_service_token)
        else:
            req.add_unredirected_header("X-Service-Key", settings.wenhao_notify_key)
    try:
        timeout = max(settings.http_timeout, 35) if audit and payload.get("target_table") == "student_upsell_lead" else settings.http_timeout
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urlerror.HTTPError as exc:
        if audit and exc.code == 403 and exc.filename == url:
            # M0-04 以 HTTP 403 携带待复核和拒绝决定。错误响应绝不能放行。
            try:
                blocked = json.loads(exc.read(65536))
                data = _receipt(blocked, expected_code=4003)
                if data.get("audit_status") in ("pending", "rejected") and _valid_id(data.get("audit_log_id")):
                    return blocked
            except (ValueError, OSError, TypeError):
                pass
            raise RuntimeError("审计拒绝响应缺少有效决定") from exc
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"HTTP {exc.code}: {detail or exc.reason}") from exc
    except urlerror.URLError as exc:
        raise RuntimeError(f"无法连接 {url}: {exc.reason}") from exc


# ------------------------------------------------------------
# 审计
# ------------------------------------------------------------
def _receipt(result: Any, *, expected_code: int = 0) -> dict[str, Any]:
    # bool 是 int 的子类，不能让 false 冒充业务码 0。
    if not isinstance(result, dict) or type(result.get("code")) is not int or result["code"] != expected_code:
        raise ValueError("业务码无效")
    data = result.get("data")
    if not isinstance(data, dict) or not data or result.get("success", True) is not True:
        raise ValueError("回执无效")
    # 对端可在降级时同时给出 code=0、业务编号和模拟成功标记。
    for part in (result, data):
        if any(part.get(flag, False) is not False for flag in ("mock", "is_mock", "degraded")):
            raise ValueError("模拟或降级回执")
        if any(str(part.get(key, "")).strip().lower() == "mock" for key in ("source", "audit_source")):
            raise ValueError("模拟来源")
    return data


def _valid_id(value: Any) -> bool:
    return type(value) is int and 0 < value < 2**63


class AuditError(ApiError):
    """调用方可据此保留紧急求助入口，不能绕过审计写库。"""


class AuditPending(AuditError):
    """人工复核尚无放行结论。"""


def audit_check(
    operator_id: int | str,
    target_table: str,
    primary_model: str,
    payload: dict[str, Any] | str,
    *,
    action_type: str = "db_write",
    module_name: str = "qimei",
) -> dict[str, Any]:
    body = {
        "module_name": module_name,
        "operator_id": operator_id,
        "action_type": action_type,
        "target_table": target_table,
        "primary_model": primary_model,
        "payload": payload,
    }
    if settings.mock_base_services:
        _mock_log("junjie", "audit/check", {"action": action_type, "table": target_table})
        return {
            "audit_status": "approved",
            "audit_model": "mock-audit",
            "audit_reason": "[MOCK] 本地演示自动通过",
            "audit_log_id": None,
        }
    if operator_id == "system":
        value = settings.audit_system_operator_id
        if not (value.isascii() and value.isdecimal() and len(value) <= 19 and _valid_id(int(value))):
            logger.error("定时审计缺少有效的 QIMEI_AUDIT_SYSTEM_OPERATOR_ID")
            raise AuditError("定时任务未配置有效审计账号，写入已拦截", code=5000, http_status=503)
        body["operator_id"] = int(value)
    try:
        result = _post_json(
            settings.junjie_base_url.rstrip("/") + "/api/junjie/audit/check", body
        )
        if isinstance(result, dict) and result.get("code") == 4003:
            denial = _receipt(result, expected_code=4003)
            if denial.get("audit_status") == "pending" and _valid_id(denial.get("audit_log_id")):
                return {"audit_status": "pending"}
            if denial.get("audit_status") == "rejected":
                return {"audit_status": "rejected", "audit_reason": "操作未通过审计校验"}
            raise ValueError("审计未放行")
        data = _receipt(result)
        status = data.get("audit_status")
        if status == "rejected":
            return {"audit_status": status, "audit_reason": "操作未通过审计校验"}
        if (status != "approved" or data.get("success", True) is not True
                or not _valid_id(data.get("audit_log_id"))):
            raise ValueError("缺少明确审计通过凭据")
        return {key: data.get(key) for key in ("audit_status", "audit_model", "audit_reason", "audit_log_id")}
    except Exception as exc:
        logger.warning("审计未获有效回执，已阻止写入 (%s)", type(exc).__name__)
        raise AuditError("审计服务暂不可用，写入已拦截", code=5000, http_status=503) from exc


def audit_write_or_raise(
    operator_id: int | str,
    target_table: str,
    primary_model: str,
    payload: dict[str, Any] | str,
    *,
    action_type: str = "db_write",
) -> dict[str, Any]:
    res = audit_check(operator_id, target_table, primary_model, payload, action_type=action_type)
    if res.get("audit_status") == "pending":
        raise AuditPending("审计待人工复核，写入已拦截", code=4003, http_status=403)
    if res.get("audit_status") != "approved":
        raise AuditError(
            res.get("audit_reason") or "操作未通过审计校验",
            code=4003,
            http_status=403,
        )
    return res


# ------------------------------------------------------------
# LLM 调用（用于心理疏导话术、学业建议、增值话术等）
# ------------------------------------------------------------
def llm_invoke(
    scene: str,
    prompt: str,
    *,
    fallback_text: str = "",
    messages: list[dict[str, str]] | None = None,
    allow_fallback: bool = True,
) -> dict[str, Any]:
    body = {
        "scene": scene,
        "prompt": prompt,
        "messages": messages or [],
        "allow_fallback": allow_fallback,
    }
    # 业务场景均使用调用方提供的本地规则，禁止通用模型改判。
    if settings.mock_base_services or scene != "public_study" or not settings.public_model_enabled or not public_prompt(prompt):
        _mock_log("lvqing", "llm/invoke", {"scene": scene})
        return {"reply": fallback_text, "model_used": "mock-rule", "is_fallback": True}
    try:
        body.update(prompt=public_prompt(prompt), messages=[])
        result = _post_json(
            settings.lvqing_base_url.rstrip("/") + "/api/lvqing/llm/invoke", body
        )
        data = _receipt(result)
        reply = data.get("reply")
        if (isinstance(reply, str) and reply.strip() and data.get("success", True) is True
                and type(data.get("is_fallback", False)) is bool):
            return {
                "reply": reply,
                "model_used": data.get("model_used", "lvqing"),
                "is_fallback": data.get("is_fallback", False),
            }
        raise ValueError("LLM 未返回有效文本")
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM 服务不可用 (%s)", type(exc).__name__)
        if allow_fallback:
            return {"reply": fallback_text, "model_used": "local-rule", "is_fallback": True}
        raise ApiError("AI 服务暂不可用，请稍后再试", code=5000, http_status=503) from exc


# ------------------------------------------------------------
# DeepSeek-V4.1-Flash 兜底模型（OpenAI 兼容 /chat/completions）
# ------------------------------------------------------------
_OUTBOUND_PII_PATTERNS = (
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"(?<!\d)(?:\+?86[-\s]?)?1[3-9]\d(?:[-\s]?\d){8}(?!\d)"),
    re.compile(r"(?<!\d)\d{6}(?:[-\s]?\d){11}(?:[-\s]?[\dXx])(?!\d)"),
    re.compile(r"(?<!\d)(?:\d[-\s]?){15,18}\d(?!\d)"),
    re.compile(r"(?<![A-Za-z0-9])[EeGgDdSsPp]\d{7,8}(?![A-Za-z0-9])"),
    re.compile(r"(?<!\d)\d{11,}(?!\d)"),
)


def _sanitize_external_text(text: Any, limit: int) -> str:
    """发往外部模型前的最后一道脱敏：去除控制字符与常见 PII，并限制长度。"""
    cleaned = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(text or ""))
    for pattern in _OUTBOUND_PII_PATTERNS:
        cleaned = pattern.sub("[已脱敏]", cleaned)
    cleaned = cleaned.strip()
    return cleaned[: max(0, int(limit or 0))]


def deepseek_chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    max_tokens: int | None = None,
    temperature: float = 0.6,
    trusted_context: bool = False,
    private_query: bool = False,
    current_question: bool = False,
) -> dict[str, Any]:
    """调用 DeepSeek 对话接口。

    仅用于学生提问经业务数据库/知识库无法回答、且与常见问题不相关时的兜底回答。
    未启用、未配置 API Key 或调用失败时返回 ok=False，由调用方降级为原有规则/模板回复。

    current_question 仅放行由聊天服务核对过的本轮问题，不允许携带历史或系统背景。
    trusted_context/private_query 只能由内部兜底编排显式传入，并且都要求
    settings.memory_external_enabled=true（隐私策略批准后的受控路径）：
    - trusted_context：允许发送经 memory_service 脱敏装配的系统背景资料；
    - private_query：允许发送非公共白名单的学生兜底问题（同样先脱敏）。
    未显式授权当前问题或私有问题时，保持原有公共问法白名单边界。
    """
    model_name = model or settings.deepseek_model
    last = messages[-1] if messages and messages[-1].get("role") == "user" else None
    raw_user = str(last.get("content") or "") if last else ""
    public = public_prompt(raw_user)
    prompt: str | None = None
    if public:
        prompt = public
    elif current_question and settings.current_question_only and not local_only(raw_user):
        prompt = _sanitize_external_text(raw_user, 2000)
    elif private_query and settings.memory_external_enabled and not local_only(raw_user):
        prompt = _sanitize_external_text(raw_user, 2000)
    if settings.mock_base_services or not settings.public_model_enabled or not prompt or not settings.deepseek_enabled:
        return {"ok": False, "reply": "", "model": model_name, "error": "disabled"}
    api_key = (settings.deepseek_api_key or "").strip()
    if not api_key:
        logger.warning("DeepSeek API Key 未配置，跳过兜底模型调用")
        return {"ok": False, "reply": "", "model": model_name, "error": "no_api_key"}
    url = settings.deepseek_api_url.strip()
    if not url:
        return {"ok": False, "reply": "", "model": model_name, "error": "no_api_url"}
    outbound: list[dict[str, str]] = []
    if trusted_context and settings.memory_external_enabled:
        for item in messages[:-1]:
            if item.get("role") == "system":
                text = _sanitize_external_text(item.get("content"), settings.memory_external_max_chars)
                if text:
                    outbound.append({"role": "system", "content": text})
    outbound.append({"role": "user", "content": prompt})
    payload: dict[str, Any] = {
        "model": model_name,
        "messages": outbound,
        "temperature": temperature,
        "max_tokens": max_tokens or settings.deepseek_max_tokens,
        "stream": False,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urlrequest.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urlrequest.urlopen(req, timeout=settings.deepseek_timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        result = json.loads(raw) if raw else {}
        choices = result.get("choices") or []
        content = ""
        if choices:
            message = choices[0].get("message") or {}
            raw_content = message.get("content")
            if isinstance(raw_content, str):
                content = raw_content.strip()
        if not content:
            raise ValueError("DeepSeek 返回为空")
        return {
            "ok": True,
            "reply": content,
            "model": result.get("model") or model_name,
            "usage": result.get("usage") or {},
        }
    except Exception as exc:
        logger.warning("公开问答未取得结果 (%s)", type(exc).__name__)
        return {"ok": False, "reply": "", "model": model_name, "error": type(exc).__name__}


# ------------------------------------------------------------
# 通知（文浩）
# ------------------------------------------------------------
def _record_outbox(
    db: Session,
    *,
    user_id: int,
    notification_type: str,
    title: str,
    content: str,
    target_url: str | None,
    channels: list[str] | None,
    related_type: str | None,
    related_id: int | None,
    status: str,
    is_mock: bool,
    response: str | None,
) -> StudentNotifyOutbox:
    row = StudentNotifyOutbox(
        user_id=user_id,
        notification_type=notification_type,
        title=title[:255],
        content=content,
        target_url=target_url,
        channels=channels or ["system"],
        related_type=related_type,
        related_id=related_id,
        status=status,
        is_mock=1 if is_mock else 0,
        response=response,
    )
    db.add(row)
    db.flush()  # 由业务调用方提交，禁止连带提交尚未审计的变更。
    return row


def _notification_status(data: dict[str, Any]) -> str:
    """中心受理只说明已接管渠道重试，不能推断发送成功。"""
    status = data.get("send_status")
    accepted = data.get("accepted")
    if "accepted" in data and type(accepted) is not bool:
        return "unknown"
    if "log_id" in data and data["log_id"] is not None and not _valid_id(data["log_id"]):
        return "unknown"
    if status in ("not_accepted", "failed") and (status == "not_accepted" or accepted is False):
        if accepted is True or data.get("log_id") is not None or data.get("success") is True:
            return "unknown"
        return "not_accepted"
    if accepted is False:
        return "unknown"
    if status == "failed":
        return "failed"
    if not _valid_id(data.get("log_id")) or data.get("success", True) is not True:
        return "unknown"
    if status == "accepted":
        return "accepted"
    count = data.get("retry_count")
    if status == "sent" and type(count) is int and count >= 0:
        return "sent"
    return "unknown"


# Dify 运行记录仅保留办事提示。文书标题、修改说明、报名备注与答复原文留在业务端。
_M008_MESSAGES = {
    "exam_application_created": ("考试申请已登记", "请登录查看申请进度和负责人通知状态，正式报名以考点为准。"),
    "document_pending": ("新文书待确认", "请登录查看最新文书并确认或退回修改。"),
    "document_pending_guardian": ("文书待家长确认", "学生已确认文书，请登录查看并确认或退回修改。"),
    "knowledge_gap_answer": ("老师回复了你的问题", "你的待确认问题有新回复，请登录查看。"),
}


_WECOM_NOTICES = {
    "silence_recall": ("最近还好吗？", "如果需要帮助，随时可以联系学生助手。"),
    "silence_followup": ("近况问候", "方便时可以回复近况，告诉我们需要哪些帮助。"),
    "morning_greeting": ("早上好", "新的一天，记得查看今天的安排。"),
    "class_reminder": ("上课提醒", "课程即将开始，请留意上课时间。"),
    "custom_reminder": ("提醒时间到了", "你设置的提醒已到时间，请打开学业考务查看。"),
    "task_reminder": ("服务任务提醒", "请打开申请中心查看待处理任务。"),
    "deadline_reminder": ("学业截止提醒", "请打开学业考务查看即将截止的事项。"),
    "progress_update": ("申请进度已更新", "请打开进度追踪查看最新信息。"),
}


def _previous_m008(db: Session, body: dict[str, Any], key: str) -> dict[str, Any] | None:
    # 只复用本地真实发送记录。并发请求和事务回滚后的重放由中心按同一键去重。
    previous = db.scalar(select(StudentNotifyOutbox).filter_by(
        user_id=body["user_id"], notification_type=body["notification_type"], is_mock=0,
        related_type=body["related_type"], related_id=body["related_id"],
    ).where(StudentNotifyOutbox.response.contains(
        f'"idempotency_key": "{key}"', autoescape=True
    )).order_by(StudentNotifyOutbox.id.desc()).limit(1))
    if previous is None:
        return None
    receipt = json.loads(previous.response)
    return {**receipt, "send_status": previous.status, "outbox_id": previous.id,
            "duplicate": True, "is_mock": False}


def notify_send(
    db: Session,
    *,
    user_id: int,
    notification_type: str,
    title: str,
    content: str,
    target_url: str | None = None,
    channels: list[str] | None = None,
    related_type: str | None = None,
    related_id: int | None = None,
    track_acceptance: bool = False,
    urgent: bool = False,
    exam_handover: bool = False,
    answer_revision: str | None = None,
    occurrence: str | None = None,
) -> dict[str, Any]:
    from services.student_events import link
    target_url = link(db, target_url, related_type, notification_type, related_id)
    channels = channels or ["system"]
    body = {
        "user_id": user_id,
        "notification_type": notification_type,
        "title": title,
        "content": content,
        "target_url": target_url,
        "channels": channels,
        "related_type": related_type,
        "related_id": related_id,
    }
    mock = settings.mock_base_services
    via_m008 = notification_type in _M008_MESSAGES or (
        exam_handover and notification_type == "human_handover" and not urgent
    )
    event_key = None
    channel_status = {}
    channel_logs = {}
    status, retries, log_id = "unknown", 0, None
    if mock:
        _mock_log("wenhao", "notify/send", {"type": notification_type})
        status = "sent"
    else:
        try:
            # 通知中心仅接受站内路径。原始定位参数留在本模块，跨服务按关联类型和编号定位。
            target = (target_url or "/qimei/").partition("?")[0]
            if not re.fullmatch(r"/[a-zA-Z0-9_/-]*(?:#[a-zA-Z0-9_/-]+)?", target) or "//" in target:
                target = "/qimei/"
            request_body = {**body, "target_url": target}
            if urgent:
                request_body["priority"] = "urgent"
                request_body["notification_type"] = "psych_alert"
            elif notification_type == "refund_alert":
                request_body["priority"] = "high"
            periodic = notification_type in _WECOM_NOTICES and bool(occurrence)
            if (settings.wecom_push_enabled and not urgent and (via_m008 or periodic)
                    and channels == ["system"]):
                account = db.get(SysUser, user_id, populate_existing=True)
                if account and account.status == "normal" and account.wecom_userid:
                    channels = ["system", "wecom"]
                    body["channels"] = request_body["channels"] = channels
                    via_m008 = True
                    if periodic:
                        request_body["title"], request_body["content"] = _WECOM_NOTICES[notification_type]
            if via_m008:
                from services.workflow_service import send_notification

                if not _valid_id(related_id) or not _valid_id(user_id):
                    raise ValueError("M0-08 缺少有效的业务记录或接收人")
                key = f"qimei:{notification_type}:{related_id}:{user_id}"
                if notification_type == "knowledge_gap_answer" and answer_revision:
                    key += f":{answer_revision}"
                if periodic:
                    key += ":" + sha256(occurrence.encode()).hexdigest()[:24]
                previous = _previous_m008(db, body, key)
                if previous is not None:
                    return previous
                if not settings.m008_base_url or not settings.m008_api_key:
                    logger.warning("M0-08 未配置，未发起通知")
                    # 未调用 Dify，不保存事件键，允许修复配置后重试。
                    status = "failed"
                    raise ValueError("M0-08 未配置")
                event_key = key
                request_body["idempotency_key"] = key
                if notification_type in _M008_MESSAGES:
                    request_body["title"], request_body["content"] = _M008_MESSAGES[notification_type]
                data = _receipt({"code": 0, "data": send_notification(request_body)})
            else:
                if related_type == "student_human_handover" and related_id:
                    request_body["idempotency_key"] = f"qimei:{notification_type}:{related_id}:{user_id}"
                data = _receipt(_post_json(settings.wenhao_base_url.rstrip("/") + "/api/wenhao/notify/send", request_body))
            if "deliveries" in data:
                deliveries = data["deliveries"]
                multi = via_m008 and channels == ["system", "wecom"]
                if (not isinstance(deliveries, list) or len(deliveries) != len(set(channels))
                        or not all(isinstance(d, dict) and d.get("mock") is False
                                   and _valid_id(d.get("log_id"))
                                   and (multi or d.get("send_status") == data.get("send_status"))
                                   for d in deliveries)
                        or {d.get("channel") for d in deliveries} != set(channels)
                        or data.get("log_id") != deliveries[0]["log_id"]):
                    raise ValueError("通知中心渠道回执不一致")
                if multi:
                    states = {d["send_status"] for d in deliveries}
                    expected = "partial" if len(states) > 1 else next(iter(states))
                    if (expected != data.get("send_status") or not states <= {"pending", "sent", "failed"}
                            or len({d["log_id"] for d in deliveries}) != 2):
                        raise ValueError("分渠道状态或编号异常")
                    channel_status = {d["channel"]: d["send_status"] for d in deliveries}
                    channel_logs = {d["channel"]: d["log_id"] for d in deliveries}
                    # 原调度任务以站内结果推进。企微由中心独立重试，不能重放整条消息。
                    data = {**data, "send_status": channel_status["system"], "log_id": channel_logs["system"]}
                if data.get("send_status") == "pending":
                    data = {**data, "send_status": "accepted"}
            count = data.get("retry_count")
            status = _notification_status(data)
            if not track_acceptance:
                # 保留非 C2 调用方约定的三态。
                if status == "accepted":
                    status = "unknown"
                elif status == "not_accepted":
                    status = "failed"
            if type(count) is int and count >= 0:
                retries = count
            if _valid_id(data.get("log_id")):
                log_id = data["log_id"]
        except Exception as exc:
            # 通知中心在入队前校验服务凭据。仅明确的本接口 401 能判为未受理。
            cause = exc.__cause__
            if ((urgent or notification_type == "refund_alert") and track_acceptance
                    and isinstance(cause, urlerror.HTTPError)
                    and cause.code == 401
                    and cause.filename == settings.wenhao_base_url.rstrip("/") + "/api/wenhao/notify/send"):
                status = "not_accepted"
                logger.warning("站内通知未受理，请核对通知服务凭据")
            elif status != "failed":
                logger.warning("通知结果待核实 (%s)", type(exc).__name__)

    if status == "sent" and not mock:
        # 仅复用同一中心回执，不能把另一接收人/业务对象的回执算入本次。
        previous = db.scalar(select(StudentNotifyOutbox).where(
            StudentNotifyOutbox.is_mock == 0, StudentNotifyOutbox.status == "sent",
            StudentNotifyOutbox.response.like(f'{{"log_id": {log_id},%'),
        ))
        if previous is not None:
            if not track_acceptance and all(getattr(previous, k) == v for k, v in body.items()):
                return {"send_status": "sent", "log_id": log_id, "retry_count": retries,
                        "outbox_id": previous.id, "duplicate": True, "is_mock": False}
            status = "unknown"
    receipt = {"log_id": log_id, "send_status": status, "retry_count": retries, "is_mock": mock}
    if event_key:
        receipt["idempotency_key"] = event_key
    if channel_status:
        receipt.update(channel_status=channel_status, channel_logs=channel_logs)
    row = _record_outbox(db, **body, status=status, is_mock=mock,
                         response="[MOCK] 本地已记录，未真实发送" if mock else json.dumps(receipt))
    return {**receipt, "outbox_id": row.id}
