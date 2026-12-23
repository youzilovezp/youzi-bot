"""快速跟进工单列表查询（/api/follow-ups 与项目表格接口共用同一套口径）。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import (
    FollowUp,
    Project,
    Rejection,
    TestRound,
    User,
)
from pmtool.services import audit as audit_svc
from pmtool.services import names as names_svc
from pmtool.services import permissions as perm


def list_follow_ups(
    session: Session,
    user: User,
    *,
    project_id: str | None = None,
    space_id: str | None = None,
    status: str | None = None,
) -> list[dict]:
    """按 项目 / 空间 / 状态 过滤有效工单（未作废），看板卡片与表格行同源。"""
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


