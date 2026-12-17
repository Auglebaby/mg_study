from typing import Annotated

from fastapi import Depends, Header, HTTPException

from app.core.db import get_db
from app.repositories.accounts import session_user
from app.repositories.clean import clean

MENUS = {
    "student": ["leave", "feedback", "scores", "assistant"],
    "team_leader": ["enterprise", "assistant"],
    "manager": ["enterprise", "assistant"],
    "employee": ["feedback_follow", "assistant"],
    "admin": ["enterprise", "integration", "assistant"],
}


def profile(user):
    if not user or user["role_code"] not in MENUS:
        raise HTTPException(401, "登录已失效，请重新登录")
    return {**clean(user), "visible_menus": MENUS[user["role_code"]]}


def current_user(
    db: Annotated[object, Depends(get_db, scope="function")],
    x_session_token: str = Header(default=""),
):
    return profile(session_user(db, x_session_token))


def require(user, *roles):
    if user["role_code"] not in roles:
        raise HTTPException(403, "当前身份没有此操作权限")


def admin(user: Annotated[dict, Depends(current_user)]):
    require(user, "admin")
    return user
