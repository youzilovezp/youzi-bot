"""命令：start_follow_up，开始处理（待处理 → 处理中）。

为什么单拆一个模块：commands.py 已接近 500 行上限（工作守则），
而这个命令与 verify/resolve 一样是「状态机上的动作」，需要同样的四件事：
    1. 权限：被指派的研发 / 验收人 / lead
    2. 状态机：只能从「待处理」到「处理中」
    3. 写领域数据 + 审计 + 事件
    4. （不写通知 outbox：开始处理不需要通知任何人）
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from pmtool.models import FollowUp, User
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm
from pmtool.services.commands import NotFound, _can_act_on_follow_up
from pmtool.services.commands_correction import reject_superseded as _reject_superseded
from pmtool.state_machines import IllegalTransition, follow_up_can_transition


@dataclass(frozen=True)
class StartResult:
    follow_up_id: str
    status: str


def start_follow_up(session: Session, actor: User, follow_up_id: str) -> StartResult:
    """待处理 → 处理中。看板把卡片从「待处理」拖到「处理中」时调它。

    之前前端把「处理中」列映射到 verify_follow_up(passed=False)，
    而那条命令只接受「待确认」来源，于是状态机第一步在界面上根本走不通。
    """
    fu = session.get(FollowUp, follow_up_id)
    if fu is None:
        raise NotFound(f"工单不存在: {follow_up_id}")
    _reject_superseded(session, fu)

    # 权限：与 resolve_follow_up 一致（被指派的研发 / 测试 / 管理员）
    # 项目级角色优先（权限随项目走），同 resolve_follow_up。
    if not _can_act_on_follow_up(session, actor, fu):
        raise perm.PermissionDenied("只有这张工单的负责人能开始处理")

    if not follow_up_can_transition(fu.status, "处理中"):
        raise IllegalTransition(f"「{fu.status}」不能转到「处理中」")
    # 只允许从「待处理」出发：状态机里「待确认 → 处理中」也有边（复验不通过），
    # 但那个入口是 verify_follow_up(passed=False)，不应在这里被当成「开始处理」。
    if fu.status != "待处理":
        raise IllegalTransition(
            f"工单状态为「{fu.status}」，只有「待处理」才能「开始处理」"
        )

    old = fu.status
    fu.status = "处理中"
    audit_svc.add_event(
        session,
        fu.id,
        "状态转移",
        actor_id=actor.id,
        payload=json.dumps({"from": old, "to": "处理中"}, ensure_ascii=False),
    )
    audit_svc.record_transition(session, "follow_up", fu.id, old, "处理中", actor.id)
    return StartResult(follow_up_id=fu.id, status=fu.status)


__all__ = ["StartResult", "start_follow_up"]
