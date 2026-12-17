from typing import Annotated

from fastapi import APIRouter, Depends, Header

from app.core.auth import current_user, profile
from app.core.db import get_db
from app.repositories.accounts import session_user
from app.schemas.auth import Login, Phone, Switch, Verify
from app.services import auth

router = APIRouter(tags=["登录与身份"])


@router.post("/auth/sms/send")
def sms(data: Phone, db: Annotated[object, Depends(get_db, scope="function")]):
    return auth.send_sms(db, data.phone)


@router.post("/auth/login")
def login(data: Login, db: Annotated[object, Depends(get_db, scope="function")]):
    return auth.login(db, data)


@router.post("/demo/switch-role")
def switch(data: Switch, db: Annotated[object, Depends(get_db, scope="function")]):
    return auth.switch(db, data.role_code)


@router.get("/auth/me")
def me(user: Annotated[dict, Depends(current_user)]):
    return user


@router.post("/internal/dify/verify-session")
def verify(
    data: Verify,
    db: Annotated[object, Depends(get_db, scope="function")],
    x_session_token: str = Header(default=""),
):
    user = session_user(db, data.session_token or x_session_token)
    return (
        {"valid": True, **profile(user)}
        if user
        else {"valid": False, "visible_menus": []}
    )
