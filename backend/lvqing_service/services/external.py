"""跨组契约调用（通知 wenhao / 线索 zenan），未启动时按 MOCK_BASE_SERVICES 走 Mock。"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

import httpx

from ..config import Settings

logger = logging.getLogger("lvqing.external")
JUNJIE_AUDIT_TIMEOUT_SECONDS = 75


class ExternalClients:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._mock_log: List[Dict[str, Any]] = []
        self._mock_seq = 1

    def _mock(self, target: str, payload: Dict[str, Any], response: Dict[str, Any]) -> Dict[str, Any]:
        self._mock_seq += 1
        # Payloads can contain contact details, user messages, or one-time confirm tokens.
        logger.info("[MOCK] %s payload_keys=%s", target, sorted(payload.keys()))
        self._mock_log.append({"id": self._mock_seq, "target": target, "at": __import__("time").time()})
        return response

    def mock_calls(self) -> List[Dict[str, Any]]:
        return list(self._mock_log)

    # ---------- 通知：POST /api/wenhao/notify/send ----------
    def notify_send(
        self,
        user_id: int,
        notification_type: str,
        title: str,
        content: str,
        related_type: str = "",
        related_id: int = 0,
        target_url: str = "",
        channels: List[str] | None = None,
    ) -> Dict[str, Any]:
        payload = {
            "user_id": user_id or 0,
            "notification_type": notification_type,
            "title": title,
            "content": content,
            "target_url": target_url or "/api/wenhao/web/",
            "channels": channels or ["system", "wechat"],
            "related_type": related_type or None,
            "related_id": related_id or None,
        }
        if self.settings.mock_base_services:
            return self._mock(
                "notify.send",
                payload,
                {"send_status": "sent", "retry_count": 0, "log_id": self._mock_seq},
            )
        try:
            headers = {}
            if self.settings.wenhao_service_key:
                headers["X-Service-Key"] = self.settings.wenhao_service_key
            resp = httpx.post(
                self.settings.wenhao_base_url.rstrip("/") + "/api/wenhao/notify/send",
                json=payload,
                headers=headers,
                timeout=self.settings.external_timeout_seconds,
            )
            resp.raise_for_status()
            body = resp.json()
            if body.get("code") == 0 and isinstance(body.get("data"), dict):
                return body["data"]
            return {"send_status": "failed", "retry_count": 0, "log_id": 0, "error": body.get("message", "")}
        except Exception as exc:  # noqa: BLE001
            logger.warning("通知服务调用失败：%s", exc)
            return {"send_status": "failed", "retry_count": 0, "log_id": 0, "error": str(exc)[:200]}

    # ---------- 审计：POST /api/junjie/audit/check ----------
    def audit_check(
        self,
        module_name: str,
        action_type: str,
        target_table: str,
        payload: Dict[str, Any],
        primary_model: str = "deepseek-v3",
        operator_id: int | None = None,
        require_live: bool = False,
    ) -> Dict[str, Any]:
        resolved_operator_id = operator_id or self.settings.junjie_audit_operator_id
        body = {
            "module_name": module_name,
            "operator_id": resolved_operator_id,
            "action_type": action_type,
            "target_table": target_table,
            "primary_model": primary_model,
            "payload": payload,
        }
        if require_live and (
            not self.settings.audit_service_token or resolved_operator_id < 1
        ):
            return {
                "audit_status": "pending",
                "audit_model": "",
                "audit_reason": "审计凭证或有效操作人配置缺失，未放行",
                "audit_log_id": 0,
                "http_status": None,
                "code": None,
            }
        if self.settings.mock_base_services and not require_live:
            return self._mock(
                "junjie.audit.check",
                body,
                {
                    "audit_status": "approved",
                    "audit_model": "deepseek-v3",
                    "audit_reason": "校验通过",
                    "audit_log_id": self._mock_seq,
                    "mock": True,
                },
            )
        try:
            headers = {}
            if self.settings.audit_service_token:
                headers["X-Audit-Token"] = self.settings.audit_service_token
            resp = httpx.post(
                self.settings.junjie_base_url.rstrip("/") + "/api/junjie/audit/check",
                json=body,
                headers=headers,
                timeout=JUNJIE_AUDIT_TIMEOUT_SECONDS,
            )
            result = resp.json()
            data = result.get("data") if isinstance(result, dict) else None
            http_status = resp.status_code
            response_code = result.get("code") if isinstance(result, dict) else None
            response_message = result.get("message", "") if isinstance(result, dict) else ""
            if (
                http_status == 200
                and isinstance(result, dict)
                and response_code == 0
                and isinstance(data, dict)
                and data.get("audit_status") == "approved"
            ):
                return {
                    **data,
                    "http_status": http_status,
                    "code": response_code,
                    "message": response_message,
                }
            reported_status = data.get("audit_status") if isinstance(data, dict) else None
            if reported_status in {"pending", "rejected"}:
                status = reported_status
            else:
                status = "pending" if http_status >= 500 else "rejected"
            if isinstance(data, dict):
                audit_reason = (
                    data.get("audit_reason")
                    or response_message
                    or "审计服务未批准，未放行"
                )
            else:
                audit_reason = response_message or "审计服务返回异常，未放行"
            return {
                "audit_status": status,
                "audit_model": data.get("audit_model", "") if isinstance(data, dict) else "",
                "audit_reason": audit_reason,
                "audit_log_id": data.get("audit_log_id", 0) if isinstance(data, dict) else 0,
                "risk_level": data.get("risk_level") if isinstance(data, dict) else None,
                "workflow_run_id": data.get("workflow_run_id") if isinstance(data, dict) else None,
                "http_status": http_status,
                "code": response_code,
                "message": response_message,
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("审计服务调用失败：%s", type(exc).__name__)
            return {
                "audit_status": "pending",
                "audit_model": "",
                "audit_reason": f"审计服务不可用：{type(exc).__name__}",
                "audit_log_id": 0,
                "http_status": None,
                "code": None,
            }

    # ---------- 线索：泽楠只读录入预览 + 写操作预览/确认 ----------
    def _zenan_post(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            response = httpx.post(
                self.settings.zenan_base_url.rstrip("/") + path,
                json=payload,
                timeout=self.settings.external_timeout_seconds,
            )
            body = response.json()
            if response.status_code == 200 and isinstance(body, dict) and body.get("code") == 0:
                return {"status": "ok", "data": body.get("data") or {}}
            return {"status": "failed", "error": str(body.get("message", "泽楠接口返回异常"))[:300]}
        except Exception as exc:  # noqa: BLE001
            logger.warning("泽楠写操作接口调用失败：%s", type(exc).__name__)
            return {"status": "unavailable", "error": type(exc).__name__}

    def lead_intake_preview(
        self, fields: Dict[str, Any], operator_id: int, operator_role: str
    ) -> Dict[str, Any]:
        payload = {
            "fields": fields,
            "operator_id": operator_id,
            "operator_role": operator_role,
            "owner_employee_id": fields.get("owner_employee_id") or operator_id,
            "source_channel": fields.get("source_channel") or "customer_agent",
        }
        if self.settings.mock_base_services:
            return self._mock("zenan.leads.intake.preview", payload, {"status": "mock", "data": {}})
        return self._zenan_post("/api/zenan/leads/intake/preview", payload)

    def lead_write_preview(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if self.settings.mock_base_services:
            return self._mock("zenan.write_ops.preview", payload, {"status": "mock", "data": {}})
        return self._zenan_post("/api/zenan/write-ops/preview", payload)

    def lead_write_confirm(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if self.settings.mock_base_services:
            return self._mock("zenan.write_ops.confirm", payload, {"status": "mock", "data": {}})
        return self._zenan_post("/api/zenan/write-ops/confirm", payload)

    def lead_write_cancel(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if self.settings.mock_base_services:
            return self._mock("zenan.write_ops.cancel", payload, {"status": "mock", "data": {}})
        return self._zenan_post("/api/zenan/write-ops/cancel", payload)

    # ---------- 访客留资不直接创建 CRM 线索 ----------
    def lead_create(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        logger.info("线索未写入泽楠：缺少已验证员工身份和 write-ops 确认上下文")
        return {
            "status": "pending_identity",
            "lead_id": None,
            "error": "需要已验证员工身份，并经泽楠写操作预览和确认；本次未提交 CRM 线索。",
        }

    # ---------- 用户画像研判：POST /api/zenan/profile/engine/evaluate ----------
    def profile_evaluate(self, fields: Dict[str, Any]) -> Dict[str, Any] | None:
        """用当前会话已知字段做只读画像试算；无主体时不写画像库或快照。"""
        payload = {
            "stage": "potential",
            "fields": fields,
            "source_type": "agent_chat",
            "record_snapshot": False,
        }
        if self.settings.mock_base_services:
            return self._mock(
                "zenan.profile.engine.evaluate",
                payload,
                {"products": [], "mock": True},
            )
        try:
            resp = httpx.post(
                self.settings.zenan_base_url.rstrip("/")
                + "/api/zenan/profile/engine/evaluate",
                json=payload,
                timeout=self.settings.external_timeout_seconds,
            )
            resp.raise_for_status()
            body = resp.json()
            if body.get("code") == 0 and isinstance(body.get("data"), dict):
                return body["data"]
            logger.warning("用户画像研判接口返回异常：%s", body.get("message", "unknown"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("用户画像研判接口调用失败：%s", exc)
        return None

    def profile_source_ingest(
        self, content: str, visitor_session_id: str, source_channel: str
    ) -> Dict[str, Any]:
        """经泽楠现有来源接口保存用户明确确认的画像事实。"""
        payload = {
            "content": content,
            "source_type": "text",
            "auto_extract": True,
            "visitor_session_id": visitor_session_id,
            "source_channel": source_channel,
        }
        if self.settings.mock_base_services:
            return self._mock(
                "zenan.sources.text",
                payload,
                {"status": "mock", "saved": False},
            )
        try:
            resp = httpx.post(
                self.settings.zenan_base_url.rstrip("/") + "/api/zenan/sources/text",
                json=payload,
                timeout=self.settings.external_timeout_seconds,
            )
            resp.raise_for_status()
            body = resp.json()
            if body.get("code") == 0 and isinstance(body.get("data"), dict):
                data = body["data"]
                if data.get("parse_status") == "success" and data.get("id"):
                    return {"status": "saved", "source_id": data["id"], "details": data}
                return {"status": "failed", "error": data.get("parse_error") or "来源解析未成功"}
            return {"status": "failed", "error": body.get("message", "来源接口返回异常")}
        except Exception as exc:  # noqa: BLE001
            logger.warning("画像来源录入接口调用失败：%s", exc)
            return {"status": "failed", "error": str(exc)[:200]}
