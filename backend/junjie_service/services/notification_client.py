"""M5-06 失败告警通知适配器（只调用 wenhao 的通知接口）。

不直接写 notification_log、不复制静默时段/限流重试逻辑；那些由通知服务自己负责。
未配置 NOTIFICATION_BASE_URL 时返回显式 stub 记录，不伪造“已发送”。
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from config import Settings

logger = logging.getLogger("junjie.report.notification")


def _as_text(value: Any, limit: int = 400) -> str:
    text = str(value or "").strip()
    return text[:limit]


def send_notification(
    settings: Settings,
    *,
    user_id: int,
    notification_type: str,
    title: str,
    content: str,
    target_url: str | None = None,
    related_type: str = "report_generation",
    related_id: int | None = None,
    channels: list[str] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """向一个接收人发送通知；返回 {"status": "stub"|"sent"|"failed", ...}。"""
    payload = {
        "user_id": user_id,
        "notification_type": notification_type,
        "title": title,
        "content": content,
        "target_url": target_url or "",
        "channels": channels or ["system", "wechat"],
        "related_type": related_type,
        "related_id": related_id,
    }
    if idempotency_key:
        payload["idempotency_key"] = idempotency_key
    url = settings.notification_url
    if not url:
        logger.warning(
            "report failure notification stub: user=%s related=%s target=%s",
            user_id,
            related_id,
            target_url,
        )
        return {
            "status": "stub",
            "user_id": user_id,
            "error_category": "not_configured",
            "message": "通知接口未配置（NOTIFICATION_BASE_URL 为空），仅留存 stub 告警",
        }

    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    token = (settings.notification_service_token or "").strip()
    if token:
        headers["X-Service-Key"] = token
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(
            request, timeout=settings.notification_timeout_seconds
        ) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        return {
            "status": "failed",
            "user_id": user_id,
            "error_category": f"http_{exc.code}",
            "message": f"通知接口 HTTP {exc.code}：{_as_text(detail)}",
        }
    except Exception as exc:  # noqa: BLE001 - failure alert must never break report flow
        return {
            "status": "failed",
            "user_id": user_id,
            "error_category": "timeout" if "Timeout" in type(exc).__name__ else "network",
            "message": f"通知接口调用异常：{type(exc).__name__}",
        }

    try:
        parsed = json.loads(body) if body.strip() else {}
    except json.JSONDecodeError:
        return {
            "status": "failed",
            "user_id": user_id,
            "error_category": "invalid_response",
            "message": "通知接口返回不是合法 JSON",
        }
    if not isinstance(parsed, dict) or parsed.get("code") not in (0, "0"):
        return {
            "status": "failed",
            "user_id": user_id,
            "error_category": "rejected_or_invalid",
            "message": f"通知接口未返回成功业务码：code={parsed.get('code') if isinstance(parsed, dict) else 'invalid'}" if isinstance(parsed, dict) else "通知接口未返回合法回执，未确认送达",
        }
    # The real wenhao enqueue receipt carries data.send_status. A business code
    # alone is not delivery evidence (it may be queued, failed, retrying or mock).
    data = parsed.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("send_status"), str):
        return {"status": "failed", "user_id": user_id, "error_category": "missing_receipt", "message": "通知接口回执缺少 send_status，未确认送达", "response": parsed}
    delivered = data["send_status"]
    deliveries = data.get("deliveries")
    mocked = isinstance(deliveries, list) and any(isinstance(x, dict) and x.get("mock") is True for x in deliveries)
    valid_log_id = isinstance(data.get("log_id"), int) and not isinstance(data.get("log_id"), bool) and data["log_id"] > 0
    if delivered == "sent" and valid_log_id and not mocked:
        status = "sent"
    elif delivered in {"queued", "pending", "retrying", "sent"}:
        status = "pending"
    else:
        status = "failed"
    return {
        "status": status,
        "user_id": user_id,
        "message": "ok" if status == "sent" else f"通知回执状态：{_as_text(delivered)}" + ("（模拟，不计为真实送达）" if mocked else ""),
        "send_status": delivered,
        "mock": mocked,
        "log_id": data.get("log_id"),
        "error_category": None if delivered == "sent" and valid_log_id and not mocked else "unconfirmed_receipt",
        "response": parsed if isinstance(parsed, (dict, list)) else {},
    }


def notify_report_failure(
    settings: Settings,
    *,
    report_id: int | None,
    report_title: str,
    error_message: str,
    recipients: list[int],
) -> dict[str, Any]:
    """通知一个或多个接收人；汇总为 sent/partial/failed/stub。"""
    unique: list[int] = []
    for item in recipients or []:
        if isinstance(item, bool):
            continue
        try:
            uid = int(item)
        except (TypeError, ValueError):
            continue
        if uid > 0 and uid not in unique:
            unique.append(uid)
    if not unique:
        return {"status": "failed", "error": "没有可用告警接收人", "results": []}

    results = []
    title = f"报告生成失败：{report_title}"[:200]
    content = (
        f"报告《{report_title}》生成失败（report_id={report_id if report_id is not None else '未写入'}）。"
        f"失败原因：{_as_text(error_message, 800)}"
    )
    target_url = f"/api/junjie/report/{report_id}" if report_id is not None else ""
    for uid in unique:
        results.append(
            send_notification(
                settings,
                user_id=uid,
                notification_type="report_failed",
                title=title,
                content=content,
                target_url=target_url,
                related_type="report_generation",
                related_id=report_id,
            )
        )
    statuses = [item["status"] for item in results]
    if all(status == "sent" for status in statuses):
        status = "sent"
    elif all(status == "stub" for status in statuses):
        status = "stub"
    elif any(status in {"sent", "failed"} for status in statuses) and any(
        status == "failed" for status in statuses
    ):
        status = "partial" if any(status == "sent" for status in statuses) else "failed"
    else:
        # sent + stub 混合（极少见）；视为 sent 并把 stub 记入错误摘要。
        status = "sent" if any(item == "sent" for item in statuses) else "stub"
    errors = [
        f"user={item.get('user_id')} {item.get('message', '')}"
        for item in results
        if item.get("status") != "sent"
    ]
    return {
        "status": status,
        "error": _as_text("；".join(errors), 500) if errors else None,
        "results": results,
    }
