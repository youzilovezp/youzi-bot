"""项目台账的 HTTP 端点：建项目、指派研发、里程碑、需求文档、进展流水、阻塞项。

对应 docs/01-solution-v2.md 1.1 的「能改什么」（角色已按 2026-12-24 改成
研发 / 测试 / 产品 / 管理员，没有「负责人」这个角色）：
    管理员：admin / project / requirement_doc / milestone / dev_assignment
    项目级成员：可以在自己参与的项目里维护台账（权限随项目走）

与 routes.py 的分工：
    routes.py  → 验收打回命令（业绩字段，走状态机）
    routes_ledger.py → 台账维护（非业绩字段；**不碰** responsibility /
                       rejected_at / verified_at，也不写 project.status）

项目状态以「看板状态」（projects.board_status，负责人维护）为准。
"""

from __future__ import annotations

from datetime import date, datetime
from urllib.parse import quote
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session
from pmtool.models import (
    Blocker,
    DevAssignment,
    Milestone,
    ProgressEntry,
    Project,
    RequirementDoc,
    User,
)
from pmtool.services import ledger as ledger_svc
from pmtool.services import permissions as perm
from pmtool.services import progress as progress_svc
from pmtool.services import project_health as health_svc
from pmtool.services import project_members as pm_svc
from pmtool.services import spaces as space_svc

router = APIRouter(prefix="/api", tags=["ledger"])

# 与 routes.py 一致：scope="function" 保证 commit 在响应发出前完成
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


# ---------------------------------------------------------------------------
# 请求模型
# ---------------------------------------------------------------------------
class CreateProjectIn(BaseModel):
    name: str
    description: str | None = None
    pm_id: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    space_id: str | None = None


class AssignDevIn(BaseModel):
    dev_id: str
    role: str = "主责"
    assigned_at: datetime | None = None


class ProjectMemberIn(BaseModel):
    user_id: str
    role: str | None = None


class ProjectMemberRoleIn(BaseModel):
    role: str = Field(pattern="^(dev|qa|product|admin)$")


class MilestoneIn(BaseModel):
    name: str
    planned_at: date | None = None


class RequirementDocIn(BaseModel):
    title: str
    url: str
    version: str | None = None
    owner_id: str | None = None
    # 可选：纯文本正文快照（在线预览 / 版本 diff 用）
    content: str | None = None


class DocVersionIn(BaseModel):
    version: str | None = None
    title: str | None = None
    url: str | None = None
    content: str | None = None
    note: str | None = None


class ProgressEntryIn(BaseModel):
    body: str = Field(min_length=1)


class BlockerIn(BaseModel):
    title: str
    level: str = "中"
    owner_id: str | None = None


# ---------------------------------------------------------------------------
# 项目：建 / 列表 / 概览
# ---------------------------------------------------------------------------
@router.post("/projects", status_code=201)
def api_create_project(body: CreateProjectIn, session: SessionDep, user: UserDep):
    """建项目（PM / lead）。阶段是派生值，这里不写。"""
    try:
        res = ledger_svc.create_project(
            session,
            user,
            body.name,
            description=body.description,
            pm_id=body.pm_id,
            start_date=body.start_date,
            end_date=body.end_date,
            space_id=body.space_id,
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"id": res.id, "name": res.name, "pm_id": res.pm_id}


@router.get("/projects/{project_id}/overview")
def api_project_overview(project_id: str, session: SessionDep, user: UserDep):
    """项目概览 Tab：阶段（派生）、里程碑、阻塞项、健康度信号。

    健康度信号按 docs/06 §3.1 做成可排序的数值列（不是颜色块）：
      - 未关 P0-P1 数
      - 逾期里程碑数
      - 停留天数（距最近一次轮次 / 进展更新）
    """
    proj = session.get(Project, project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail=f"项目不存在: {project_id}")

    ms_rows = (
        session.query(Milestone)
        .filter(Milestone.project_id == project_id)
        .order_by(Milestone.planned_at, Milestone.name)
        .all()
    )
    blk_rows = (
        session.query(Blocker)
        .filter(Blocker.project_id == project_id)
        .order_by(Blocker.raised_at)
        .all()
    )
    asg_rows = (
        session.query(DevAssignment)
        .filter(DevAssignment.project_id == project_id)
        .order_by(DevAssignment.assigned_at)
        .all()
    )

    health = health_svc.health_signals(session, proj)

    def _uname(uid: str | None) -> str | None:
        if not uid:
            return None
        u = session.get(User, uid)
        return u.name if u else None

    board = space_svc.board_info(session, user, proj)
    from pmtool.services import boards as board_svc

    board_row = board_svc.board_for_project(session, proj)
    return {
        "project": {
            "id": proj.id,
            "name": proj.name,
            "description": proj.description,
            "pm_id": proj.pm_id,
            "pm_name": _uname(proj.pm_id),
            "start_date": proj.start_date.isoformat() if proj.start_date else None,
            "end_date": proj.end_date.isoformat() if proj.end_date else None,
            # 看板概览的「创建于」行：列表接口不返回它，概览自己带上
            "created_at": proj.created_at.isoformat() if proj.created_at else None,
            # 三对一对一：项目 ↔ 看板 ↔ 表格 各有唯一 id
            "board_id": board_row.id,
            "table_id": board_row.table_id,
            # 看板归属空间与状态（板栗看板概览的两栏设置项）
            "space_id": board.space_id,
            "space_name": board.space_name,
            "board_status": board.board_status,
        },
        # 「所属空间」那一行的附加信息：创建者是谁（负责人由他关联）
        "space": {
            "id": board.space_id,
            "name": board.space_name,
            "created_by": board.space_created_by,
            "creator_name": board.space_creator_name,
        },
        # 概览页按人给的按钮开关（前端只据此决定能不能点，后端仍会再判一次）
        "permissions": {
            "can_set_owner": board.can_set_owner,
            "can_set_status": board.can_set_status,
            "can_maintain": (
                perm.is_admin(user)
                or bool(proj.pm_id and proj.pm_id == user.id)
            ),
        },
        # 看板动态：项目与它下面工单的审计记录（最新的在前）
        "activity": space_svc.project_activity(session, project_id),
        # 阶段永远派生（docs/01 3.1），不落库、不能手工改
        "milestones": [
            {
                "id": m.id,
                "name": m.name,
                "status": m.status,
                "planned_at": m.planned_at.isoformat() if m.planned_at else None,
                "actual_at": m.actual_at.isoformat() if m.actual_at else None,
            }
            for m in ms_rows
        ],
        "blockers": [
            {
                "id": b.id,
                "title": b.title,
                "level": b.level,
                "owner_id": b.owner_id,
                "owner_name": _uname(b.owner_id),
                "raised_at": b.raised_at.isoformat() if b.raised_at else None,
                "cleared_at": b.cleared_at.isoformat() if b.cleared_at else None,
            }
            for b in blk_rows
        ],
        "assignments": [
            {
                "id": a.id,
                "dev_id": a.dev_id,
                "dev_name": _uname(a.dev_id),
                "role": a.role,
                "assigned_at": a.assigned_at.isoformat() if a.assigned_at else None,
                "ended_at": a.ended_at.isoformat() if a.ended_at else None,
                "in_hand": a.ended_at is None,
                # 「提交验收」能不能点，由后端算。
                # 为什么不让前端自己判：前端的 canSubmit 曾经只看**全局** role，
                # 而后端按**项目级**角色判（权限随项目走）——两边规则不一样，
                # 前端就会给一个点了必定 403 的按钮。
                # 规则只有一份，在后端；前端只照着显示。
                "can_submit": perm.can_submit_acceptance(session, user, a, proj),
            }
            for a in asg_rows
        ],
        "health": {
            "open_high_severity": health["open_high_severity"],
            "overdue_milestones": health["overdue_milestones"],
            "stay_days": health["stay_days"],
            "caliber_version": health["caliber_version"],
        },
    }


# ---------------------------------------------------------------------------
# 指派研发
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/assignments", status_code=201)
def api_assign_dev(
    project_id: str, body: AssignDevIn, session: SessionDep, user: UserDep
):
    """指派研发（管理员）。"""
    try:
        res = ledger_svc.assign_dev(
            session,
            user,
            project_id,
            body.dev_id,
            role=body.role,
            assigned_at=body.assigned_at,
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "id": res.id,
        "project_id": res.project_id,
        "dev_id": res.dev_id,
        "role": res.role,
    }


@router.post("/assignments/{assignment_id}/end")
def api_end_assignment(
    assignment_id: str, session: SessionDep, user: UserDep
):
    """结束接手记录（转手第一步；之后新建记录，归属就归新人）。"""
    try:
        res = ledger_svc.end_assignment(session, user, assignment_id)
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"id": res.id, "project_id": res.project_id, "dev_id": res.dev_id}


# ---------------------------------------------------------------------------
# 项目级成员（权限随项目走）
# ---------------------------------------------------------------------------
@router.get("/project-members/{project_id}")
def api_list_project_members(
    project_id: str, session: SessionDep, user: UserDep
):
    """项目成员列表：谁在这个项目里、是什么角色。

    项目成员与管理员都能看 —— 成员有权知道自己在项目里的身份，
    这是「权限随项目走」的前提。
    """
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    return pm_svc.list_members(session, project_id)


@router.post("/project-members/{project_id}", status_code=201)
def api_add_project_member(
    project_id: str, body: ProjectMemberIn, session: SessionDep, user: UserDep
):
    """把某人加进项目（可指定项目内角色）。仅管理员。"""
    if not perm.is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员能改项目成员")
    try:
        m = pm_svc.ensure_member(session, project_id, body.user_id, body.role)
    except pm_svc.ProjectMemberError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "id": m.id,
        "project_id": m.project_id,
        "user_id": m.user_id,
        "role": m.role,
    }


# 改角色用 POST 而不是 PUT：全站不允许出现 PUT / PATCH
# （改现有行只能走命令接口，tests/test_t3_api_login.py 有测试锁死这条）。
@router.post("/project-members/{project_id}/{user_id}/role")
def api_set_project_member_role(
    project_id: str,
    user_id: str,
    body: ProjectMemberRoleIn,
    session: SessionDep,
    user: UserDep,
):
    """改某人在项目里的角色。仅管理员。"""
    if not perm.is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员能改项目成员")
    try:
        res = pm_svc.set_member_role(session, user, project_id, user_id, body.role)
    except pm_svc.ProjectMemberError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "id": res.id,
        "project_id": res.project_id,
        "user_id": res.user_id,
        "role": res.role,
    }


@router.delete("/project-members/{project_id}/{user_id}")
def api_remove_project_member(
    project_id: str, user_id: str, session: SessionDep, user: UserDep
):
    """把人移出项目。仅管理员。"""
    if not perm.is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员能改项目成员")
    try:
        pm_svc.remove_member(session, user, project_id, user_id)
    except pm_svc.ProjectMemberError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "project_id": project_id, "user_id": user_id}


# ---------------------------------------------------------------------------
# 里程碑 / 需求文档 / 进展流水 / 阻塞项
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/milestones", status_code=201)
def api_add_milestone(
    project_id: str, body: MilestoneIn, session: SessionDep, user: UserDep
):
    try:
        ms = ledger_svc.add_milestone(
            session, user, project_id, body.name, planned_at=body.planned_at
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"id": ms.id, "name": ms.name, "status": ms.status}


@router.get("/projects/{project_id}/docs")
def api_project_docs(project_id: str, session: SessionDep, user: UserDep):
    """需求文档索引（正文在外部系统，这里只存 url + version）。"""
    rows = (
        session.query(RequirementDoc)
        .filter(RequirementDoc.project_id == project_id)
        .order_by(RequirementDoc.updated_at.desc())
        .all()
    )

    def _uname(uid: str | None) -> str | None:
        if not uid:
            return None
        u = session.get(User, uid)
        return u.name if u else None

    return [
        {
            "id": d.id,
            "title": d.title,
            "url": d.url,
            "version": d.version,
            "owner_id": d.owner_id,
            "owner_name": _uname(d.owner_id),
            # 上传的文档：file_name 非空（这时 url 指向下载端点）
            "file_name": d.file_name,
            "file_size": d.file_size,
            "updated_at": d.updated_at.isoformat() if d.updated_at else None,
        }
        for d in rows
    ]


@router.post("/projects/{project_id}/docs", status_code=201)
def api_add_doc(
    project_id: str, body: RequirementDocIn, session: SessionDep, user: UserDep
):
    try:
        doc = ledger_svc.add_requirement_doc(
            session,
            user,
            project_id,
            body.title,
            body.url,
            version=body.version,
            owner_id=body.owner_id,
            content=body.content,
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"id": doc.id, "title": doc.title, "version": doc.version}


@router.post("/projects/{project_id}/docs/upload", status_code=201)
async def api_upload_doc(
    project_id: str,
    session: SessionDep,
    user: UserDep,
    title: str = Form(...),
    version: str | None = Form(None),
    file: UploadFile = File(...),
):
    """上传一份需求文档文件（另一种是贴链接，走 POST /projects/{id}/docs）。"""
    content = await file.read()
    try:
        doc = ledger_svc.add_requirement_doc_file(
            session,
            user,
            project_id,
            title,
            file.filename or "",
            file.content_type,
            content,
            version=(version or None),
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "id": doc.id,
        "title": doc.title,
        "version": doc.version,
        "file_name": doc.file_name,
        "file_size": doc.file_size,
        "url": doc.url,
    }


@router.get("/projects/{project_id}/docs/{doc_id}/file")
def api_doc_file(project_id: str, doc_id: str, session: SessionDep, user: UserDep):
    """下载上传的需求文档文件（贴链接的文档没有这个端点，会 404）。"""
    doc = session.get(RequirementDoc, doc_id)
    if not doc or doc.project_id != project_id or doc.file_content is None:
        raise HTTPException(status_code=404, detail="这份文档没有上传文件")
    # 文件名可能带中文/空格：走 RFC 5987 的 filename*，同时保留 ASCII 兜底
    quoted = quote(doc.file_name or "doc")
    headers = {
        "Content-Disposition": (
            f"attachment; filename=\"file\"; filename*=UTF-8''{quoted}"
        )
    }
    return Response(
        content=doc.file_content,
        media_type=doc.file_content_type or "application/octet-stream",
        headers=headers,
    )


# ---------------------------------------------------------------------------
# 需求文档版本历史 / 在线预览 / 版本 diff（docs/README 需求 1 缺口补齐）
# ---------------------------------------------------------------------------
def _doc_version_payload(session: Session, v) -> dict:
    uname = None
    if v.created_by:
        u = session.get(User, v.created_by)
        uname = u.name if u else None
    return {
        "id": v.id,
        "version": v.version,
        "title": v.title,
        "url": v.url,
        "note": v.note,
        "created_by": v.created_by,
        "created_by_name": uname,
        "created_at": v.created_at.isoformat() if v.created_at else None,
        "has_content": bool(v.content),
    }


@router.get("/projects/{project_id}/docs/{doc_id}/versions")
def api_doc_versions(
    project_id: str, doc_id: str, session: SessionDep, user: UserDep
):
    """需求文档的版本快照列表（新的在前）。"""
    from pmtool.services import doc_versions as dv_svc

    try:
        doc = dv_svc.get_doc_for_project(session, project_id, doc_id)
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    rows = dv_svc.list_versions(session, doc.id)
    return [_doc_version_payload(session, v) for v in rows]


@router.get("/projects/{project_id}/docs/{doc_id}/versions/{version_id}")
def api_doc_version_detail(
    project_id: str, doc_id: str, version_id: str, session: SessionDep, user: UserDep
):
    """单个版本快照的详情（含正文快照，供在线预览）。"""
    from pmtool.services import doc_versions as dv_svc

    try:
        doc = dv_svc.get_doc_for_project(session, project_id, doc_id)
        v = dv_svc.get_version(session, doc.id, version_id)
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return {**_doc_version_payload(session, v), "content": v.content}


@router.post("/projects/{project_id}/docs/{doc_id}/versions", status_code=201)
def api_add_doc_version(
    project_id: str,
    doc_id: str,
    body: DocVersionIn,
    session: SessionDep,
    user: UserDep,
):
    """登记需求文档新版本：追加版本快照 + 更新文档当前字段（仅 PM / lead）。"""
    from pmtool.services import doc_versions as dv_svc

    try:
        v = dv_svc.add_version(
            session,
            user,
            project_id,
            doc_id,
            version=body.version,
            title=body.title,
            url=body.url,
            content=body.content,
            note=body.note,
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _doc_version_payload(session, v)


@router.get("/projects/{project_id}/docs/{doc_id}/diff")
def api_doc_version_diff(
    project_id: str,
    doc_id: str,
    from_id: str,
    to_id: str,
    session: SessionDep,
    user: UserDep,
):
    """对比两个版本快照：字段级 + 正文按行 diff。"""
    from pmtool.services import doc_versions as dv_svc

    try:
        doc = dv_svc.get_doc_for_project(session, project_id, doc_id)
        a = dv_svc.get_version(session, doc.id, from_id)
        b = dv_svc.get_version(session, doc.id, to_id)
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    diff = dv_svc.diff_versions(a, b)
    return {
        "from": {"id": a.id, "version": a.version},
        "to": {"id": b.id, "version": b.version},
        "fields": diff["fields"],
        "content": diff["content"],
    }


@router.get("/projects/{project_id}/progress")
def api_project_progress(project_id: str, session: SessionDep, user: UserDep):
    """进展流水（只增不改的时间线）。"""
    rows = (
        session.query(ProgressEntry)
        .filter(ProgressEntry.project_id == project_id)
        .order_by(ProgressEntry.created_at.desc())
        .all()
    )
    out = []
    for e in rows:
        author = session.get(User, e.author_id) if e.author_id else None
        out.append(
            {
                "id": e.id,
                "body": e.body,
                "author_id": e.author_id,
                "author_name": author.name if author else None,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
        )
    return out


@router.post("/projects/{project_id}/progress", status_code=201)
def api_add_progress(
    project_id: str, body: ProgressEntryIn, session: SessionDep, user: UserDep
):
    try:
        entry = ledger_svc.add_progress_entry(session, user, project_id, body.body)
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"id": entry.id, "body": entry.body}


@router.post("/projects/{project_id}/blockers", status_code=201)
def api_add_blocker(
    project_id: str, body: BlockerIn, session: SessionDep, user: UserDep
):
    try:
        blk = ledger_svc.add_blocker(
            session, user, project_id, body.title, level=body.level, owner_id=body.owner_id
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"id": blk.id, "title": blk.title, "level": blk.level}


@router.post("/blockers/{blocker_id}/clear")
def api_clear_blocker(blocker_id: str, session: SessionDep, user: UserDep):
    try:
        blk = ledger_svc.clear_blocker(session, user, blocker_id)
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ledger_svc.LedgerNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ledger_svc.LedgerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"id": blk.id, "cleared_at": blk.cleared_at.isoformat() if blk.cleared_at else None}


# ---------------------------------------------------------------------------
# 成员列表（前端下拉用：指派研发 / 选 PM / 负责人）
# ---------------------------------------------------------------------------
@router.get("/users")
def api_users(session: SessionDep, user: UserDep, role: str | None = None):
    """成员列表。指派研发、选 PM、判打回选负责人都要用到。

    只给「id / name / role / active」，不含任何业绩或隐私字段。
    """
    stmt = select(User).where(User.active.is_(True))
    if role:
        stmt = stmt.where(User.role == role)
    rows = session.execute(stmt.order_by(User.role, User.name)).scalars().all()
    return [
        {"id": u.id, "name": u.name, "role": u.role} for u in rows
    ]
