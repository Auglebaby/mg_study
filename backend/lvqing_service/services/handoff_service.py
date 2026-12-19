"""M2-11 转人工：低置信/投诉/明确要人工/高风险 → 在线状态 + 留言 + 会话摘要 + 留资写线索库 + 分配顾问。"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config import Settings
from ..utils import SHANGHAI_TZ, mask_contact, mask_text, now_shanghai
from .external import ExternalClients

logger = logging.getLogger("lvqing.handoff")

WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _naive_now() -> datetime:
    return datetime.now(SHANGHAI_TZ).replace(tzinfo=None)


class HandoffService:
    def __init__(self, settings: Settings, external: ExternalClients):
        self.settings = settings
        self.external = external
        self._lock = threading.RLock()

    # ---------------- 在线判断 ----------------
    def is_online(self, now: Optional[datetime] = None) -> bool:
        """人工在线时段：工作日（周一至周五）9:00-18:00。"""
        now = now or now_shanghai()
        if getattr(now, "tzinfo", None) is not None:
            now = now.astimezone(SHANGHAI_TZ)
        return now.weekday() < 5 and 9 <= now.hour < 18

    def online_status(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        online = self.is_online(now)
        return {
            "is_online": online,
            "hours": self.settings.human_online_hours,
            "message": "人工顾问当前在线。" if online else "当前非人工在线时段，已为您留言，顾问上线后会尽快联系您。",
        }

    def next_online_time(self, now: Optional[datetime] = None) -> str:
        cur = now or now_shanghai()
        if getattr(cur, "tzinfo", None) is not None:
            cur = cur.astimezone(SHANGHAI_TZ).replace(tzinfo=None)
        if cur.weekday() < 5 and cur.hour < 9:
            target = cur.replace(hour=9, minute=0, second=0, microsecond=0)
        elif cur.weekday() < 5 and cur.hour >= 18:
            target = (cur + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
            while target.weekday() >= 5:
                target += timedelta(days=1)
        elif cur.weekday() >= 5:
            target = (cur + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
            while target.weekday() >= 5:
                target += timedelta(days=1)
        else:
            return "现在"
        return f"{target.month}月{target.day}日（{WEEKDAY_CN[target.weekday()]}）{target.hour:02d}:00"

    # ---------------- 顾问分配 ----------------
    def route_consultant(self, country: Optional[str] = None) -> Dict[str, Any]:
        routing = self.settings.consultant_routing or {}
        if country and country in routing:
            entry = routing[country]
            return {"id": entry.get("id"), "name": entry.get("name"), "matched_by": country}
        return {
            "id": self.settings.default_consultant_id,
            "name": self.settings.default_consultant_name,
            "matched_by": "default",
        }

    # ---------------- 摘要 ----------------
    @staticmethod
    def build_summary(
        messages: List[Dict[str, str]],
        intents: Optional[List[str]] = None,
        slots: Optional[Dict[str, Any]] = None,
        extra: str = "",
    ) -> str:
        slots = slots or {}
        user_texts = [m.get("content", "") for m in messages if m.get("role") == "user"]
        last_user = mask_text(user_texts[-1]) if user_texts else ""
        parts = [f"用户最近诉求：{last_user[:120]}"] if last_user else []
        if len(user_texts) > 1:
            parts.append(f"会话共 {len(user_texts)} 条用户消息")
        if intents:
            parts.append("意图：" + "、".join(intents[:4]))
        slot_bits = []
        label = {
            "education": "学历",
            "country": "意向国家",
            "major": "专业",
            "budget": "预算",
            "timeline": "时间线",
            "name": "称呼",
            "contact": "联系方式",
        }
        for k, lbl in label.items():
            v = slots.get(k)
            if v:
                if k == "contact":
                    v = mask_contact(str(v))
                slot_bits.append(f"{lbl}：{v}")
        if slot_bits:
            parts.append("已收集信息：" + "；".join(slot_bits))
        if extra:
            parts.append(mask_text(extra))
        return "。".join(parts)[:500]

    # ---------------- 工单/线索 ----------------
    def _tickets_path(self) -> Path:
        return Path(self.settings.data_dir) / "handoff_tickets.json"

    def _load_tickets(self) -> List[Dict[str, Any]]:
        path = self._tickets_path()
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("tickets"), list):
                return data["tickets"]
            if isinstance(data, list):
                return data
        except Exception:  # noqa: BLE001
            logger.warning("读取 handoff_tickets.json 失败")
        return []

    def _save_tickets(self, tickets: List[Dict[str, Any]]):
        path = self._tickets_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"tickets": tickets}, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def public_ticket(self, t: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(t)
        out.pop("_slots", None)
        if out.get("contact"):
            out["contact"] = mask_contact(out["contact"])
        if out.get("summary"):
            out["summary"] = mask_text(out["summary"])
        return out

    def list_tickets(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [self.public_ticket(t) for t in self._load_tickets()]

    def create_ticket(
        self,
        session_id: str,
        user_id: Optional[int],
        summary: str,
        intent: str = "",
        slots: Optional[Dict[str, Any]] = None,
        contact: Optional[str] = None,
        name: Optional[str] = None,
        priority: str = "normal",
        source: str = "customer_agent",
        extra: str = "",
        create_lead: bool = True,
    ) -> Dict[str, Any]:
        slots = slots or {}
        country = slots.get("country")
        consultant = self.route_consultant(country)
        status_info = self.online_status()
        now = now_shanghai().isoformat(timespec="seconds")
        with self._lock:
            tickets = self._load_tickets()
            ticket_id = f"T{datetime.now(SHANGHAI_TZ).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
            ticket = {
                "ticket_id": ticket_id,
                "session_id": session_id,
                "user_id": user_id,
                "name": name or slots.get("name"),
                "contact": contact or slots.get("contact"),
                "summary": summary,
                "intent": intent,
                "priority": priority,
                "status": "open" if status_info["is_online"] else "waiting",
                "consultant": consultant,
                "online": status_info["is_online"],
                "source": source,
                "created_at": now,
                "updated_at": now,
                "_slots": {
                    k: v for k, v in slots.items() if v is not None
                },
            }
            tickets.append(ticket)
            self._save_tickets(tickets)

        lead_result: Optional[Dict[str, Any]] = None
        if create_lead and ticket.get("contact"):
            payload = {
                "customer_name": ticket.get("name") or "未留姓名",
                "contact_info": ticket["contact"],
                "source_channel": source,
                "source_detail": "lvqing_service/customer_agent",
                "intent": intent,
                "requirement": summary,
                "education": slots.get("education"),
                "country": slots.get("country"),
                "major": slots.get("major"),
                "budget": slots.get("budget"),
                "timeline": slots.get("timeline"),
                "ticket_id": ticket_id,
                "session_id": session_id,
                "consultant": consultant,
                "extra": extra[:400],
            }
            lead_result = self.external.lead_create(payload)
            ticket["lead_id"] = lead_result.get("lead_id")
            ticket["lead_status"] = lead_result.get("status")
            with self._lock:
                tickets2 = self._load_tickets()
                for t in tickets2:
                    if t.get("ticket_id") == ticket_id:
                        t["lead_id"] = ticket["lead_id"]
                        t["lead_status"] = ticket["lead_status"]
                self._save_tickets(tickets2)

        if status_info["is_online"]:
            message = (
                f"已为您转接人工顾问 {consultant['name']}，工单号 {ticket_id}，请稍候。"
            )
        else:
            message = (
                f"当前非人工在线时段（{self.settings.human_online_hours}），已为您留言并生成工单 {ticket_id}。"
                f"顾问 {consultant['name']} 将在上线后（预计 {self.next_online_time()}）尽快联系您。"
            )
        return {
            "ticket": self.public_ticket(ticket),
            "ticket_id": ticket_id,
            "status": ticket["status"],
            "online": status_info["is_online"],
            "hours": status_info["hours"],
            "consultant": consultant,
            "lead": lead_result,
            "lead_id": lead_result.get("lead_id") if lead_result else None,
            "message": message,
        }

    def attach_contact(
        self,
        ticket_id: str,
        contact: str,
        name: Optional[str] = None,
        source: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """先建工单、后补联系方式：更新工单并（如尚未留资）创建线索。"""
        with self._lock:
            tickets = self._load_tickets()
            target = next((t for t in tickets if t.get("ticket_id") == ticket_id), None)
            if not target:
                return None
            target["contact"] = contact
            if name:
                target["name"] = name
            target["updated_at"] = now_shanghai().isoformat(timespec="seconds")
            need_lead = not target.get("lead_id")
            slots = target.get("_slots") or {}
            self._save_tickets(tickets)

        lead_result = None
        if need_lead and contact:
            payload = {
                "customer_name": target.get("name") or "未留姓名",
                "contact_info": contact,
                "source_channel": source or target.get("source") or "customer_agent",
                "source_detail": "lvqing_service/customer_agent",
                "intent": target.get("intent", ""),
                "requirement": target.get("summary", ""),
                "education": slots.get("education"),
                "country": slots.get("country"),
                "major": slots.get("major"),
                "budget": slots.get("budget"),
                "timeline": slots.get("timeline"),
                "ticket_id": ticket_id,
                "session_id": target.get("session_id"),
                "consultant": target.get("consultant"),
                "extra": "",
            }
            lead_result = self.external.lead_create(payload)
            with self._lock:
                tickets2 = self._load_tickets()
                for t in tickets2:
                    if t.get("ticket_id") == ticket_id:
                        t["lead_id"] = lead_result.get("lead_id")
                        t["lead_status"] = lead_result.get("status")
                        t["updated_at"] = now_shanghai().isoformat(timespec="seconds")
                self._save_tickets(tickets2)
                target = next((t for t in tickets2 if t.get("ticket_id") == ticket_id), target)
        return {
            "ticket": self.public_ticket(target),
            "lead": lead_result,
            "lead_id": (lead_result or {}).get("lead_id") or target.get("lead_id"),
        }

    def ack_ticket(self, ticket_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            tickets = self._load_tickets()
            for t in tickets:
                if t.get("ticket_id") == ticket_id:
                    t["status"] = "processing"
                    t["acked_at"] = now_shanghai().isoformat(timespec="seconds")
                    self._save_tickets(tickets)
                    return self.public_ticket(t)
        return None
