"""人员管理的 HTTP 端点：建号、改角色/团队、停用启用、改密码、人员列表。

对应 docs/01-solution-v2.md 1.1 的「能改什么」延伸：lead 管人。
之前 users 只有只读接口（给下拉框填 id/name/role），建号只能跑 SQL 脚本。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import User
from pmtool.services import permissions as perm
from pmtool.services import user_admin as admin_svc

router = APIRouter(prefix="/api", tags=["users"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


# ---------------------------------------------------------------------------
# 请求模型
# ---------------------------------------------------------------------------
class CreateUserIn(BaseModel):
    name: str
    username: str
    password: str
    role: str = Field(pattern="^(dev|qa|product|admin)$")
    team: str | None = None
    feishu_open_id: str | None = None


class UpdateUserIn(BaseModel):
    name: str | None = None
    role: str | None = Field(default=None, pattern="^(dev|qa|product|admin)$")
    team: str | None = None
    # None = 不改；"" = 解绑；非空 = 绑定到该 open_id
    feishu_open_id: str | None = None


class ChangePasswordIn(BaseModel):
    new_password: str
    old_password: str | None = None


class SetAdminIn(BaseModel):
    is_admin: bool


def _payload(u: admin_svc.UserResult) -> dict:
    return {
        "id": u.id,
        "name": u.name,
        "username": u.username,
        "role": u.role,
        "team": u.team,
        "active": u.active,
        "is_admin": u.is_admin,
        "feishu_open_id": u.feishu_open_id,
    }


# ---------------------------------------------------------------------------
# 人员列表
# ---------------------------------------------------------------------------
@router.get("/admin/users")
def api_admin_list_users(session: SessionDep, user: UserDep, include_inactive: bool = False):
    """人员列表。

    - 管理员（lead 或 is_admin）：可带 include_inactive=true 看停用的人
    - 其他人：只能看启用的（给下拉框用）—— 非管理员带 include_inactive 也不生效，
      不能靠改 query 参数看停用账号（人员管理是管理员专属）
    """
    can_see_inactive = bool(include_inactive) and perm.is_admin(user)
    rows = admin_svc.list_users(session, include_inactive=can_see_inactive)
    return [_payload(u) for u in rows]


# ---------------------------------------------------------------------------
# 建号
# ---------------------------------------------------------------------------
@router.post("/admin/users", status_code=201)
def api_admin_create_user(body: CreateUserIn, session: SessionDep, user: UserDep):
    """建号。只有 lead。"""
    try:
        res = admin_svc.create_user(
            session,
            user,
            name=body.name,
            role=body.role,
            username=body.username,
            password=body.password,
            team=body.team,
            feishu_open_id=body.feishu_open_id,
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except admin_svc.UserManagementError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _payload(res)


# ---------------------------------------------------------------------------
# 改角色 / 团队 / 姓名
# ---------------------------------------------------------------------------
@router.post("/admin/users/{user_id}/update")
def api_admin_update_user(user_id: str, body: UpdateUserIn, session: SessionDep, user: UserDep):
    """改成员信息。只有 lead。

    用 POST 而不是 PATCH：本项目有一条硬规则，**全局不允许出现 PUT / PATCH**
    （见 tests/test_t3_api_login.py::test_no_generic_update_route），
    改现有行只能走命令。新人觉得这条规则过时了，但它保护的是
    「业绩字段不可通用改」这条业务底线，不该为一个管理界面破例。
    """
    try:
        res = admin_svc.update_user(
            session,
            user,
            user_id,
            name=body.name,
            role=body.role,
            team=body.team,
            feishu_open_id=body.feishu_open_id,
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except admin_svc.UserNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except admin_svc.UserManagementError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _payload(res)


# ---------------------------------------------------------------------------
# 停用 / 启用
# ---------------------------------------------------------------------------
@router.post("/admin/users/{user_id}/deactivate")
def api_admin_deactivate_user(user_id: str, session: SessionDep, user: UserDep):
    """停用成员（同时吊销其全部会话）。只有 lead。"""
    return _toggle_active(session, user, user_id, False)


@router.post("/admin/users/{user_id}/activate")
def api_admin_activate_user(user_id: str, session: SessionDep, user: UserDep):
    """启用成员。只有 lead。"""
    return _toggle_active(session, user, user_id, True)


def _toggle_active(session: Session, actor: User, user_id: str, active: bool) -> dict:
    try:
        res = admin_svc.set_active(session, actor, user_id, active)
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except admin_svc.UserNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except admin_svc.UserManagementError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _payload(res)


# ---------------------------------------------------------------------------
# 设 / 取消管理员（任何角色成员都可以被设为管理员）
# ---------------------------------------------------------------------------
@router.post("/admin/users/{user_id}/admin")
def api_admin_set_admin(
    user_id: str, body: SetAdminIn, session: SessionDep, user: UserDep
):
    """设置或取消管理员。只有管理员能操作；不能取消自己。"""
    try:
        res = admin_svc.set_admin(session, user, user_id, body.is_admin)
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except admin_svc.UserNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except admin_svc.UserManagementError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _payload(res)


# ---------------------------------------------------------------------------
# 改密码
# ---------------------------------------------------------------------------
@router.post("/admin/users/{user_id}/password")
def api_admin_change_password(
    user_id: str, body: ChangePasswordIn, session: SessionDep, user: UserDep
):
    """改密码。

    - 本人：必须给对旧密码
    - lead：可重置别人的密码（无需旧密码）
    """
    try:
        admin_svc.change_password(
            session,
            user,
            user_id,
            new_password=body.new_password,
            old_password=body.old_password,
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except admin_svc.UserNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except admin_svc.UserManagementError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True}
