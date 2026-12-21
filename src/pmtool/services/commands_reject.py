"""原子命令 2：reject_round，验收人判打回（一轮一结论 + n 条问题）。

从 commands.py 拆出来（commands.py 超过 500 行上限）。
对外接口不变：调用方仍然用 `from pmtool.services import commands as cmd`，
然后 `cmd.reject_round(...)` / `cmd.IssueInput(...)`。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from pmtool.models import DevAssignment, FollowUp, Rejection, TestRound, User
from pmtool.services import audit as audit_svc
from pmtool.services import follow_up_codes as codes_svc
from pmtool.services import permissions as perm
from pmtool.services.commands_base import (
    CommandError,
    NotFound,
    enqueue_notice,
)
from pmtool.services.follow_up_create import VALID_SEVERITIES
from pmtool.state_machines import IllegalTransition, round_can_transition


@dataclass(frozen=True)
class IssueInput:
    """打回时登记的一条问题。"""

    title: str
    severity: str = "P2"  # P0-P3
    responsibility: str = "研发"  # 研发/需求/环境/第三方
    detail: str | None = None
    priority: str | None = None
    assignee_id: str | None = None
    verifier_id: str | None = None

    def __post_init__(self) -> None:
        """建单前就挡掉非法值（否则撑到数据库 → DataError → 500）。"""
        object.__setattr__(self, "title", (self.title or "").strip())
        if not self.title:
            raise CommandError("问题标题不能为空")
        if len(self.title) > 200:
            raise CommandError(f"问题标题过长（{len(self.title)} 字，上限 200）")
        if self.responsibility not in ("研发", "需求", "环境", "第三方"):
            raise CommandError(f"责任归属非法: {self.responsibility}")
        if self.severity not in ("P0", "P1", "P2", "P3"):
            raise CommandError(f"严重度只能是 {'/'.join(VALID_SEVERITIES)}，收到的是 {self.severity}")


@dataclass(frozen=True)
class RejectResult:
    round_id: str
    rejection_id: str
    follow_up_ids: list[str] = field(default_factory=list)


def reject_round(
    session: Session,
    actor: User,
    round_id: str,
    issues: list[IssueInput],
    reason_category: str | None = None,
    summary: str | None = None,
    rejected_at: datetime | None = None,
) -> RejectResult:
    """判打回：一轮一定论 + n 条问题（责任归属在问题级）。"""
    rnd = session.get(TestRound, round_id)
    if rnd is None:
        raise NotFound(f"验收轮次不存在: {round_id}")

    # 1. 权限：只有验收人 / lead
    perm.assert_can_verdict(actor)

    # 2. 状态机：只能从待验收 -> 打回
    if not round_can_transition(rnd.result, "打回"):
        raise IllegalTransition(f"轮次 {rnd.round_no} 状态为「{rnd.result}」，不可判打回")

    # 一轮一结论：已存在 rejection 就不能再来一条
    existing = session.query(Rejection).filter(Rejection.test_round_id == round_id).first()
    if existing is not None:
        raise IllegalTransition("该轮已有打回结论（一轮一条），请勿重复提交")

    if not issues:
        raise CommandError("判打回必须至少登记一条问题")

    # 3. 写 rejection（结论层，只有一个 responsibility 放不下多问题 → 责任在问题级）
    rnd.result = "打回"
    rej = Rejection(
        test_round_id=round_id,
        rejected_at=rejected_at or datetime.now(timezone.utc),
        rejected_by=actor.id,
        reason_category=reason_category,
        summary=summary,
    )
    session.add(rej)
    session.flush()

    # 4. 写 n 条 follow_up，责任归属 + 引入人落在每条问题级
    if reason_category and len(reason_category) > 64:
        raise CommandError(f"打回原因分类过长（{len(reason_category)} 字，上限 64）")
    follow_up_ids: list[str] = []
    # 短码一次预留一批：一次打回写 n 条，逐条查最大值会让同批拿到同一个号
    codes = codes_svc.reserve_codes(session, "验收打回", len(issues))

    # 没指定负责人的问题，默认归给**本轮被验收的那个研发**。
    #
    # 打回的意思就是「这版你没做好，改了再交」—— 那个研发正是要动手的人。
    # 之前不指定就存成空，于是这张工单谁都动不了（权限是「只有负责人能开始
    # 处理」），验收人打完回单子就躺在那儿没人能推进，除非有人记得去改负责人。
    reviewed_dev_id = None
    if rnd.assignment_id:
        asg = session.get(DevAssignment, rnd.assignment_id)
        if asg is not None:
            reviewed_dev_id = asg.dev_id

    for issue, code in zip(issues, codes, strict=True):
        fu = FollowUp(
            code=code,
            title=issue.title,
            detail=issue.detail,
            source="验收打回",
            project_id=rnd.project_id,
            rejection_id=rej.id,
            severity=issue.severity,
            priority=issue.priority or issue.severity,
            status="待处理",
            # 没指定负责人 → 本轮被验收的研发；要指给别人就显式选
            assignee_id=issue.assignee_id or reviewed_dev_id,
            verifier_id=issue.verifier_id,
            responsibility=issue.responsibility,
            # 问题引入人 = 本轮被验收的接手记录（转手后接手人不背前任轮次）
            origin_assignment_id=rnd.assignment_id,
        )
        session.add(fu)
        session.flush()
        follow_up_ids.append(fu.id)
        audit_svc.add_event(
            session,
            fu.id,
            "状态转移",
            actor_id=actor.id,
            payload=json.dumps({"from": None, "to": "待处理"}, ensure_ascii=False),
        )
        # 业绩字段审计：建单时这些字段从无到有，必须逐字段留痕
        # （审计员指出：原先只有 test_round.result / rejection.test_round_id 落审计）
        audit_svc.record_changes(
            session,
            "follow_up",
            fu.id,
            {
                "responsibility": (None, fu.responsibility),
                "origin_assignment_id": (None, fu.origin_assignment_id),
                "severity": (None, fu.severity),
                "status": (None, fu.status),
            },
            actor.id,
        )

    # 5. 审计 + 通知
    audit_svc.record(
        session, audit_svc.AuditEntry("test_round", rnd.id, "result", "待验收", "打回", actor.id)
    )
    audit_svc.record(
        session,
        audit_svc.AuditEntry("rejection", rej.id, "test_round_id", None, round_id, actor.id),
    )
    enqueue_notice(
        session,
        "round.rejected",
        rej.id,
        payload=json.dumps(
            {
                "round_id": round_id,
                "rejection_id": rej.id,
                "project_id": rnd.project_id,
                "follow_up_ids": follow_up_ids,
                "follow_up_count": len(follow_up_ids),
            }
        ),
    )
    return RejectResult(
        round_id=round_id, rejection_id=rej.id, follow_up_ids=follow_up_ids
    )


__all__ = ["IssueInput", "RejectResult", "reject_round"]
