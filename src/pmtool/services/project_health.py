"""项目健康度计算的唯一入口（口径版本 project_health_v2）。

列表页（services/project_list.py）、项目详情概览（routes_ledger.py）、
看板概览共用这一份，避免各算各的导致列表和详情对不上。

三个信号的口径（docs/11-caliber-v1.md §5）：
- 未关高优先级问题：挂在该项目下的未关闭 P0/P1 快速跟进工单（未作废），
  加上该项目名下需求（requirement_docs）里的未关闭 P0/P1 缺陷。
  两者都不重复计入已关闭或作废记录；没有关联项目（project_id 为空）的工单
  不属于任何项目，不计入项目数字。
- 逾期里程碑：状态不是「已完成」且 planned_at 早于今天的里程碑数。
  「已延期」若 planned_at 已过期同样计入（与既有口径一致）。
- 停留天数：现在距最近一次「验收轮次提交 / 进展流水 / 建项目」的整天数。
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy.orm import Session

from pmtool.models import (
    Defect,
    FollowUp,
    Milestone,
    ProgressEntry,
    Project,
    RequirementDoc,
    TestRound,
)

# 项目健康度口径版本：v2 起把缺陷（defects）并入「高优先级问题没关」。
# 只用于项目健康度，不影响团队层指标（metrics.py 的 caliber_version 仍为 v1）。
PROJECT_HEALTH_CALIBER_VERSION = "project_health_v2"


def open_high_severity_count(session: Session, project_id: str) -> int:
    """该项目未关的 P0/P1 工单 + P0/P1 缺陷。"""
    open_follow_ups = (
        session.query(FollowUp)
        .filter(
            FollowUp.project_id == project_id,
            FollowUp.severity.in_(("P0", "P1")),
            FollowUp.status != "已关闭",
            FollowUp.superseded_by.is_(None),
        )
        .count()
    )
    open_defects = (
        session.query(Defect)
        .join(RequirementDoc, Defect.requirement_id == RequirementDoc.id)
        .filter(
            RequirementDoc.project_id == project_id,
            Defect.severity.in_(("P0", "P1")),
            Defect.status != "已关闭",
        )
        .count()
    )
    return open_follow_ups + open_defects


def overdue_milestones_count(session: Session, project_id: str) -> int:
    today = date.today()
    return sum(
        1
        for m in session.query(Milestone)
        .filter(Milestone.project_id == project_id)
        .all()
        if m.status != "已完成" and m.planned_at is not None and m.planned_at < today
    )


def last_activity_at(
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


def health_signals(session: Session, project: Project) -> dict:
    """一次算出健康度四件套（列表与详情共用）。"""
    last = last_activity_at(session, project.id, project.created_at)
    stay_days = (datetime.now(last.tzinfo) - last).days if last else None
    return {
        "open_high_severity": open_high_severity_count(session, project.id),
        "overdue_milestones": overdue_milestones_count(session, project.id),
        "stay_days": stay_days,
        "last_activity_at": last.isoformat() if last else None,
        "caliber_version": PROJECT_HEALTH_CALIBER_VERSION,
    }


__all__ = [
    "PROJECT_HEALTH_CALIBER_VERSION",
    "open_high_severity_count",
    "overdue_milestones_count",
    "last_activity_at",
    "health_signals",
]
