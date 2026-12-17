import secrets

from fastapi import HTTPException

from app.core.auth import profile
from app.core.config import settings
from app.core.security import matches
from app.repositories import accounts

ACCOUNTS = {
    "student": "stu_zhangmingyu",
    "team_leader": "teacher_lin",
    "manager": "manager_zhang",
    "admin": "admin",
}


def issue(db, user, channel):
    result = profile(user)
    token = secrets.token_urlsafe(32)
    accounts.save_session(db, token, user, channel)
    return {**result, "session_token": token}


def switch(db, role):
    if not settings.demo_enabled:
        raise HTTPException(403, "未启用演示登录")
    user = accounts.find_account(db, username=ACCOUNTS[role])
    if not user or user["role_code"] != role:
        raise HTTPException(404, "演示账号未初始化")
    return issue(db, user, "demo_switch")


def send_sms(db, phone):
    if not (settings.demo_enabled and settings.sms_test_code):
        raise HTTPException(503, "未启用模拟验证码，请使用账号密码")
    if accounts.find_account(db, phone=phone):
        accounts.save_code(db, phone, settings.sms_test_code)
    return {
        "message": f"如已注册，验证码已模拟发送到 {phone[:3]}****{phone[-4:]}，5 分钟内有效"
    }


def login(db, data):
    user = accounts.find_account(db, phone=data.phone, username=data.username)
    if data.phone:
        valid = settings.demo_enabled and accounts.consume_code(
            db, data.phone, data.code
        )
    else:
        valid = user and matches(data.password, user["password_hash"])
    if not user or not valid:
        raise HTTPException(401, "账号、密码或验证码无效")
    return issue(db, user, data.login_channel)
