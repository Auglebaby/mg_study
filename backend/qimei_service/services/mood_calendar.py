"""手动打卡不进入提示词、风险判断、报告或通知。"""
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from exceptions import ApiError
from models import StudentMoodCheckin as Checkin
from services import care_preferences
from services.schedule import local
from utils import now

MOODS = ("happy", "good", "calm", "low", "upset")
REASONS = ("study", "sleep", "friends", "family", "life", "other")


def _clock(db, sid):
    zone = care_preferences.read(db, sid)["timezone"]
    return zone, local(now(), zone).date()


def _item(record):
    return {"date": record.record_date.isoformat(), "mood": record.mood, "reason": record.reason}


def read_month(db, sid, month):
    zone, today = _clock(db, sid)
    if month is None:
        month = today.isoformat()[:7]
    if not re.fullmatch(r"20[0-9]{2}-(?:0[1-9]|1[0-2])", month):
        raise ApiError("请选择有效月份", http_status=400)
    start = date.fromisoformat(month + "-01")
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    rows = db.scalars(select(Checkin).where(
        Checkin.student_id == sid, Checkin.record_date >= start, Checkin.record_date < end,
    ).order_by(Checkin.record_date))
    return {"today": today.isoformat(), "timezone": zone, "month": month,
            "items": [_item(record) for record in rows]}


def save_today(db, sid, body):
    if (set(body) - {"date", "mood", "reason"} or body.get("mood") not in MOODS
            or (body.get("reason") is not None and body["reason"] not in REASONS)):
        raise ApiError("请选择心情和有效的原因标签", http_status=400)
    _, today = _clock(db, sid)
    if body.get("date") != today.isoformat():
        raise ApiError("当地日期已变化，请刷新后再记录", http_status=409)
    # 只修改当天，复合主键也防止两个标签页同时首次打卡产生重复。
    row = db.scalar(select(Checkin).where(
        Checkin.student_id == sid, Checkin.record_date == today).with_for_update())
    if row is None:
        row = Checkin(student_id=sid, record_date=today)
        db.add(row)
    row.mood, row.reason = body["mood"], body.get("reason")
    result = _item(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError("打卡记录有变化，请刷新后核对", http_status=409) from None
    return result
