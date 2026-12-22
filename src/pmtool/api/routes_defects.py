"""缺陷管理的 HTTP 端点。

层级关系：空间 1:N 项目 1:N 需求（requirement_docs）1:N 缺陷，项目 1:1 看板。
权限：登录成员都可看 / 登记 / 更新缺陷；项目详情与需求文档权限沿用原接口。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import Project, User
from pmtool.services import boards as board_svc
from pmtool.services import defects as defect_svc

router = APIRouter(prefix="/api", tags=["defects"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


class DefectIn(BaseModel):
    requirement_id: str
    title: str
    detail: str | None = None
    severity: str = "P2"
    assignee_id: str | None = None


class DefectUpdateIn(BaseModel):
    requirement_id: str | None = None
    title: str | None = None
    detail: str | None = None
    severity: str | None = None
    status: str | None = None
    assignee_id: str | None = None


def _raise(e: Exception) -> None:
    if isinstance(e, defect_svc.DefectNotFound):
        raise HTTPException(status_code=404, detail=str(e)) from e
    if isinstance(e, defect_svc.DefectError):
        raise HTTPException(status_code=400, detail=str(e)) from e
    raise e


@router.get("/defects")
def api_list_defects(
    session: SessionDep,
    user: UserDep,
    space_id: str | None = None,
    project_id: str | None = None,
    requirement_id: str | None = None,
    status: str | None = None,
    severity: str | None = None,
):
    """缺陷列表：按 空间 / 项目 / 需求 / 状态 / 严重度 过滤。"""
    return defect_svc.list_defects(
        session,
        space_id=space_id,
        project_id=project_id,
        requirement_id=requirement_id,
        status=status,
        severity=severity,
    )


@router.post("/defects", status_code=201)
def api_create_defect(body: DefectIn, session: SessionDep, user: UserDep):
    """登记缺陷（必须挂在一条需求下：需求与缺陷一对多）。"""
    try:
        return defect_svc.create_defect(
            session,
            user,
            requirement_id=body.requirement_id,
            title=body.title,
            detail=body.detail,
            severity=body.severity,
            assignee_id=body.assignee_id,
        )
    except (defect_svc.DefectError,) as e:
        _raise(e)


@router.post("/defects/{defect_id}/update")
def api_update_defect(
    defect_id: str, body: DefectUpdateIn, session: SessionDep, user: UserDep
):
    """更新缺陷的核心字段（未传的字段不动）。"""
    changes = body.model_dump(exclude_unset=True)
    try:
        return defect_svc.update_defect(session, user, defect_id, changes)
    except defect_svc.DefectError as e:
        _raise(e)


@router.get("/projects/{project_id}/board")
def api_project_board(project_id: str, session: SessionDep, user: UserDep):
    """项目的看板（项目与看板一对一：一个项目恰好一块看板）。"""
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"项目不存在: {project_id}")
    return board_svc.board_payload(session, project)
