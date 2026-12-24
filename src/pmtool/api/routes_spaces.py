"""空间的 HTTP 端点：空间管理页（复刻板栗看板「我的团队」）与看板设置。

门禁（服务层再判一次，不只靠前端隐藏菜单）：
- 空间列表：产品（只读可见）与管理员
- 建 / 改名 / 删 / 成员增删 / 看板归属：仅管理员
  （role='admin' 或 users.is_admin —— 任何角色成员都可以被设为管理员）
- 看板负责人：管理员，或这个看板所属空间的创建者（「负责人由空间创建者关联」）
- 看板状态：负责人本人、空间创建者、管理员
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import User
from pmtool.services import permissions as perm
from pmtool.services import spaces as space_svc

router = APIRouter(prefix="/api", tags=["spaces"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


class SpaceIn(BaseModel):
    name: str


class SpaceMemberIn(BaseModel):
    user_id: str


class ProjectSpaceIn(BaseModel):
    space_id: str | None = None


class BoardOwnerIn(BaseModel):
    pm_id: str | None = None


class BoardStatusIn(BaseModel):
    status: str


def _raise(e: Exception) -> None:
    if isinstance(e, perm.PermissionDenied):
        raise HTTPException(status_code=403, detail=str(e)) from e
    if isinstance(e, space_svc.SpaceNotFound):
        raise HTTPException(status_code=404, detail=str(e)) from e
    if isinstance(e, space_svc.SpaceError):
        raise HTTPException(status_code=400, detail=str(e)) from e
    raise e


# ---------------------------------------------------------------------------
# 空间
# ---------------------------------------------------------------------------
@router.get("/spaces")
def api_list_spaces(session: SessionDep, user: UserDep):
    """空间管理页：所有空间 + 成员 + 里面的看板。仅管理员。"""
    try:
        return space_svc.list_spaces(session, user)
    except (perm.PermissionDenied, space_svc.SpaceError) as e:
        _raise(e)


@router.get("/spaces/mine")
def api_my_spaces(session: SessionDep, user: UserDep):
    """我自己所属的空间（含里面的看板）：看板页「空间」筛选的选项来源。

    不走管理员门禁 —— 它只回答「我在哪些空间里」，不列别人的成员与权限位。
    空间管理页（GET /api/spaces）仍然是管理员专属。
    """
    return space_svc.my_spaces(session, user)


@router.post("/spaces", status_code=201)
def api_create_space(body: SpaceIn, session: SessionDep, user: UserDep):
    try:
        return space_svc.create_space(session, user, body.name)
    except (perm.PermissionDenied, space_svc.SpaceError) as e:
        _raise(e)


@router.post("/spaces/{space_id}/update")
def api_rename_space(
    space_id: str, body: SpaceIn, session: SessionDep, user: UserDep
):
    try:
        return space_svc.rename_space(session, user, space_id, body.name)
    except (perm.PermissionDenied, space_svc.SpaceError) as e:
        _raise(e)


@router.post("/spaces/{space_id}/delete")
def api_delete_space(space_id: str, session: SessionDep, user: UserDep):
    try:
        space_svc.delete_space(session, user, space_id)
    except (perm.PermissionDenied, space_svc.SpaceError) as e:
        _raise(e)
    return {"ok": True}


@router.post("/spaces/{space_id}/members", status_code=201)
def api_add_space_member(
    space_id: str, body: SpaceMemberIn, session: SessionDep, user: UserDep
):
    try:
        return space_svc.add_member(session, user, space_id, body.user_id)
    except (perm.PermissionDenied, space_svc.SpaceError) as e:
        _raise(e)


@router.post("/spaces/{space_id}/members/{user_id}/remove")
def api_remove_space_member(
    space_id: str, user_id: str, session: SessionDep, user: UserDep
):
    try:
        return space_svc.remove_member(session, user, space_id, user_id)
    except (perm.PermissionDenied, space_svc.SpaceError) as e:
        _raise(e)


# ---------------------------------------------------------------------------
# 看板设置（概览页）
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/space")
def api_set_project_space(
    project_id: str, body: ProjectSpaceIn, session: SessionDep, user: UserDep
):
    """把看板挪进 / 挪出空间。仅管理员。"""
    try:
        return space_svc.set_project_space(session, user, project_id, body.space_id)
    except (perm.PermissionDenied, space_svc.SpaceError) as e:
        _raise(e)


@router.post("/projects/{project_id}/owner")
def api_set_board_owner(
    project_id: str, body: BoardOwnerIn, session: SessionDep, user: UserDep
):
    """关联看板负责人（由空间创建者或管理员做）。"""
    try:
        return space_svc.set_board_owner(session, user, project_id, body.pm_id)
    except (perm.PermissionDenied, space_svc.SpaceError) as e:
        _raise(e)


@router.post("/projects/{project_id}/board-status")
def api_set_board_status(
    project_id: str, body: BoardStatusIn, session: SessionDep, user: UserDep
):
    """看板状态：暂无状态 / 正常进度 / 存在风险 / 偏离进度。"""
    try:
        return space_svc.set_board_status(session, user, project_id, body.status)
    except (perm.PermissionDenied, space_svc.SpaceError) as e:
        _raise(e)
