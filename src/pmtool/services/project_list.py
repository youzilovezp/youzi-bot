"""项目列表的派生摘要：健康度信号列（docs/06-ui-reference 3.1）。

列表页要的列是「项目名 / PM / 当前阶段 / 未关 P0-P1 / 逾期里程碑 / 停留天数 /
最近更新」。这些都不是落库字段，而是现算的派生值：
    - 阶段：services/progress.derive_project_stage
    - 未关 P0-P1：FollowUp 里 severity in P0/P1 且未关闭、未作废
    - 逾期里程碑：未完成且 planned_at 早于今天
    - 停留天数：距最近一次轮次提交 / 进展更新（与概览页同一口径）
    - 最近更新：上面那个时间戳本身（列表要排序用）

与概览页（routes_ledger.api_project_overview）保持同一口径，
避免列表说「未关 2 个」、点进去概览说「未关 3 个」。
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy.orm import Session

from pmtool.models import (
    DevAssignment,
    FollowUp,
    Milestone,
    ProgressEntry,
    Project,
    Space,
    TestRound,
    User,
)
from pmtool.services import progress as progress_svc


def _last_activity(
    session: Session, project_id: str, created_at: datetime | None
) -> datetime | None:
    """最近一次「有动静」的时间：轮次提交 / 进展更新 / 建项目，谁新算谁。"""
    stamps: list[datetime] = []
    last_round = (
        session.query(TestRound)
        .filter(TestRound.project_id == project_id)
        .order_by(TestRound.round_no.desc())
        .first()
    )
    if last_round is not None and last_round.submitted_at:
        stamps.append(last_round.submitted_at)
    last_entry = (
        session.query(ProgressEntry)
        .filter(ProgressEntry.project_id == project_id)
        .order_by(ProgressEntry.created_at.desc())
        .first()
    )
    if last_entry is not None:
        stamps.append(last_entry.created_at)
    if created_at:
        stamps.append(created_at)
    return max(stamps) if stamps else None


def project_summary(
    session: Session, project: Project, viewer_id: str | None = None
) -> dict:
    """一个项目的列表行：基础字段 + 派生健康度。

    viewer_id 给定时多一个字段 `i_take_it`（我是不是当前负责人）：
    列表页据此把「我接手的项目」筛出来。
    之前列表只有「PM」一列，研发打开项目页看到的是全部项目 ——
    要知道自己手上那几个卡在哪，得自己一个一个点进去看。
    """
    today = date.today()
    pm = session.get(User, project.pm_id) if project.pm_id else None

    # 我是不是当前负责人（ended_at 为空 = 还在手上）。
    i_take_it = False
    if viewer_id:
        i_take_it = (
            session.query(DevAssignment)
            .filter(
                DevAssignment.project_id == project.id,
                DevAssignment.dev_id == viewer_id,
                DevAssignment.ended_at.is_(None),
            )
            .count()
            > 0
        )

    open_high = (
        session.query(FollowUp)
        .filter(
            FollowUp.project_id == project.id,
            FollowUp.severity.in_(("P0", "P1")),
            FollowUp.status != "已关闭",
            FollowUp.superseded_by.is_(None),
        )
        .count()
    )
    overdue = sum(
        1
        for m in session.query(Milestone)
        .filter(Milestone.project_id == project.id)
        .all()
        if m.status != "已完成" and m.planned_at is not None and m.planned_at < today
    )
    last = _last_activity(session, project.id, project.created_at)
    stay_days = (datetime.now(last.tzinfo) - last).days if last else None
    space = session.get(Space, project.space_id) if project.space_id else None
    table_id = project.board.table_id if (project.board and project.board.table_id) else None
    return {
        "id": project.id,
        "name": project.name,
        "pm_id": project.pm_id,
        "pm_name": pm.name if pm else None,
        # 所属空间与看板状态（板栗看板概览设置里的两项）
        "space_id": project.space_id,
        "space_name": space.name if space else None,
        # 三对一对一：project_id ↔ board_id ↔ table_id 一一对应
        "board_id": project.board.id if project.board else None,
        "table_id": table_id,
        "board_status": project.board_status or "暂无状态",
        "stage": progress_svc.derive_project_stage(session, project.id),
        "open_high_severity": open_high,
        "overdue_milestones": overdue,
        "stay_days": stay_days,
        "last_activity_at": last.isoformat() if last else None,
        "i_take_it": i_take_it,
    }
