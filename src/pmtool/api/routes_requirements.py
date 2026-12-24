"""需求的 HTTP 端点：需求与它的需求文档 1:1（文档在需求内直接维护，不再单独建文档池）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import User
from pmtool.services import ledger as ledger_svc
from pmtool.services import permissions as perm
from pmtool.services import requirements as req_svc

router = APIRouter(prefix="/api", tags=["requirements"])

SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


class RequirementIn(BaseModel):
    title: str
    doc_url: str | None = None
    doc_version: str | None = None
    doc_id: str | None = None  # 兼容旧调用；已绑定给其它需求的文档会被拒（1:1）
    status: str = "进行中"
    # 卡片自己的字段（需求自带的那张卡片）
    assignee_id: str | None = None
    severity: str = "P2"
    source: str = "日常"
    detail: str | None = None


class RequirementUpdateIn(BaseModel):
    title: str | None = None
    doc_url: str | None = None
    doc_version: str | None = None
    status: str | None = None


def _raise(e: Exception) -> None:
    if isinstance(e, req_svc.RequirementNotFound):
        raise HTTPException(status_code=404, detail=str(e)) from e
    if isinstance(e, req_svc.RequirementError):
        raise HTTPException(status_code=400, detail=str(e)) from e
    if isinstance(e, perm.PermissionDenied):
        raise HTTPException(status_code=403, detail=str(e)) from e
    raise e


@router.get("/projects/{project_id}/requirements")
def api_list_requirements(project_id: str, session: SessionDep, user: UserDep):
    """项目下的需求列表（每行自带它的需求文档字段与任务/缺陷数）。"""
    return req_svc.list_requirements(session, project_id)


@router.post("/projects/{project_id}/requirements", status_code=201)
def api_create_requirement(
    project_id: str, body: RequirementIn, session: SessionDep, user: UserDep
):
    """建需求（可同时直接填它的需求文档链接与版本号）。

    需求自带它的那张卡片（需求 : 卡片 = 1 : 1），建完就能在看板上看到它。
    """
    try:
        return req_svc.create_requirement(
            session,
            user,
            project_id=project_id,
            title=body.title,
            doc_url=body.doc_url,
            doc_version=body.doc_version,
            doc_id=body.doc_id,
            status=body.status,
            assignee_id=body.assignee_id,
            severity=body.severity,
            source=body.source,
            detail=body.detail,
        )
    except (req_svc.RequirementError, perm.PermissionDenied) as e:
        _raise(e)


@router.post("/requirements/{requirement_id}/card")
def api_ensure_requirement_card(
    requirement_id: str, session: SessionDep, user: UserDep
):
    """给一条还没有卡片的需求补上卡片（存量需求用；新需求建的时候已经自带）。"""
    try:
        return req_svc.ensure_requirement_card(session, user, requirement_id)
    except (req_svc.RequirementError, perm.PermissionDenied) as e:
        _raise(e)


@router.post("/projects/{project_id}/requirements/upload", status_code=201)
async def api_create_requirement_with_file(
    project_id: str,
    session: SessionDep,
    user: UserDep,
    title: str = Form(...),
    doc_version: str | None = Form(None),
    file: UploadFile = File(...),
):
    """建需求并上传它专属的需求文档文件（1:1）。"""
    content = await file.read()
    try:
        r = req_svc.create_requirement(
            session, user, project_id=project_id, title=title
        )
        rid = r["id"]
        req_svc.update_requirement_file(
            session,
            user,
            rid,
            file_name=file.filename or "",
            content_type=file.content_type,
            content=content,
            doc_version=doc_version,
        )
    except (req_svc.RequirementError, perm.PermissionDenied, ledger_svc.LedgerError) as e:
        _raise(e)
    return next(x for x in req_svc.list_requirements(session, project_id) if x["id"] == rid)


@router.post("/requirements/{requirement_id}/update")
def api_update_requirement(
    requirement_id: str, body: RequirementUpdateIn, session: SessionDep, user: UserDep
):
    """更新需求名称 / 它的需求文档链接与版本 / 状态（传空 doc_url 表示清空文档）。"""
    try:
        return req_svc.update_requirement(
            session, user, requirement_id, body.model_dump(exclude_unset=True)
        )
    except (req_svc.RequirementError, perm.PermissionDenied) as e:
        _raise(e)


@router.post("/requirements/{requirement_id}/upload")
async def api_upload_requirement_doc(
    requirement_id: str,
    session: SessionDep,
    user: UserDep,
    doc_version: str | None = Form(None),
    file: UploadFile = File(...),
):
    """给已有需求上传（或替换）它专属的需求文档文件。"""
    content = await file.read()
    try:
        return req_svc.update_requirement_file(
            session,
            user,
            requirement_id,
            file_name=file.filename or "",
            content_type=file.content_type,
            content=content,
            doc_version=doc_version,
        )
    except (req_svc.RequirementError, perm.PermissionDenied, ledger_svc.LedgerError) as e:
        _raise(e)


@router.post("/requirements/{requirement_id}/delete")
def api_delete_requirement(
    requirement_id: str, session: SessionDep, user: UserDep
):
    """删除需求（它专属的需求文档一并删除；旗下任务卡片保留并解除需求挂接）。"""
    try:
        req_svc.delete_requirement(session, user, requirement_id)
    except (req_svc.RequirementError, perm.PermissionDenied) as e:
        _raise(e)
    return {"deleted": True, "id": requirement_id}
