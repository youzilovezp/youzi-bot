"""看板移动可逆：撤销上一次状态变更。

背景：看板能拖拽改状态，拖错了要能退回去。现在的 Esc 取消只能撤销**正在拖**
的那一次（松手前回滚），已经落库的拖拽没有退路。

设计
----
**「上一个状态」从审计里找，不另存字段。** 每次状态变更都会写一条
`audit_logs`（entity=follow_up, field=status, old_value→new_value），
所以最近一条未被撤销的 status 审计的 `old_value` 就是目标状态，
它的 `actor_id` 就是「上一次是谁动的」。

**撤销本身也留痕，并且不能被再次撤销。** 撤销时：
1. 写一条 status 审计（old=当前状态, new=目标状态），轨迹完整
2. 写一条 `field="undo_target"` 审计，值是**被撤销的那条 status 审计的 id**
，这一步把它从「可撤销目标」里排除
3. 写一条 `field="undo_of"` 审计，记录被撤销的操作者与理由
4. 写一条 follow_up_event「撤销」事件，工单时间线上看得见

连着撤两次，会依次退到更早的状态（因为被撤掉的那条已被标记排除）。
但撤销操作自己产生的 status 审计也会被标记（步骤 2 同时标记自己），
所以不会出现「撤销 → 撤销 → 原地踏步」。

**状态机不被绕过。** 状态机描述的是业务推进（待处理→处理中→待确认→已关闭），
撤销是操作回退，不是业务推进，所以不走 `follow_up_can_transition`。
但撤销的目标状态必须来自真实的历史轨迹，不能凭空指定，
这保证了撤销只会回到「曾经到过的状态」。

**权限：执行者本人 + 管理员。** 不能撤销别人的验收动作；但管理员有最终裁量权
（管理员 = role='admin' 或 users.is_admin，与人员 / 空间管理同一道判据；
管理员撤别人的也要填理由）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import AuditLog, FollowUp, User
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm
from pmtool.services import requirement_cards as req_cards_svc
from pmtool.services.commands_base import CommandError, NotFound

# 工单状态的合法集合（与模型 CHECK 约束一致）
FOLLOW_UP_STATUSES = ("待处理", "处理中", "待确认", "已关闭")


@dataclass(frozen=True)
class UndoTarget:
    """一个可撤销的状态变更。"""

    audit_id: int
    from_status: str
    to_status: str
    actor_id: str | None
    actor_name: str | None
    at: datetime


@dataclass(frozen=True)
class UndoResult:
    follow_up_id: str
    status: str
    previous_status: str
    undone_actor_name: str | None
    reason: str


def _undone_audit_ids(session: Session, follow_up_id: str) -> set[int]:
    """已经被撤销掉的 status 审计 id 集合。

    约定：undo_target 审计的 **old_value** 存被撤销的那条 status 审计 id
    （new_value 存被撤销的状态字符串，方便人直接读审计）。
    """
    rows = session.execute(
        select(AuditLog.old_value).where(
            AuditLog.entity == "follow_up",
            AuditLog.entity_id == follow_up_id,
            AuditLog.field == "undo_target",
        )
    ).scalars().all()
    out: set[int] = set()
    for v in rows:
        if v is None:
            continue
        try:
            out.add(int(v))
        except ValueError:
            continue
    return out


def undo_target(session: Session, follow_up_id: str) -> UndoTarget | None:
    """找出这条工单当前可撤销的那次状态变更（没有则返回 None）。

    取最近一条 `field="status"` 且未被标记撤销的审计。
    """
    undone = _undone_audit_ids(session, follow_up_id)
    rows = session.execute(
        select(AuditLog)
        .where(
            AuditLog.entity == "follow_up",
            AuditLog.entity_id == follow_up_id,
            AuditLog.field == "status",
        )
        .order_by(AuditLog.id.desc())
    ).scalars().all()

    for log in rows:
        if log.id in undone:
            continue
        old = log.old_value
        new = log.new_value
        if old not in FOLLOW_UP_STATUSES or new not in FOLLOW_UP_STATUSES:
            continue
        actor_name = None
        if log.actor_id:
            actor = session.get(User, log.actor_id)
            actor_name = actor.name if actor else log.actor_id
        return UndoTarget(
            audit_id=log.id,
            from_status=old,
            to_status=new,
            actor_id=log.actor_id,
            actor_name=actor_name,
            at=log.at,
        )
    return None


def can_undo(session: Session, actor: User, follow_up_id: str) -> bool:
    """当前用户能不能撤销这条工单的移动。"""
    target = undo_target(session, follow_up_id)
    if target is None:
        return False
    return perm.is_admin(actor) or target.actor_id == actor.id


def undo_follow_up(
    session: Session,
    actor: User,
    follow_up_id: str,
    reason: str,
) -> UndoResult:
    """撤销上一次状态变更：把工单退回上一个状态。

    理由必填：撤销改的是业绩口径（工单状态进修复时长、返工周期等指标），
    必须能解释为什么退。与 lead 纠错同一把尺。
    """
    fu = session.get(FollowUp, follow_up_id)
    if fu is None:
        raise NotFound(f"工单不存在: {follow_up_id}")

    # 已作废（被纠错取代）的行不能再撤销。
    #
    # 为什么：纠错不覆盖原值，而是新写一行 + 旧行标 superseded_by。
    # 旧行带着完整的状态审计，撤销若不拦它就会把状态写回**历史行** ——
    # 可见的活跃行不动，历史行却变了；更糟的是撤销会连带把需求状态改错
    # （需求该跟当前有效的那张卡走，不是作废行）。
    #
    # 与 commands.py 里的 reject_superseded 同一把尺：
    # 已作废的行不再参与推进，也不能被回退。报错里给出当前有效行，
    # 免得调用方拿着旧 id 反复试。
    #
    # 延迟导入：commands_correction 依赖 commands，函数内导入避免模块级成环。
    from pmtool.services.commands_correction import reject_superseded

    reject_superseded(session, fu)

    reason = (reason or "").strip()
    if not reason:
        raise CommandError("撤销必须填写理由")
    if len(reason) > 500:
        raise CommandError(f"撤销理由过长（{len(reason)} 字，上限 500）")

    target = undo_target(session, follow_up_id)
    if target is None:
        raise CommandError("这条工单没有可撤销的状态变更")

    # 权限：执行者本人，或管理员（role='admin' 或 users.is_admin）
    if not perm.is_admin(actor) and target.actor_id != actor.id:
        raise perm.PermissionDenied("只有移动过它的人或管理员能撤销")

    # 目标状态必须来自真实轨迹（undo_target 已保证），且不能等于当前状态
    if target.from_status == fu.status:
        raise CommandError(f"工单已经在「{fu.status}」，无需撤销")

    old_status = fu.status
    fu.status = target.from_status

    # 1. 轨迹：状态转移留痕
    log = audit_svc.record_transition(
        session, "follow_up", fu.id, old_status, target.from_status, actor.id
    )
    session.flush()

    # 2. 标记被撤销的那条 status 审计（它不再是可撤销目标）
    #    约定：old_value = 被撤销的审计 id，new_value = 被撤销的状态
    audit_svc.record(
        session,
        audit_svc.AuditEntry(
            "follow_up", fu.id, "undo_target", str(target.audit_id), target.to_status, actor.id
        ),
    )
    # 3. 标记撤销操作自己产生的 status 审计，否则「撤销→撤销」会原地踏步
    audit_svc.record(
        session,
        audit_svc.AuditEntry(
            "follow_up", fu.id, "undo_target", str(log.id), old_status, actor.id
        ),
    )
    # 4. 说明这次撤销抵消了谁的操作 + 理由
    audit_svc.record(
        session,
        audit_svc.AuditEntry(
            "follow_up",
            fu.id,
            "undo_of",
            target.to_status,
            json.dumps(
                {
                    "undone_actor_id": target.actor_id,
                    "undone_actor_name": target.actor_name,
                    "reason": reason,
                },
                ensure_ascii=False,
            ),
            actor.id,
        ),
    )

    # 5. 时间线事件：撤销要看得见
    audit_svc.add_event(
        session,
        fu.id,
        "撤销",
        actor_id=actor.id,
        payload=json.dumps(
            {
                "from": old_status,
                "to": target.from_status,
                "undone_actor": target.actor_name,
                "reason": reason,
            },
            ensure_ascii=False,
        ),
    )

    # 6. 业绩时间戳（resolved_at / verified_at）**不动**
    #    它们是业绩口径的输入，只有 lead 纠错能改（矩阵 1.1）。
    #    撤销只回退状态；要修正时间戳走 correct-follow-up 纠错命令。

    # 7. 卡片就是需求（1:1）：需求状态跟着卡片状态走。
    #
    # 卡片关掉时需求转「已完成」（commands.verify_follow_up 干的），
    # 撤销把它退回「待确认」时需求必须回「进行中」——
    # 否则需求说「已完成」而卡片还在改，两边对不上，
    # 需求统计的处理时长也还按已完成算。
    req_cards_svc.sync_requirement_status(
        session, fu, actor, done=target.from_status == "已关闭"
    )

    return UndoResult(
        follow_up_id=fu.id,
        status=fu.status,
        previous_status=old_status,
        undone_actor_name=target.actor_name,
        reason=reason,
    )


__all__ = [
    "UndoTarget",
    "UndoResult",
    "undo_target",
    "can_undo",
    "undo_follow_up",
]
