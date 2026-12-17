"""项目阶段派生 + 里程碑命令。

依据 docs/01-solution-v2.md 3.1「阶段状态的唯一权威」：
    轮次状态是权威，项目阶段是派生。
      存在进行中轮次（待验收） → 「验收中」
      最近一轮打回             → 「返工中」
      全部通过且有里程碑完成   → 「已验收」
      （没有任何轮次）          → 「研发中」

`project.status` 不落库、不允许手工改：每次都现算（派生只读）。
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from pmtool.models import Milestone, Project, TestRound, User
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm
from pmtool.state_machines import (
    IllegalTransition,
    milestone_can_transition,
    milestone_next_event,
)


class MilestoneError(Exception):
    """里程碑命令错误。"""


class MilestoneNotFound(MilestoneError):
    pass


# ---------------------------------------------------------------------------
# 项目阶段派生（只读，不落库）
# ---------------------------------------------------------------------------
def derive_project_stage(session: Session, project_id: str) -> str:
    """按轮次与里程碑现算项目阶段。顺序即优先级。"""
    rounds = (
        session.query(TestRound)
        .filter(TestRound.project_id == project_id)
        .order_by(TestRound.round_no)
        .all()
    )

    if not rounds:
        return "研发中"

    # 1) 有进行中轮次 → 验收中（权威优先）
    if any(r.result == "待验收" for r in rounds):
        return "验收中"

    last = rounds[-1]

    # 2) 最近一轮打回 → 返工中
    if last.result == "打回":
        return "返工中"

    # 3) 最近一轮通过：看里程碑是否有已完成的
    if last.result == "通过":
        has_done_milestone = (
            session.query(Milestone)
            .filter(Milestone.project_id == project_id, Milestone.status == "已完成")
            .first()
            is not None
        )
        return "已验收" if has_done_milestone else "验收通过"

    return "研发中"


def derive_all_project_stages(session: Session) -> dict[str, str]:
    """给列表页用：一次算完所有项目阶段。"""
    return {
        p.id: derive_project_stage(session, p.id)
        for p in session.query(Project).all()
    }


# ---------------------------------------------------------------------------
# 里程碑命令（用状态机守卫 + 审计）
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MilestoneResult:
    milestone_id: str
    status: str
    event: str


def transition_milestone(
    session: Session,
    actor: User,
    milestone_id: str,
    target: str,
) -> MilestoneResult:
    """里程碑状态转移（未开始→进行中→已完成/已延期）。

    权限：PM（所管项目）或 lead（与「维护里程碑」一致，01-solution-v2 1.1）。
    """
    ms = session.get(Milestone, milestone_id)
    if ms is None:
        raise MilestoneNotFound(f"里程碑不存在: {milestone_id}")

    project = session.get(Project, ms.project_id)
    role = actor.role
    if role != "lead" and not (role == "pm" and project and project.pm_id == actor.id):
        raise perm.PermissionDenied(
            f"用户 {actor.name}({role}) 无权改该项目的里程碑"
        )

    if not milestone_can_transition(ms.status, target):
        raise IllegalTransition(f"里程碑「{ms.status}」不能转到「{target}」")

    event = milestone_next_event(ms.status, target) or "状态转移"
    old = ms.status
    ms.status = target

    audit_svc.record_changes(
        session, "milestone", ms.id, {"status": (old, target)}, actor.id
    )
    return MilestoneResult(milestone_id=ms.id, status=ms.status, event=event)
