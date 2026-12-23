"""项目列表的派生摘要：健康度信号列（docs/06-ui-reference 3.1）。

健康度数值统一走 services/project_health.py（与概览页同一份实现）：
    - 阶段：services/progress.derive_project_stage
    - 未关高优先级问题：P0/P1 未关闭工单 + 该项目需求下的 P0/P1 未关闭缺陷
    - 逾期里程碑：未完成且 planned_at 早于今天
    - 停留天数：距最近一次轮次提交 / 进展更新 / 建项目
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from pmtool.models import (
    DevAssignment,
    Project,
    Space,
    User,
)
from pmtool.services import progress as progress_svc
from pmtool.services import project_health as health_svc


def project_summary(
    session: Session, project: Project, viewer_id: str | None = None
) -> dict:
    """一个项目的列表行：基础字段 + 派生健康度。

    viewer_id 给定时多一个字段 `i_take_it`（我是不是当前负责人）：
    列表页据此把「我接手的项目」筛出来。
    之前列表只有「PM」一列，研发打开项目页看到的是全部项目 ——
    要知道自己手上那几个卡在哪，得自己一个一个点进去看。
    """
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

    health = health_svc.health_signals(session, project)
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
        "open_high_severity": health["open_high_severity"],
        "overdue_milestones": health["overdue_milestones"],
        "stay_days": health["stay_days"],
        "last_activity_at": health["last_activity_at"],
        "health_caliber_version": health["caliber_version"],
        "i_take_it": i_take_it,
    }
