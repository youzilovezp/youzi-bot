"""需求的 HTTP 端点：项目下的需求（与需求文档分开，需求可关联一篇需求文档）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import User
from pmtool.services import requirements as req_svc

router = APIRouter(prefix="/api", tags=["requirements"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


class RequirementIn(BaseModel):
    title: str
    doc_id: str | None = None
    status: str = "进行中"


class RequirementUpdateIn(BaseModel):
    title: str | None = None
    doc_id: str | None = None
    status: str | None = None


def _raise(e: Exception) -> None:
    if isinstance(e, req_svc.RequirementNotFound):
        raise HTTPException(status_code=404, detail=str(e)) from e
    if isinstance(e, req_svc.RequirementError):
        raise HTTPException(status_code=400, detail=str(e)) from e
    raise e


@router.get("/projects/{project_id}/requirements")
def api_list_requirements(project_id: str, session: SessionDep, user: UserDep):
    """项目下的需求列表（带关联需求文档与任务/缺陷数）。"""
    return req_svc.list_requirements(session, project_id)


@router.post("/projects/{project_id}/requirements", status_code=201)
def api_create_requirement(
    project_id: str, body: RequirementIn, session: SessionDep, user: UserDep
):
    """登记一条需求（需求名必填，需求文档可选）。"""
    try:
        return req_svc.create_requirement(
            session,
            user,
            project_id=project_id,
            title=body.title,
            doc_id=body.doc_id,
            status=body.status,
        )
    except req_svc.RequirementError as e:
        _raise(e)


@router.post("/requirements/{requirement_id}/update")
def api_update_requirement(
    requirement_id: str, body: RequirementUpdateIn, session: SessionDep, user: UserDep
):
    """更新需求名称 / 关联的需求文档 / 状态。"""
    try:
        return req_svc.update_requirement(
            session, user, requirement_id, body.model_dump(exclude_unset=True)
        )
    except req_svc.RequirementError as e:
        _raise(e)
