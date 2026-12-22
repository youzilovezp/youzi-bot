"""HTTP 层：三个命令 + 查询端点。业绩字段无通用 update 路由。

设计（docs/01-solution-v2.md 4.2）：
- 只有命令端点能写业绩字段；**没有 PATCH / PUT follow_up 的通用更新路由**。
- 权限用依赖注入把当前用户塞进来；越权返回 403，非法转移返回 409。

本文件只做路由与序列化，业务都在 services/commands.py。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pmtool.models import (
    AuditLog,
    DevAssignment,
    FollowUp,
    Project,
    Rejection,
    TestRound,
    TestRun,
    User,
)
from pmtool.services import audit as audit_svc
from pmtool.services import commands as cmd
from pmtool.services import permissions as perm
from pmtool.services import names as names_svc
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
    """当前用户：只认会话凭证（Bearer / Cookie）。

    凭证携带方式：`Authorization: Bearer <token>` 或 Cookie `pmtool_session`。

    **没有旁路。** 曾经这里还接受 `X-User-Id` 头作为「本地验证兼容」，
    那个头是客户端自报的 user id，任何人改一下就能变成别人，等于没有鉴权。
    现在没有凭证一律 401；本地开发也走真实的账号密码登录。
    """
    from pmtool.services import sessions as sessions_svc

    token: str | None = None
    auth = request.headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if not token:
        token = request.cookies.get(sessions_svc.COOKIE_NAME)

    if not token:
        raise HTTPException(status_code=401, detail="未登录")
    user = sessions_svc.resolve(session, token)
    if user is None:
        raise HTTPException(status_code=401, detail="会话无效或已过期")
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
    # 打回（passed=False）时必填：写进「复验不通过」事件 payload，时间线读它
    reason: str | None = None


class SetDueIn(BaseModel):
    """截止日期：ISO 日期或时间，空值表示清掉。"""

    due_at: str | None = None


class CreateFollowUpIn(BaseModel):
    title: str
    detail: str | None = None
    source: str = "日常"
    severity: str = "P2"
    project_id: str | None = None
    assignee_id: str | None = None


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


@router.post("/commands/create-follow-up", status_code=201)
def api_create_follow_up(body: CreateFollowUpIn, session: SessionDep, user: UserDep):
    """新建日常 / 线上 / 客户来源的快速跟进工单。"""
    from pmtool.services.follow_up_create import create_follow_up

    try:
        res = create_follow_up(
            session,
            user,
            title=body.title,
            detail=body.detail,
            source=body.source,
            severity=body.severity,
            project_id=body.project_id,
            assignee_id=body.assignee_id,
        )
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except cmd.CommandError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "follow_up_id": res.follow_up_id,
        "code": res.code,
        "status": res.status,
    }


@router.post("/commands/set-follow-up-due/{follow_up_id}")
def api_set_follow_up_due(
    follow_up_id: str, body: SetDueIn, session: SessionDep, user: UserDep
):
    """设置工单截止日期（负责人本人或 pm / qa / lead）。"""
    from pmtool.services.follow_up_due import set_follow_up_due

    try:
        res = set_follow_up_due(session, user, follow_up_id, body.due_at)
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except cmd.CommandError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"follow_up_id": res.follow_up_id, "due_at": res.due_at}


@router.post("/commands/start-follow-up/{follow_up_id}")
def api_start_follow_up(follow_up_id: str, session: SessionDep, user: UserDep):
    """开始处理（待处理 → 处理中）。看板把卡片拖到「处理中」时调它。"""
    from pmtool.services.follow_up_start import start_follow_up

    try:
        res = start_follow_up(session, user, follow_up_id)
    except cmd.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except IllegalTransition as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"follow_up_id": res.follow_up_id, "status": res.status}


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
            reason=body.reason,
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
    """项目列表：基础字段 + 派生健康度（docs/06 §3.1 的列）。

    健康度（未关 P0-P1 / 逾期里程碑 / 停留天数）现算不落库，
    与概览页同一口径（services/project_list.py）。
    """
    from pmtool.services import project_list as project_list_svc

    rows = session.query(Project).order_by(Project.name).all()
    # viewer_id 传下去：每行多一个「我是不是当前负责人」的标记，
    # 列表页据此提供「只看我接手的项目」。
    return [
        project_list_svc.project_summary(session, p, viewer_id=user.id) for p in rows
    ]


@router.get("/projects/{project_id}/rounds")
def api_project_rounds(project_id: str, session: SessionDep, user: UserDep):
    """项目的验收轮次。

    每行带 test_counts（该轮跑了多少次测试），这是「测试了几次」的执行口径
    在轮次维度的展开（docs/01 3.4 双口径）。
    """
    from pmtool.services import sla as sla_svc
    from pmtool.services import test_runs as tr_svc

    rows = (
        session.query(TestRound)
        .filter(TestRound.project_id == project_id)
        .order_by(TestRound.round_no)
        .all()
    )
    counts = tr_svc.round_counts_map(session, project_id)
    now = datetime.now(timezone.utc)
    return [
        {
            "id": r.id,
            "round_no": r.round_no,
            "result": r.result,
            "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None,
            "doc_version": r.doc_version,
            "test_counts": counts.get(r.id, {"total": 0, "by_type": {}}),
            "is_overdue": sla_svc.is_overdue(r, now),
        }
        for r in rows
    ]


@router.get("/follow-ups")
def api_follow_ups(
    session: SessionDep,
    user: UserDep,
    project_id: str | None = None,
    space_id: str | None = None,
    status: str | None = None,
):
    q = session.query(FollowUp)
    # 已作废行（superseded_by 非空）不列出：纠错后只看新记录，
    # 否则 UI 里会同时出现原行与纠错后的行（审计员发现的重复）
    q = q.filter(FollowUp.superseded_by.is_(None))
    if project_id:
        q = q.filter(FollowUp.project_id == project_id)
    if space_id:
        # 空间范围 = 归在这个空间下的项目的工单。看板页的「本空间全部项目」
        # 以前直接拉全部工单，页头写「空间 A」、数据却是全库（范围语义对不上）。
        q = q.filter(
            FollowUp.project_id.in_(
                select(Project.id).where(Project.space_id == space_id)
            )
        )
    if status:
        q = q.filter(FollowUp.status == status)
    rows = q.order_by(FollowUp.created_at).all()
    # 纠错界面要能看/改这些字段（业绩字段：责任归属、严重度、时间戳）
    names = names_svc.user_name_map(session, [f.assignee_id for f in rows if f.assignee_id])
    projects = names_svc.project_name_map(session, [f.project_id for f in rows])
    # 来源轮次：验收打回生成的工单要能回溯到第几轮与打回时间（P2-1）
    rej_ids = [f.rejection_id for f in rows if f.rejection_id]
    rej_map: dict[str, Rejection] = {}
    round_map: dict[str, TestRound] = {}
    if rej_ids:
        rej_rows = session.query(Rejection).filter(Rejection.id.in_(rej_ids)).all()
        rej_map = {r.id: r for r in rej_rows}
        round_ids = [r.test_round_id for r in rej_rows if r.test_round_id]
        if round_ids:
            round_rows = (
                session.query(TestRound).filter(TestRound.id.in_(round_ids)).all()
            )
            round_map = {r.id: r for r in round_rows}
    # 所属需求：项目登记的需求文档（取最新一版）。缺陷管理页要能一眼看出
    # 这条缺陷是哪个需求的缺口，而不是只有一串 project_id。
    from pmtool.models import RequirementDoc

    req_map: dict[str, RequirementDoc] = {}
    proj_ids = sorted({f.project_id for f in rows if f.project_id})
    if proj_ids:
        docs = (
            session.query(RequirementDoc)
            .filter(RequirementDoc.project_id.in_(proj_ids))
            .order_by(RequirementDoc.updated_at)
            .all()
        )
        for d in docs:
            req_map[d.project_id] = d  # 按 updated_at 升序遍历，最后留下的最新
    # 撤销信息：看板移动要可逆，界面要知道能不能撤、能撤到哪
    from pmtool.services import commands_undo as undo_svc

    out = []
    for f in rows:
        tgt = undo_svc.undo_target(session, f.id)
        rej = rej_map.get(f.rejection_id) if f.rejection_id else None
        rnd = round_map.get(rej.test_round_id) if rej else None
        # can_undo 不用再查一遍：tgt 已经在手里，
        # 权限判定就是「是上次操作者本人，或管理员（lead / is_admin）」
        can_undo = bool(tgt) and (perm.is_admin(user) or tgt.actor_id == user.id)
        out.append(
            {
                "id": f.id,
                # 业务短码（"BUG 001"）：卡片标识行显示它，不是不含业务含义的 id 片段
                "code": f.code,
                "title": f.title,
                # 打回时填的问题详情（复现步骤/补充说明）：详情弹窗要能看
                "detail": f.detail,
                "severity": f.severity,
                "status": f.status,
                # 来源与优先级：卡片要按来源区分图标底色、按优先级画条
                "source": f.source,
                "priority": f.priority,
                # 创建时间：卡片 meta 行要有日期（画布签名件里是日历 + 日期）
                "created_at": f.created_at.isoformat() if f.created_at else None,
                "responsibility": f.responsibility,
                "assignee_id": f.assignee_id,
                "assignee_name": names.get(f.assignee_id),
                "project_id": f.project_id,
                "project_name": projects.get(f.project_id),
                # 来源轮次（验收打回生成的工单可以跳回项目验收轮次）
                "rejection_id": f.rejection_id,
                "round_id": rej.test_round_id if rej else None,
                "round_no": rnd.round_no if rnd else None,
                "rejected_at": (
                    rej.rejected_at.isoformat() if rej and rej.rejected_at else None
                ),
                # 纠错要改的业绩字段（follow_up 级）
                "origin_assignment_id": f.origin_assignment_id,
                "resolved_at": f.resolved_at.isoformat() if f.resolved_at else None,
                "verified_at": f.verified_at.isoformat() if f.verified_at else None,
                # 截止日期：度量页数「到期 / 逾期」的输入，弹窗里可改
                "due_at": f.due_at.isoformat() if f.due_at else None,
                # 所属需求（项目最新需求文档），缺陷管理页的「所属需求」列
                "requirement_id": (
                    req_map[f.project_id].id if f.project_id in req_map else None
                ),
                "requirement_title": (
                    req_map[f.project_id].title if f.project_id in req_map else None
                ),
                # 派生值（不落库）
                "reopen_count": audit_svc.reopen_count(session, f.id),
                # 撤销（看板移动可逆）
                "can_undo": can_undo,
                "undo_target_status": tgt.from_status if tgt else None,
                "undo_actor_name": tgt.actor_name if tgt else None,
                "undo_at": tgt.at.isoformat() if tgt else None,
            }
        )
    return out


@router.get("/follow-ups/{follow_up_id}/events")
def api_follow_up_events(follow_up_id: str, session: SessionDep, user: UserDep):
    """工单事件时间线（跨纠错链）。

    纠错产生新行后，历史事件留在旧行上；只看单行会让可见的那条工单
    事件为空（审计员发现的 bug）。这里按整条链返回，并标出每条属于哪一行。
    """
    from pmtool.models import FollowUpEvent

    chain = audit_svc.chain_ids(session, follow_up_id)
    rows = session.execute(
        select(FollowUpEvent)
        .where(FollowUpEvent.follow_up_id.in_(chain))
        .order_by(FollowUpEvent.at)
    ).scalars().all()

    # 老数据的「状态转移」事件没有 payload（只写了个 type）。
    # 审计里每个状态转移都有 (old, new)，按 (工单, 操作人, 时间) 对齐，
    # 把 from/to 补进返回给前端的时间线，而不是显示一条没有内容的「状态转移」。
    transitions: dict[tuple, tuple[str | None, str | None]] = {}
    for log in session.execute(
        select(AuditLog)
        .where(
            AuditLog.entity == "follow_up",
            AuditLog.entity_id.in_(chain),
            AuditLog.field == "status",
        )
        .order_by(AuditLog.id)
    ).scalars():
        transitions[(log.entity_id, log.actor_id, log.at)] = (log.old_value, log.new_value)

    out = []
    for e in rows:
        actor = session.get(User, e.actor_id) if e.actor_id else None
        payload = e.payload
        if e.type == "状态转移" and not payload:
            old_status, new_status = transitions.get((e.follow_up_id, e.actor_id, e.at), (None, None))
            if new_status:
                payload = json.dumps(
                    {"from": old_status, "to": new_status}, ensure_ascii=False
                )
        elif isinstance(payload, str) and payload.strip().startswith("{") and "'" in payload:
            # 兼容旧数据：早期 _to_text 把 dict 用 str() 写成了 Python repr
            # （单引号，不是合法 JSON）。合法字面量用 literal_eval 还原成 JSON，
            # 让前端能继续展开修改记录明细。
            try:
                json.loads(payload)
            except ValueError:
                try:
                    import ast

                    parsed = ast.literal_eval(payload)
                    if isinstance(parsed, dict):
                        payload = json.dumps(parsed, ensure_ascii=False, default=str)
                except (ValueError, SyntaxError):
                    pass
        out.append(
            {
                "id": e.id,
                "type": e.type,
                "actor_id": e.actor_id,
                # 时间线直接显示人名，不要让前端拿 actor_id 再猜
                "actor_name": actor.name if actor else None,
                "at": e.at.isoformat() if e.at else None,
                "payload": payload,
                # 该事件属于链上哪一行（当前行 or 被取代的旧行）
                "follow_up_id": e.follow_up_id,
            }
        )
    return out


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


@router.get("/rounds")
def api_rounds(
    session: SessionDep,
    user: UserDep,
    filter: str = "all",
):
    """验收轮次列表（主导航「验收」页）：待验收 / 全部。

    filter=pending 只返回 result='待验收' 的轮次；all 返回全部。
    """
    q = session.query(TestRound)
    if filter == "pending":
        q = q.filter(TestRound.result == "待验收")
    rows = q.order_by(TestRound.submitted_at.desc()).limit(200).all()

    project_names = {
        p.id: p.name for p in session.query(Project).filter(
            Project.id.in_({r.project_id for r in rows})
        )
    }
    from pmtool.services import sla as sla_svc

    run_counts: dict[str, dict] = {}
    if rows:
        round_ids = {r.id for r in rows}
        for round_id, run_type, cnt in session.execute(
            select(TestRun.round_id, TestRun.type, func.count())
            .where(TestRun.round_id.in_(round_ids))
            .group_by(TestRun.round_id, TestRun.type)
        ).all():
            item = run_counts.setdefault(round_id, {"total": 0, "by_type": {}})
            item["total"] += int(cnt)
            item["by_type"][run_type] = int(cnt)

    now = datetime.now(timezone.utc)
    return [
        {
            "id": r.id,
            "round_no": r.round_no,
            "project_id": r.project_id,
            "project_name": project_names.get(r.project_id),
            "result": r.result,
            "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None,
            "doc_version": r.doc_version,
            "test_counts": run_counts.get(r.id, {"total": 0, "by_type": {}}),
            "is_overdue": sla_svc.is_overdue(r, now),
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# 项目阶段派生（只读）+ 里程碑命令
# ---------------------------------------------------------------------------
@router.get("/projects/{project_id}/stage")
def api_project_stage(project_id: str, session: SessionDep, user: UserDep):
    """项目阶段（派生只读，不落库、不允许手工改）。"""
    from pmtool.services import progress as progress_svc

    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    return {"project_id": project_id, "stage": progress_svc.derive_project_stage(session, project_id)}


class MilestoneTransitionIn(BaseModel):
    target: str


@router.post("/commands/milestone/{milestone_id}")
def api_milestone_transition(
    milestone_id: str,
    body: MilestoneTransitionIn,
    session: SessionDep,
    user: UserDep,
):
    """里程碑状态转移（PM 所管项目 / lead）。"""
    from pmtool.services import progress as progress_svc

    try:
        res = progress_svc.transition_milestone(
            session, user, milestone_id, body.target
        )
    except progress_svc.MilestoneNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perm.PermissionDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except IllegalTransition as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return {"milestone_id": res.milestone_id, "status": res.status, "event": res.event}
