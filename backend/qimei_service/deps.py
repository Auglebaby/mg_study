"""依赖注入与权限校验（学生数据隔离 + 统一身份接入）。"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from fastapi import Depends, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from config import settings
from db import get_db
from exceptions import ApiError
from models import (
    ApplicationProgress,
    StudentGuardianAuthorization,
    StudentInfo,
    StudentTeamMember,
    SysRole,
    SysUser,
)
from security import decode_token
from utils import now

DEFAULT_GUARDIAN_SCOPES = ["progress", "documents"]


@dataclass
class AuthUser:
    id: int
    username: str
    real_name: str
    user_type: str
    role_code: str
    role_name: str
    department: str | None = None
    contact_info: str | None = None

    @property
    def is_student(self) -> bool:
        return self.user_type == "student"

    @property
    def is_admin(self) -> bool:
        return self.user_type == "admin" or self.role_code == "admin"

    @property
    def is_guardian(self) -> bool:
        """监护人账号：role_code 为 parent/guardian，或非学生非工作人员账号。"""
        return self.role_code in ("parent", "guardian", "guardian_parent") or (
            not self.is_student and not self.is_staff
        )

    @property
    def is_staff(self) -> bool:
        if self.role_code in ("parent", "guardian", "guardian_parent"):
            return False
        return self.user_type in ("employee", "admin") or self.is_admin

    @property
    def is_manager(self) -> bool:
        return self.is_admin or self.role_code in ("admin", "manager", "director", "ceo")

    @property
    def is_teacher(self) -> bool:
        return self.is_staff and self.role_code in (
            "teacher", "team_leader", "counselor", "manager", "director", "admin",
        ) or self.is_admin

    def brief(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "real_name": self.real_name,
            "user_type": self.user_type,
            "role_code": self.role_code,
            "role_name": self.role_name,
            "department": self.department,
        }


def _load_user(db: Session, user_id: int) -> AuthUser:
    user = db.get(SysUser, user_id)
    if user is None:
        raise ApiError("用户不存在", code=4001, http_status=401)
    role = db.get(SysRole, user.role_id) if user.role_id else None
    return AuthUser(
        id=user.id,
        username=user.username,
        real_name=user.real_name,
        user_type=user.user_type,
        role_code=role.role_code if role else "",
        role_name=role.role_name if role else "",
        department=user.department,
        contact_info=getattr(user, "contact_info", None),
    )


def _load_shared_user(request: Request, db: Session) -> AuthUser | None:
    """统一身份上下文：请求头 X-Session-Token -> shared.auth_client.verify_context。"""
    token = (request.headers.get("X-Session-Token") or "").strip()
    if not token or not settings.shared_auth_enabled:
        return None
    backend_dir = str(Path(__file__).resolve().parent.parent)
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    try:
        from shared.auth_client import verify_context
    except Exception:  # pragma: no cover - shared 模块缺失时退回本地登录
        return None
    try:
        ctx = verify_context(token, None, True)
    except Exception as exc:
        status = int(getattr(exc, "status_code", 401) or 401)
        detail = str(getattr(exc, "detail", "统一身份校验未通过"))
        raise ApiError(detail, code=4001, http_status=status) from exc
    identity = (ctx or {}).get("identity") or {}
    uid = identity.get("user_id")
    if uid is None:
        raise ApiError("统一身份缺少用户编号", code=4001, http_status=401)
    try:
        return _load_user(db, int(uid))
    except ApiError:
        role_code = str(identity.get("role_code") or "")
        user_type = str(identity.get("user_type") or ("student" if role_code == "student" else "employee"))
        return AuthUser(
            id=int(uid),
            username=f"shared_{uid}",
            real_name=str(identity.get("real_name") or "用户"),
            user_type=user_type,
            role_code=role_code,
            role_name=role_code,
            department=identity.get("department"),
            contact_info=identity.get("phone"),
        )


def get_current_user(request: Request, db: Session = Depends(get_db)) -> AuthUser:
    auth = request.headers.get("Authorization") or ""
    token = None
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if token:
        payload = decode_token(token)
        try:
            return _load_user(db, int(payload["sub"]))
        except ValueError as exc:
            raise ApiError("登录凭证无效", code=4001, http_status=401) from exc
    shared = _load_shared_user(request, db)
    if shared is not None:
        return shared
    if settings.trust_gateway_headers:
        header_uid = request.headers.get("X-User-Id")
        if header_uid and header_uid.isdigit():
            return _load_user(db, int(header_uid))
    raise ApiError("未登录，请先登录", code=4001, http_status=401)


def require_staff(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    if not user.is_staff:
        raise ApiError("仅工作人员可访问该接口", code=4001, http_status=403)
    return user


def require_teacher(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    if not user.is_teacher:
        raise ApiError("仅班主任/管理老师可访问该接口", code=4001, http_status=403)
    return user


def require_manager(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    if not user.is_manager:
        raise ApiError("仅管理员/经理可访问该接口", code=4001, http_status=403)
    return user


def require_upsell_staff(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    """增值/线索模块：工作人员（含销售/顾问）可访问。"""
    if not user.is_staff:
        raise ApiError("仅工作人员可访问该接口", code=4001, http_status=403)
    return user


def require_staff_or_guardian(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    """工作人员或已授权监护人（监护人可访问的具体学生范围由 can_access_student 校验）。"""
    if not (user.is_staff or user.is_guardian):
        raise ApiError("仅工作人员或监护人可访问该接口", code=4001, http_status=403)
    return user


def require_non_guardian(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    """监护人仅可访问申请进度追踪与文书确认，其它学生信息接口一律拒绝。"""
    if user.is_guardian:
        raise ApiError("监护人账号仅可查看申请进度与文书确认", code=4001, http_status=403)
    return user


def get_student_by_user(db: Session, user_id: int) -> StudentInfo | None:
    return db.scalar(select(StudentInfo).where(StudentInfo.user_id == user_id))


def require_student_user(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    """FastAPI 依赖：仅学生本人可访问（具体学生档案在端点内用 require_own_student 校验）。"""
    if not user.is_student:
        raise ApiError("仅学生本人可访问该接口", code=4001, http_status=403)
    return user


def require_own_student(db: Session, user: AuthUser) -> StudentInfo:
    student = get_student_by_user(db, user.id)
    if student is None:
        raise ApiError("当前账号未关联学生档案", code=4001, http_status=403)
    return student


def get_active_guardian_authorization(
    db: Session, user_id: int, student_id: int
) -> StudentGuardianAuthorization | None:
    """监护人授权：默认无权限，仅当存在生效（active 且未过期）授权时可访问。"""
    return db.scalar(
        select(StudentGuardianAuthorization).where(
            StudentGuardianAuthorization.student_id == student_id,
            StudentGuardianAuthorization.guardian_user_id == user_id,
            StudentGuardianAuthorization.status == "active",
            or_(
                StudentGuardianAuthorization.expires_at.is_(None),
                StudentGuardianAuthorization.expires_at > now(),
            ),
        ).limit(1)
    )


def has_guardian_authorization(db: Session, user_id: int, student_id: int) -> bool:
    return get_active_guardian_authorization(db, user_id, student_id) is not None


def get_guardian_scopes(db: Session, user_id: int, student_id: int) -> list[str]:
    """返回监护人在该学生上的可见范围；旧授权无 visible_scopes 时默认仅进度+文书。"""
    row = get_active_guardian_authorization(db, user_id, student_id)
    if row is None:
        return []
    scopes = row.visible_scopes
    if isinstance(scopes, str):
        try:
            scopes = json.loads(scopes)
        except Exception:
            scopes = None
    if not scopes:
        return list(DEFAULT_GUARDIAN_SCOPES)
    return [str(x) for x in scopes if str(x).strip()]


def can_access_student(db: Session, user: AuthUser, student: StudentInfo) -> bool:
    if user.is_student:
        return False
    if user.is_manager or user.is_admin:
        return True
    if student.class_teacher_id and student.class_teacher_id == user.id:
        return True
    handled = db.scalar(
        select(ApplicationProgress.id).where(
            ApplicationProgress.student_id == student.id,
            ApplicationProgress.handler_id == user.id,
        ).limit(1)
    )
    if handled is not None:
        return True
    if user.is_staff:
        team = db.scalar(
            select(StudentTeamMember.id).where(
                StudentTeamMember.student_id == student.id,
                StudentTeamMember.user_id == user.id,
                StudentTeamMember.status == "active",
            ).limit(1)
        )
        if team is not None:
            return True
    # 监护人：必须单独授权；家长账号（非学生非工作人员）也走此分支
    return has_guardian_authorization(db, user.id, student.id)


def accessible_student_ids(db: Session, user: AuthUser) -> list[int]:
    students = db.scalars(select(StudentInfo).order_by(StudentInfo.id)).all()
    return [s.id for s in students if can_access_student(db, user, s)]


def require_student_access(db: Session, user: AuthUser, student: StudentInfo) -> None:
    if student.user_id == user.id:
        return
    if can_access_student(db, user, student):
        return
    raise ApiError("无权访问该学生数据", code=4001, http_status=403)


def resolve_student(db: Session, user: AuthUser, student_id: int | None = None) -> StudentInfo:
    """学生角色只能访问自己；工作人员可指定 student_id（带权限校验）。"""
    if user.is_student:
        if student_id is not None and student_id != (get_student_by_user(db, user.id) or StudentInfo(id=-1)).id:
            raise ApiError("学生仅可访问本人数据", code=4001, http_status=403)
        return require_own_student(db, user)
    if student_id is None:
        raise ApiError("缺少 student_id", code=4001, http_status=400)
    student = db.get(StudentInfo, student_id)
    if student is None:
        raise ApiError("学生不存在", code=4001, http_status=404)
    require_student_access(db, user, student)
    return student


def require_student_self_or_staff_for_student_id(
    db: Session, user: AuthUser, student_id: int
) -> StudentInfo:
    student = db.get(StudentInfo, student_id)
    if student is None:
        raise ApiError("学生不存在", code=4001, http_status=404)
    require_student_access(db, user, student)
    return student
