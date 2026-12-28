"""需求与卡片的一对一绑定（需求 : 卡片 = 1 : 1）。

为什么单独一个模块：
    requirements.py 已经接近 500 行上限（工作守则），而「需求 ↔ 卡片」这条
    关系现在是这个系统的核心口径（卡片不是另一个任务，它就是需求在看板上的脸），
    值得有自己的位置和一份写清楚的说明。

口径（用户 2026-12-24）：
    - 每条需求**有且仅有一张**卡片：需求在看板上的那张脸就是它的卡片；
    - 建需求时自动生成那张卡片（不用再单独建一次）；
    - 删需求连带删它的卡片（不留一条没有主人的卡片）；
    - 存量里一条需求挂多张卡的：多余的那些各自升格为独立需求（迁移 a4b5c6d7e8f9 处理）；
    - 验收打回自动生成的卡片没有需求（打回针对的是一轮验收，不是某条需求），
      它们继续在看板上流转，但不参与「按需求算」的统计。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import FollowUp, Requirement, User
from pmtool.services import audit as audit_svc


def card_of(session: Session, requirement_id: str) -> FollowUp | None:
    """这条需求当前那张活跃卡片（没有则 None）。"""
    return session.execute(
        select(FollowUp).where(
            FollowUp.requirement_id == requirement_id,
            FollowUp.superseded_by.is_(None),
        )
    ).scalars().first()


def sync_requirement_status(
    session: Session, fu: FollowUp, actor: User, *, done: bool
) -> None:
    """卡片状态变了，同步它那条需求的状态（卡片就是需求的两张皮）。

    为什么放在这里而不是 commands.py：
        「需求 : 卡片 = 1 : 1」是这条关系的归属地，而**卡片状态怎么影响需求状态**
        也属于这条关系，不该散在各个命令里各写一份。
        之前的漏洞正是这么来的：commands.verify_follow_up 会调它（卡片关掉 →
        需求「已完成」），而 commands_undo.py 撤销时没调 ——
        撤销把卡片退回「待确认」，需求却还停在「已完成」，
        两边对不上，需求统计的处理时长也按已完成算。

    完成时间取卡片的关闭时间（verified_at 优先）——需求统计的「处理时长」
    就是拿它跟需求创建时间相减。卡片回退时完成时间清空。
    """
    if not fu.requirement_id:
        return
    req = session.get(Requirement, fu.requirement_id)
    if req is None:
        return
    target = "已完成" if done else "进行中"
    if req.status == target:
        return
    old_status = req.status
    req.status = target
    if done:
        req.completed_at = fu.verified_at or fu.resolved_at or datetime.now(timezone.utc)
    else:
        req.completed_at = None
    session.flush()
    audit_svc.record_transition(
        session, "requirement", req.id, old_status, target, actor.id
    )


def ensure_card(
    session: Session,
    actor: User,
    requirement: Requirement,
    *,
    assignee_id: str | None = None,
    severity: str = "P2",
    source: str = "日常",
    detail: str | None = None,
) -> FollowUp | None:
    """给需求补上它的那张卡片（没有才建，已有就返回它）。

    为什么走正式命令而不是直接插一行：卡片要带业务短码、初始状态事件与审计，
    这些是「造一张卡片」的完整语义（跟人工建卡完全一样）。
    """
    existing = card_of(session, requirement.id)
    if existing is not None:
        return existing

    # 延迟导入：follow_up_create 会 import 本模块的兄弟模块，早期导入会绕成环
    from pmtool.services import follow_up_create

    result = follow_up_create.create_follow_up(
        session,
        actor,
        title=requirement.title,
        detail=detail,
        source=source,
        severity=severity,
        project_id=requirement.project_id,
        requirement_id=requirement.id,
        assignee_id=assignee_id,
    )
    return session.get(FollowUp, result.follow_up_id)


def delete_cards(session: Session, requirement_id: str) -> int:
    """删需求前把它那张卡删掉（返回删了几张）。

    外键已经是 ON DELETE CASCADE，这里显式删是为了让卡片的事件与审计
    跟着需求一起走干净，不留半截。
    """
    cards = (
        session.query(FollowUp).filter(FollowUp.requirement_id == requirement_id).all()
    )
    for card in cards:
        session.delete(card)
    session.flush()
    return len(cards)


__all__ = ["card_of", "delete_cards", "ensure_card", "sync_requirement_status"]
