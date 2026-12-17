"""HTTP 层：三个命令 + 查询端点。业绩字段无通用 update 路由。

设计（docs/01-solution-v2.md 4.2）：
- 只有命令端点能写业绩字段；**没有 PATCH / PUT follow_up 的通用更新路由**。
- 权限用依赖注入把当前用户塞进来；越权返回 403，非法转移返回 409。

本文件只做路由与序列化，业务都在 services/commands.py。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from pmtool.models import DevAssignment, FollowUp, Project, TestRound, User
from pmtool.services import audit as audit_svc
from pmtool.services import commands as cmd
from pmtool.services import permissions as perm
from pmtool.state_machines import IllegalTransition

router = APIRouter(prefix="/api", tags=["pmtool"])


# ---------------------------------------------------------------------------
# 依赖
# ---------------------------------------------------------------------------
def get_session(request: Request):
    factory = request.app.state.session_factory
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_current_user(
    request: Request, session: Session = Depends(get_session, scope="function")
) -> User:
    """从会话/头部拿当前用户。本期先用 X-User-Id 头（飞书 OAuth 接入见 auth.py）。"""
    uid = request.headers.get("X-User-Id") or getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    user = session.get(User, uid)
    if user is None or not user.active:
        raise HTTPException(status_code=401, detail="用户不存在或已停用")
    return user


# scope="function"：提交必须在响应发出之前完成，
# 否则客户端紧接着的下一请求可能读到未提交的旧数据（实测竞态：resolve 后立刻 verify 读到旧状态）
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
UserDep = Annotated[User, Depends(get_current_user, scope="function")]


# ---------------------------------------------------------------------------
# 请求/响应模型
# ---------------------------------------------------------------------------
class IssueIn(BaseModel):
    title: str
    severity: str = "P2"
    responsibility: str = "研发"
    detail: str | None = None
    priority: str | None = None
    assignee_id: str | None = None
    verifier_id: str | None = None


class SubmitAcceptanceIn(BaseModel):
    project_id: str
    assignment_id: str
    doc_version: str | None = None


class RejectRoundIn(BaseModel):
    issues: list[IssueIn] = Field(min_length=1)
    reason_category: str | None = None
    summary: str | None = None


class ResolveFollowUpIn(BaseModel):
    resolved_at: datetime | None = None


class VerifyFollowUpIn(BaseModel):
    passed: bool
    resolved_at: datetime | None = None
    verified_at: datetime | None = None


# ---------------------------------------------------------------------------
# 命令端点
# ---------------------------------------------------------------------------
@router.post("/commands/submit-acceptance", status_code=201)
def api_submit_acceptance(body: SubmitAcceptanceIn, session: SessionDep, user: UserDep):
    try:
        res = cmd.submit_acceptance(
            session, user, body.project_id, body.assignment_id, doc_version=body.doc_version
        )
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except IllegalTransition as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"round_id": res.round_id, "round_no": res.round_no}


@router.post("/commands/reject-round", status_code=201)
def api_reject_round(
    round_id: str, body: RejectRoundIn, session: SessionDep, user: UserDep
):
    issues = [cmd.IssueInput(**i.model_dump()) for i in body.issues]
    try:
        res = cmd.reject_round(
            session, user, round_id, issues,
            reason_category=body.reason_category, summary=body.summary,
        )
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except IllegalTransition as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except cmd.CommandError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "round_id": res.round_id,
        "rejection_id": res.rejection_id,
        "follow_up_ids": res.follow_up_ids,
    }


@router.post("/commands/resolve-follow-up/{follow_up_id}")
def api_resolve_follow_up(
    follow_up_id: str, body: ResolveFollowUpIn, session: SessionDep, user: UserDep
):
    try:
        res = cmd.resolve_follow_up(
            session, user, follow_up_id, resolved_at=body.resolved_at
        )
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except IllegalTransition as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"follow_up_id": res.follow_up_id, "status": res.status}


@router.post("/commands/verify-follow-up/{follow_up_id}")
def api_verify_follow_up(
    follow_up_id: str, body: VerifyFollowUpIn, session: SessionDep, user: UserDep
):
    try:
        res = cmd.verify_follow_up(
            session, user, follow_up_id,
            passed=body.passed, resolved_at=body.resolved_at, verified_at=body.verified_at,
        )
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except IllegalTransition as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {
        "follow_up_id": res.follow_up_id,
        "status": res.status,
        "reopened": res.reopened,
    }


# ---------------------------------------------------------------------------
# 查询端点（只读）
# ---------------------------------------------------------------------------
@router.get("/projects")
def api_projects(session: SessionDep, user: UserDep):
    rows = session.query(Project).order_by(Project.name).all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "pm_id": p.pm_id,
        }
        for p in rows
    ]


@router.get("/projects/{project_id}/rounds")
def api_project_rounds(project_id: str, session: SessionDep, user: UserDep):
    rows = (
        session.query(TestRound)
        .filter(TestRound.project_id == project_id)
        .order_by(TestRound.round_no)
        .all()
    )
    return [
        {
            "id": r.id,
            "round_no": r.round_no,
            "result": r.result,
            "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None,
            "doc_version": r.doc_version,
        }
        for r in rows
    ]


@router.get("/follow-ups")
def api_follow_ups(
    session: SessionDep,
    user: UserDep,
    project_id: str | None = None,
    status: str | None = None,
):
    q = session.query(FollowUp)
    if project_id:
        q = q.filter(FollowUp.project_id == project_id)
    if status:
        q = q.filter(FollowUp.status == status)
    rows = q.order_by(FollowUp.created_at).all()
    return [
        {
            "id": f.id,
            "title": f.title,
            "severity": f.severity,
            "status": f.status,
            "responsibility": f.responsibility,
            "assignee_id": f.assignee_id,
            "project_id": f.project_id,
            # 派生值（不落库）
            "reopen_count": audit_svc.reopen_count(session, f.id),
        }
        for f in rows
    ]


@router.get("/follow-ups/{follow_up_id}/events")
def api_follow_up_events(follow_up_id: str, session: SessionDep, user: UserDep):
    from sqlalchemy import select

    from pmtool.models import FollowUpEvent

    rows = session.execute(
        select(FollowUpEvent)
        .where(FollowUpEvent.follow_up_id == follow_up_id)
        .order_by(FollowUpEvent.at)
    ).scalars().all()
    return [
        {
            "id": e.id,
            "type": e.type,
            "actor_id": e.actor_id,
            "at": e.at.isoformat() if e.at else None,
            "payload": e.payload,
        }
        for e in rows
    ]


@router.get("/audit")
def api_audit(entity: str, entity_id: str, session: SessionDep, user: UserDep):
    rows = audit_svc.trail(session, entity, entity_id)
    return [
        {
            "field": r.field,
            "old": r.old_value,
            "new": r.new_value,
            "actor_id": r.actor_id,
            "at": r.at.isoformat() if r.at else None,
        }
        for r in rows
    ]


@router.get("/health")
def api_health():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# 纠错命令（仅 lead，必须留痕）
# ---------------------------------------------------------------------------
class CorrectFollowUpIn(BaseModel):
    corrected_fields: dict = Field(default_factory=dict)
    reason: str = Field(min_length=1)


@router.post("/commands/correct-follow-up/{follow_up_id}")
def api_correct_follow_up(
    follow_up_id: str,
    body: CorrectFollowUpIn,
    session: SessionDep,
    user: UserDep,
):
    """lead 纠错：不覆盖原值，新记录 + superseded_by + 理由。"""
    try:
        res = cmd.correct_follow_up(
            session, user, follow_up_id, body.corrected_fields, body.reason
        )
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except cmd.CommandError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "follow_up_id": res.follow_up_id,
        "superseded_by": res.superseded_by,
        "corrected_fields": res.corrected_fields,
    }


@router.post("/commands/pass-round/{round_id}")
def api_pass_round(round_id: str, session: SessionDep, user: UserDep):
    """验收人判通过（待验收 → 通过，终态）。"""
    try:
        res = cmd.pass_round(session, user, round_id)
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except IllegalTransition as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"round_id": res.round_id, "round_no": res.round_no, "result": res.result}
