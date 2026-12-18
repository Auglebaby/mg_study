"""跨组服务客户端：俊钦审计 / 吕清 LLM / 文浩通知 / 泽南 CRM 线索。

约定（见 docs/TEAM_DEV_GUIDE.md）：
- 审计 POST /api/junjie/audit/check
- LLM  POST /api/lvqing/llm/invoke
- 通知 POST /api/wenhao/notify/send
- 当 QIMEI_MOCK_BASE_SERVICES=true（默认）或远端不可用时使用本地 Mock 降级，
  Mock 调用会打印 [MOCK] 日志以便演示确认。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any
from urllib import error as urlerror
from urllib import request as urlrequest

from sqlalchemy.orm import Session

from config import settings
from exceptions import ApiError
from models import StudentNotifyOutbox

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
    try:
        with urlrequest.urlopen(req, timeout=settings.http_timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urlerror.HTTPError as exc:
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
        _mock_log("junjie", "audit/check", body)
        return {
            "audit_status": "approved",
            "audit_model": "mock-audit",
            "audit_reason": "[MOCK] 本地演示自动通过",
            "audit_log_id": None,
        }
    try:
        result = _post_json(
            settings.junjie_base_url.rstrip("/") + "/api/junjie/audit/check", body
        )
        data = result.get("data", result)
        return {
            "audit_status": data.get("audit_status", "approved"),
            "audit_model": data.get("audit_model", "unknown"),
            "audit_reason": data.get("audit_reason", ""),
            "audit_log_id": data.get("audit_log_id"),
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("审计服务不可用，降级处理: %s", exc)
        if settings.mock_base_services:
            return {
                "audit_status": "approved",
                "audit_model": "mock-audit-fallback",
                "audit_reason": "[MOCK] 审计服务不可用，自动通过",
                "audit_log_id": None,
            }
        raise ApiError("审计服务暂不可用，写入已拦截", code=5000, http_status=503) from exc


def audit_write_or_raise(
    operator_id: int | str,
    target_table: str,
    primary_model: str,
    payload: dict[str, Any] | str,
    *,
    action_type: str = "db_write",
) -> dict[str, Any]:
    res = audit_check(operator_id, target_table, primary_model, payload, action_type=action_type)
    if res.get("audit_status") != "approved":
        raise ApiError(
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
    if settings.mock_base_services:
        _mock_log("lvqing", "llm/invoke", {"scene": scene, "prompt": prompt[:120]})
        return {"reply": fallback_text, "model_used": "mock-rule", "is_fallback": True}
    try:
        result = _post_json(
            settings.lvqing_base_url.rstrip("/") + "/api/lvqing/llm/invoke", body
        )
        data = result.get("data", result)
        reply = data.get("reply")
        if reply:
            return {
                "reply": reply,
                "model_used": data.get("model_used", "lvqing"),
                "is_fallback": data.get("is_fallback", False),
            }
        raise ValueError("LLM 返回为空")
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM 服务不可用（scene=%s）: %s", scene, exc)
        if allow_fallback:
            return {"reply": fallback_text, "model_used": "local-rule", "is_fallback": True}
        raise ApiError("AI 服务暂不可用，请稍后再试", code=5000, http_status=503) from exc


# ------------------------------------------------------------
# DeepSeek-V4.1-Flash 兜底模型（OpenAI 兼容 /chat/completions）
# ------------------------------------------------------------
def deepseek_chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    max_tokens: int | None = None,
    temperature: float = 0.6,
) -> dict[str, Any]:
    """调用 DeepSeek 对话接口。

    仅用于学生提问经业务数据库/知识库无法回答、且与常见问题不相关时的兜底回答。
    未启用、未配置 API Key 或调用失败时返回 ok=False，由调用方降级为原有规则/模板回复。
    """
    model_name = model or settings.deepseek_model
    if not settings.deepseek_enabled:
        return {"ok": False, "reply": "", "model": model_name, "error": "disabled"}
    api_key = (settings.deepseek_api_key or "").strip()
    if not api_key:
        logger.warning("DeepSeek API Key 未配置，跳过兜底模型调用")
        return {"ok": False, "reply": "", "model": model_name, "error": "no_api_key"}
    url = settings.deepseek_api_url.strip()
    if not url:
        return {"ok": False, "reply": "", "model": model_name, "error": "no_api_url"}
    payload: dict[str, Any] = {
        "model": model_name,
        "messages": messages,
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
            content = str(message.get("content") or "").strip()
        if not content:
            raise ValueError("DeepSeek 返回为空")
        return {
            "ok": True,
            "reply": content,
            "model": result.get("model") or model_name,
            "usage": result.get("usage") or {},
        }
    except urlerror.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:  # noqa: BLE001
            pass
        logger.warning("DeepSeek 调用失败: HTTP %s %s", exc.code, detail)
        return {
            "ok": False,
            "reply": "",
            "model": model_name,
            "error": f"HTTP {exc.code}: {detail or exc.reason}",
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("DeepSeek 调用失败: %s", exc)
        return {"ok": False, "reply": "", "model": model_name, "error": str(exc)}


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
    db.commit()
    db.refresh(row)
    return row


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
) -> dict[str, Any]:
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
    if settings.mock_base_services:
        _mock_log("wenhao", "notify/send", body)
        row = _record_outbox(
            db,
            user_id=user_id,
            notification_type=notification_type,
            title=title,
            content=content,
            target_url=target_url,
            channels=channels,
            related_type=related_type,
            related_id=related_id,
            status="sent",
            is_mock=True,
            response="[MOCK] 本地已记录，未真实发送",
        )
        return {"send_status": "sent", "retry_count": 0, "log_id": row.id}
    try:
        result = _post_json(
            settings.wenhao_base_url.rstrip("/") + "/api/wenhao/notify/send", body
        )
        data = result.get("data", result)
        send_status = data.get("send_status", "sent")
        retry_count = data.get("retry_count", 0)
        log_id = data.get("log_id")
        _record_outbox(
            db,
            user_id=user_id,
            notification_type=notification_type,
            title=title,
            content=content,
            target_url=target_url,
            channels=channels,
            related_type=related_type,
            related_id=related_id,
            status="sent" if send_status == "sent" else "failed",
            is_mock=False,
            response=str(data),
        )
        return {
            "send_status": send_status,
            "retry_count": retry_count,
            "log_id": log_id,
            "outbox_id": None,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("通知服务不可用，记录失败待重试: %s", exc)
        row = _record_outbox(
            db,
            user_id=user_id,
            notification_type=notification_type,
            title=title,
            content=content,
            target_url=target_url,
            channels=channels,
            related_type=related_type,
            related_id=related_id,
            status="failed",
            is_mock=False,
            response=f"error: {exc}",
        )
        return {"send_status": "failed", "retry_count": 0, "log_id": row.id, "outbox_id": row.id}


# ------------------------------------------------------------
# 泽南 CRM 线索推送（等待 zenan 提供 API，未提供前不真正写入 crm_lead）
# ------------------------------------------------------------
def push_lead_to_zenan(lead_payload: dict[str, Any]) -> dict[str, Any]:
    path = settings.zenan_lead_push_path or "/api/zenan/crm/lead"
    base = settings.zenan_base_url.rstrip("/")
    if settings.mock_base_services:
        _mock_log("zenan", "crm/lead/push", {"note": "Mock 模式，等待 zenan 提供接口"})
        return {
            "success": False,
            "status": "waiting_api",
            "zenan_lead_id": None,
            "message": "zenan CRM 线索接口尚未提供（Mock 模式），线索已保留在齐镁本地台账，待接口提供后推送。",
        }
    if not base:
        _mock_log("zenan", "crm/lead/push", {"note": "未配置 ZENAN_BASE_URL"})
        return {
            "success": False,
            "status": "waiting_api",
            "zenan_lead_id": None,
            "message": "zenan CRM 线索接口尚未提供/未配置，线索已保留在齐镁本地台账，待接口提供后推送。",
        }
    try:
        result = _post_json(base + path, lead_payload)
        data = result.get("data", result)
        lead_id = data.get("lead_id") or data.get("id") or data.get("crm_lead_id")
        return {
            "success": True,
            "status": "pushed",
            "zenan_lead_id": lead_id,
            "message": data.get("message", "已推送"),
            "raw": data,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("zenan 线索推送失败: %s", exc)
        return {
            "success": False,
            "status": "push_failed",
            "zenan_lead_id": None,
            "message": f"CRM 线索接口调用失败：{exc}",
        }
