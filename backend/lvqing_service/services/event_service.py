"""M2-09 活动报名闭环：查活动、报名校验、重复校验、满额候补、取消递补、通知。"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from ..config import Settings
from ..errors import AppError
from ..models import EventLecture, EventRegistration
from ..utils import SHANGHAI_TZ, mask_contact, mask_phone, now_shanghai
from .external import ExternalClients

logger = logging.getLogger("lvqing.event")
_PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
_EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
_NAME_RE = re.compile(r"^[\u4e00-\u9fa5A-Za-z·.\s]{2,32}$")


def _naive_now() -> datetime:
    return datetime.now(SHANGHAI_TZ).replace(tzinfo=None)


def phone_or_email(value: str) -> Optional[str]:
    v = (value or "").strip()
    digits = re.sub(r"[\s\-()（）]", "", v)
    if _PHONE_RE.match(digits):
        return digits
    if _EMAIL_RE.match(v):
        return v
    return None


class EventService:
    def __init__(self, settings: Settings, external: ExternalClients):
        self.settings = settings
        self.external = external
        self._lock = threading.RLock()

    # ---------------- 序列化 ----------------
    def _event_dict(self, e: EventLecture) -> Dict[str, Any]:
        remaining = None
        if e.max_participants is not None:
            remaining = max(0, int(e.max_participants) - int(e.current_participants or 0))
        return {
            "id": e.id,
            "event_name": e.event_name,
            "event_type": e.event_type,
            "description": e.description,
            "start_time": e.start_time.isoformat(sep=" ", timespec="minutes") if e.start_time else None,
            "end_time": e.end_time.isoformat(sep=" ", timespec="minutes") if e.end_time else None,
            "location": e.location,
            "max_participants": e.max_participants,
            "current_participants": e.current_participants,
            "remaining": remaining,
            "is_full": bool(e.max_participants is not None and remaining == 0),
            "status": e.status,
        }

    def _reg_dict(self, r: EventRegistration, event: Optional[EventLecture] = None) -> Dict[str, Any]:
        return {
            "id": r.id,
            "event_id": r.event_id,
            "event_name": event.event_name if event else None,
            "user_id": r.user_id,
            "customer_name": r.customer_name,
            "contact_info": mask_contact(r.contact_info),
            "status": r.status,
            "remark": r.remark,
            "create_time": r.create_time.isoformat(sep=" ", timespec="minutes") if r.create_time else None,
        }

    # ---------------- 查询 ----------------
    def list_events(
        self, db: Session, include_ended: bool = False, event_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        q = db.query(EventLecture).filter(EventLecture.status != "cancelled")
        if event_type:
            q = q.filter(EventLecture.event_type == event_type)
        rows = q.order_by(EventLecture.start_time.asc(), EventLecture.id.asc()).all()
        out = []
        now = _naive_now()
        for e in rows:
            if not include_ended:
                ended = e.status == "ended" or (e.end_time and e.end_time < now)
                if ended:
                    continue
            out.append(self._event_dict(e))
        return out

    def get_event(self, db: Session, event_id: int) -> Dict[str, Any]:
        e = db.get(EventLecture, event_id)
        if not e:
            raise AppError("活动不存在", code=4040, http_status=404)
        return self._event_dict(e)

    # ---------------- 候补文件 ----------------
    def _waitlist_path(self) -> Path:
        return Path(self.settings.data_dir) / "waitlist.json"

    def _load_waitlist(self) -> List[Dict[str, Any]]:
        path = self._waitlist_path()
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return data["items"]
            if isinstance(data, list):
                return data
        except Exception:  # noqa: BLE001
            logger.warning("读取 waitlist.json 失败，按空处理")
        return []

    def _save_waitlist(self, items: List[Dict[str, Any]]):
        path = self._waitlist_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"items": items}, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @staticmethod
    def _contact_norm(contact: str) -> str:
        c = (contact or "").strip().lower()
        return re.sub(r"[\s\-()（）]", "", c)

    # ---------------- 报名 ----------------
    def register(
        self,
        db: Session,
        event_id: int,
        customer_name: str,
        contact_info: str,
        user_id: Optional[int] = None,
        remark: Optional[str] = None,
    ) -> Dict[str, Any]:
        name = (customer_name or "").strip()
        if not _NAME_RE.match(name):
            raise AppError("请填写 2-32 位真实姓名（中文或英文）", code=4001)
        contact = phone_or_email(contact_info)
        if not contact:
            raise AppError("请填写有效的手机号（11 位）或邮箱", code=4001)
        event = db.get(EventLecture, event_id)
        if not event:
            raise AppError("活动不存在", code=4040, http_status=404)
        if event.status not in ("upcoming", "ongoing"):
            raise AppError("该活动已结束或已取消，无法报名", code=4091, http_status=409)
        if event.status == "upcoming" and event.start_time and event.start_time < _naive_now():
            raise AppError("该活动已开始或已结束，无法报名", code=4091, http_status=409)

        norm_contact = self._contact_norm(contact)
        # 重复报名校验（user_id 且 contact/name 匹配未取消记录）
        existing_q = db.query(EventRegistration).filter(
            EventRegistration.event_id == event_id,
            EventRegistration.status.in_(["registered", "attended"]),
        )
        existing = existing_q.all()
        for reg in existing:
            same_user = user_id is not None and reg.user_id == user_id
            same_contact = reg.contact_info and self._contact_norm(reg.contact_info) == norm_contact
            if same_user or same_contact:
                raise AppError("您已报名该活动，无需重复报名", code=4090, http_status=409)

        with self._lock:
            # 满额 → 候补
            full = (
                event.max_participants is not None
                and int(event.current_participants or 0) >= int(event.max_participants)
            )
            if full:
                items = self._load_waitlist()
                for idx, it in enumerate(items):
                    if (
                        it.get("event_id") == event_id
                        and self._contact_norm(it.get("contact", "")) == norm_contact
                    ):
                        raise AppError(
                            f"您已在该活动的候补名单中（第 {idx + 1} 位）",
                            code=4090,
                            http_status=409,
                        )
                item = {
                    "id": len(items) + 1,
                    "event_id": event_id,
                    "event_name": event.event_name,
                    "customer_name": name,
                    "contact": contact,
                    "user_id": user_id,
                    "remark": remark,
                    "created_at": now_shanghai().isoformat(timespec="seconds"),
                }
                items.append(item)
                self._save_waitlist(items)
                # 同活动候补位次
                position = sum(1 for it in items if it.get("event_id") == event_id)
                return {
                    "status": "waitlisted",
                    "waitlist_position": position,
                    "registration": None,
                    "event": self._event_dict(event),
                    "message": f"活动名额已满，已为您加入候补（第 {position} 位），有名额释放时将按顺序通知。",
                    "notified": False,
                }

            event.current_participants = int(event.current_participants or 0) + 1
            reg = EventRegistration(
                event_id=event_id,
                user_id=user_id,
                customer_name=name,
                contact_info=contact,
                status="registered",
                remark=remark,
            )
            db.add(reg)
            db.commit()
            db.refresh(reg)
            db.refresh(event)

            notified = False
            if user_id:
                try:
                    res = self.external.notify_send(
                        user_id=user_id,
                        notification_type="event_confirm",
                        title=f"活动报名成功：{event.event_name}",
                        content=(
                            f"您已成功报名「{event.event_name}」，开始时间："
                            f"{event.start_time.isoformat(sep=' ', timespec='minutes') if event.start_time else '待定'}，"
                            f"地点：{event.location or '待定'}。请准时参加。"
                        ),
                        related_type="event_registration",
                        related_id=reg.id,
                    )
                    notified = res.get("send_status") == "sent"
                except Exception as exc:  # noqa: BLE001
                    logger.warning("报名成功通知发送失败：%s", exc)
            elif reg.contact_info:
                # 未登录访客：无系统通知渠道，引导凭手机号/邮箱到场
                notified = False
            return {
                "status": "registered",
                "waitlist_position": None,
                "registration": self._reg_dict(reg, event),
                "event": self._event_dict(event),
                "message": "报名成功！请留意活动开始时间与地点。",
                "notified": notified,
            }

    # ---------------- 取消与递补 ----------------
    def cancel(
        self,
        db: Session,
        registration_id: int,
        user_id: Optional[int] = None,
        contact_info: Optional[str] = None,
    ) -> Dict[str, Any]:
        reg = db.get(EventRegistration, registration_id)
        if not reg:
            raise AppError("报名记录不存在", code=4040, http_status=404)
        if reg.status == "cancelled":
            raise AppError("该报名已取消", code=4090, http_status=409)
        if user_id is not None and reg.user_id != user_id:
            raise AppError("无权取消他人的报名", code=4030, http_status=403)
        if user_id is None and contact_info:
            if self._contact_norm(reg.contact_info or "") != self._contact_norm(contact_info):
                raise AppError("联系方式与报名记录不匹配", code=4030, http_status=403)
        event = db.get(EventLecture, reg.event_id)
        reg.status = "cancelled"
        if event:
            event.current_participants = max(0, int(event.current_participants or 0) - 1)
        db.commit()
        db.refresh(reg)
        if event:
            db.refresh(event)

        promoted = None
        if event:
            promoted = self._promote_waitlist(db, event)
        return {
            "registration": self._reg_dict(reg, event),
            "event": self._event_dict(event) if event else None,
            "promoted": promoted,
            "message": "报名已取消。"
            + (f"已为候补用户 {promoted['customer_name']} 递补。" if promoted else ""),
        }

    def _promote_waitlist(self, db: Session, event: EventLecture) -> Optional[Dict[str, Any]]:
        with self._lock:
            items = self._load_waitlist()
            idx = next(
                (i for i, it in enumerate(items) if it.get("event_id") == event.id),
                None,
            )
            if idx is None:
                return None
            if (
                event.max_participants is not None
                and int(event.current_participants or 0) >= int(event.max_participants)
            ):
                return None
            item = items.pop(idx)
            self._save_waitlist(items)
            reg = EventRegistration(
                event_id=event.id,
                user_id=item.get("user_id"),
                customer_name=item.get("customer_name"),
                contact_info=item.get("contact"),
                status="registered",
                remark="候补递补：" + (item.get("remark") or ""),
            )
            event.current_participants = int(event.current_participants or 0) + 1
            db.add(reg)
            db.commit()
            db.refresh(reg)
            db.refresh(event)
            if reg.user_id:
                try:
                    self.external.notify_send(
                        user_id=reg.user_id,
                        notification_type="event_waitlist_promoted",
                        title=f"候补成功：{event.event_name}",
                        content=f"您已从候补转为正式报名「{event.event_name}」，请准时参加。",
                        related_type="event_registration",
                        related_id=reg.id,
                    )
                except Exception:  # noqa: BLE001
                    pass
            return self._reg_dict(reg, event)

    # ---------------- 我的报名 ----------------
    def my_registrations(
        self,
        db: Session,
        user_id: Optional[int] = None,
        contact_info: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        q = db.query(EventRegistration)
        if user_id is not None:
            rows = q.filter(EventRegistration.user_id == user_id).order_by(EventRegistration.id.desc()).all()
        elif contact_info:
            norm = self._contact_norm(contact_info)
            rows = [
                r
                for r in q.order_by(EventRegistration.id.desc()).all()
                if self._contact_norm(r.contact_info or "") == norm
            ]
        else:
            raise AppError("请提供 user_id 或联系方式", code=4001)
        out = []
        for r in rows:
            e = db.get(EventLecture, r.event_id)
            out.append(self._reg_dict(r, e))
        return out
