"""原子命令：submit_acceptance / reject_round / verify_follow_up / resolve / pass。

对应 docs/01-solution-v2.md 4.2（深模块）：对外只暴露命令，隐藏状态机、审计、
通知、事件写入；调用方不需要知道 13 张表的 CRUD。
业绩字段（responsibility / rejected_at / verified_at）只能由命令或 lead 纠错写入。

每个命令四件事（顺序固定）：
    1. 权限校验（services/permissions.py）
    2. 状态机校验（state_machines.py）
    3. 写领域数据 + 审计 + 事件
    4. 写通知 outbox（T4 的入口，这里先落 outbox 记录）
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from pmtool.models import (
    DevAssignment,
    FollowUp,
    Project,
    Rejection,
    TestRound,
    User,
)
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm
from pmtool.services.commands_base import (
    CommandError,
    NotFound,
    enqueue_notice as _enqueue_notice,
)
from pmtool.services.commands_reject import (
    IssueInput,
    RejectResult,
    reject_round,
)
from pmtool.state_machines import (
    IllegalTransition,
    follow_up_can_transition,
    round_can_transition,
)


# ---------------------------------------------------------------------------
# 命令 1：submit_acceptance：研发提交验收，新建一轮
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SubmitResult:
    round_id: str
    round_no: int


def submit_acceptance(
    session: Session,
    actor: User,
    project_id: str,
    assignment_id: str,
    doc_version: str | None = None,
    submitted_at: datetime | None = None,
) -> SubmitResult:
    """提交验收：新建一轮 test_round（待验收）。"""
    project = session.get(Project, project_id)
    if project is None:
        raise NotFound(f"项目不存在: {project_id}")
    assignment = session.get(DevAssignment, assignment_id)
    if assignment is None:
        raise NotFound(f"接手记录不存在: {assignment_id}")

    # 1. 权限
    perm.assert_can_submit(actor, assignment, project)

    # 2. 一轮未结不能开新轮（同一项目已有「待验收」轮次时不允许再提交）
    pending = (
        session.query(TestRound)
        .filter(TestRound.project_id == project_id, TestRound.result == "待验收")
        .first()
    )
    if pending is not None:
        raise IllegalTransition(f"项目已有一轮待验收（round_no={pending.round_no}），请先判结论")

    # 3. 轮次号递增（按项目连续，不按人重置）
    last = (
        session.query(TestRound)
        .filter(TestRound.project_id == project_id)
        .order_by(TestRound.round_no.desc())
        .first()
    )
    round_no = (last.round_no + 1) if last else 1

    # 4. 写数据
    rnd = TestRound(
        project_id=project_id,
        assignment_id=assignment_id,
        round_no=round_no,
        submitted_at=submitted_at or datetime.now(timezone.utc),
        result="待验收",
        doc_version=doc_version,
    )
    session.add(rnd)
    session.flush()

    # 5. 审计 + 通知
    audit_svc.record(
        session,
        audit_svc.AuditEntry("test_round", rnd.id, "result", None, "待验收", actor.id),
    )
    _enqueue_notice(
        session,
        "round.submitted",
        rnd.id,
        payload=f'{{"round_id":"{rnd.id}","project_id":"{project_id}","round_no":{round_no}}}',
    )
    return SubmitResult(round_id=rnd.id, round_no=round_no)


# ---------------------------------------------------------------------------
# 命令 3.5：resolve_follow_up：研发修复完成，提交复验（→ 待确认）
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ResolveResult:
    follow_up_id: str
    status: str


def resolve_follow_up(
    session: Session,
    actor: User,
    follow_up_id: str,
    resolved_at: datetime | None = None,
) -> ResolveResult:
    """研发修复完成 → 待确认（提交复验）。

    为什么需要这个命令：待确认是一个状态转移，必须留审计（T2）。
    权限：被指派的研发 / 验收人 / lead。
    """
    fu = session.get(FollowUp, follow_up_id)
    if fu is None:
        raise NotFound(f"工单不存在: {follow_up_id}")
    _reject_superseded(session, fu)

    # 权限：被指派的研发 / 验收人 / lead
    role = actor.role
    if role not in ("qa", "lead") and fu.assignee_id != actor.id:
        raise perm.PermissionDenied(f"用户 {actor.name}({role}) 无权对该工单提交复验")

    # 业绩字段不得由非 lead 指定：resolved_at 是修复时长的输入（矩阵 1.1）
    perm.assert_can_specify_timestamps(actor, resolved_at)

    if not follow_up_can_transition(fu.status, "待确认"):
        # 待处理时直接修完提交：先自动过一手「处理中」，每步都留审计
        if fu.status == "待处理" and follow_up_can_transition(fu.status, "处理中"):
            fu.status = "处理中"
            audit_svc.add_event(
                session,
                fu.id,
                "状态转移",
                actor_id=actor.id,
                payload=json.dumps({"from": "待处理", "to": "处理中"}, ensure_ascii=False),
            )
            audit_svc.record_transition(session, "follow_up", fu.id, "待处理", "处理中", actor.id)
        else:
            raise IllegalTransition(f"「{fu.status}」不能转到「待确认」")

    old_status = fu.status
    old_resolved = fu.resolved_at
    fu.status = "待确认"
    # 未显式传时默认取当前时间：否则 resolved_at 在真实使用里永远是 NULL（审计员指出），
    # 修复时长 / 返工周期这类指标就拿不到数据
    if fu.resolved_at is None:
        fu.resolved_at = resolved_at or datetime.now(timezone.utc)

    audit_svc.add_event(
        session,
        fu.id,
        "状态转移",
        actor_id=actor.id,
        payload=json.dumps({"from": old_status, "to": "待确认"}, ensure_ascii=False),
    )
    audit_svc.record_transition(session, "follow_up", fu.id, old_status, "待确认", actor.id)
    # 业绩字段审计：resolved_at 是业绩字段（审计员指出原实现未落审计）
    if fu.resolved_at != old_resolved:
        audit_svc.record_changes(session, "follow_up", fu.id, {"resolved_at": (old_resolved, fu.resolved_at)}, actor.id)
    # 通知验收人：有人在等复验
    _enqueue_notice(
        session,
        "follow_up.resolved",
        fu.id,
        payload=f'{{"follow_up_id":"{fu.id}","project_id":"{fu.project_id}"}}',
    )
    return ResolveResult(follow_up_id=fu.id, status=fu.status)


# ---------------------------------------------------------------------------
# 命令 3：verify_follow_up：研发修复 / 验收人复验
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class VerifyResult:
    follow_up_id: str
    status: str
    reopened: bool


def verify_follow_up(
    session: Session,
    actor: User,
    follow_up_id: str,
    passed: bool,
    resolved_at: datetime | None = None,
    verified_at: datetime | None = None,
) -> VerifyResult:
    """复验：通过 → 已关闭；不通过 → 回退到「处理中」并记「复验不通过」事件。"""
    fu = session.get(FollowUp, follow_up_id)
    if fu is None:
        raise NotFound(f"工单不存在: {follow_up_id}")
    _reject_superseded(session, fu)

    # 1. 权限：复验只有验收人 / lead；研发「登记修复」另走内部状态推进
    perm.assert_can_verdict(actor)

    # 同上：业绩时间戳不能被非 lead 指定（否则修复时长 / 返工周期可伪造）
    perm.assert_can_specify_timestamps(actor, resolved_at, verified_at)

    if fu.status != "待确认":
        raise IllegalTransition(f"工单状态为「{fu.status}」，只有「待确认」才能复验")

    target = "已关闭" if passed else "处理中"
    if not follow_up_can_transition(fu.status, target):
        raise IllegalTransition(f"「{fu.status}」不能转到「{target}」")

    # 2. 写数据
    old_status = fu.status
    old_resolved = fu.resolved_at
    old_verified = fu.verified_at
    fu.status = target
    # 未显式传时默认取当前时间（同上：真实使用不能留 NULL）
    now = datetime.now(timezone.utc)
    if fu.resolved_at is None:
        fu.resolved_at = resolved_at or now
    if passed and fu.verified_at is None:
        fu.verified_at = verified_at or now

    # 3. 事件：复验不通过要单独记一笔（reopen_count 靠它派生）
    audit_svc.add_event(
        session,
        fu.id,
        "状态转移",
        actor_id=actor.id,
        payload=json.dumps({"from": "待确认", "to": target}, ensure_ascii=False),
    )
    if not passed:
        audit_svc.add_event(
            session,
            fu.id,
            "复验不通过",
            actor_id=actor.id,
            payload=json.dumps({"from": "待确认", "to": "处理中"}, ensure_ascii=False),
        )

    # 4. 审计：状态转移 + 业绩字段（resolved_at / verified_at 是业绩字段）
    audit_svc.record_transition(session, "follow_up", fu.id, old_status, target, actor.id)
    changes = {}
    if fu.resolved_at != old_resolved:
        changes["resolved_at"] = (old_resolved, fu.resolved_at)
    if fu.verified_at != old_verified:
        changes["verified_at"] = (old_verified, fu.verified_at)
    if changes:
        audit_svc.record_changes(session, "follow_up", fu.id, changes, actor.id)
    _enqueue_notice(
        session,
        "follow_up.closed" if passed else "follow_up.verified",
        fu.id,
        payload=f'{{"follow_up_id":"{fu.id}","passed":{str(passed).lower()}}}',
    )
    return VerifyResult(follow_up_id=fu.id, status=fu.status, reopened=not passed)


# ---------------------------------------------------------------------------
# 命令 1.5：pass_round：验收人判通过（终态）
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PassResult:
    round_id: str
    round_no: int
    result: str


def pass_round(
    session: Session,
    actor: User,
    round_id: str,
) -> PassResult:
    """判通过：待验收 → 通过（终态）。

    与 reject_round 对称：只有验收人/lead 能判；一轮一结论。
    """
    rnd = session.get(TestRound, round_id)
    if rnd is None:
        raise NotFound(f"验收轮次不存在: {round_id}")

    # 1. 权限
    perm.assert_can_verdict(actor)

    # 2. 状态机
    if not round_can_transition(rnd.result, "通过"):
        raise IllegalTransition(f"轮次 {rnd.round_no} 状态为「{rnd.result}」，不可判通过")

    # 一轮一结论
    existing = session.query(Rejection).filter(Rejection.test_round_id == round_id).first()
    if existing is not None:
        raise IllegalTransition("该轮已有打回结论（一轮一条），不可再判通过")

    # 3. 写 + 审计
    old = rnd.result
    rnd.result = "通过"
    audit_svc.record(
        session, audit_svc.AuditEntry("test_round", rnd.id, "result", old, "通过", actor.id)
    )
    _enqueue_notice(
        session,
        "round.passed",
        rnd.id,
        payload=f'{{"round_id":"{rnd.id}","project_id":"{rnd.project_id}","round_no":{rnd.round_no}}}',
    )
    return PassResult(round_id=rnd.id, round_no=rnd.round_no, result=rnd.result)




# ---------------------------------------------------------------------------
# 纠错命令（拆到 commands_correction.py，这里再导出以保持调用接口不变）
# ---------------------------------------------------------------------------
from pmtool.services.commands_correction import (  # noqa: E402
    CorrectResult,
    RejectionTimeResult,
    correct_follow_up,
    correct_rejection_time,
    reject_superseded as _reject_superseded,
)

__all__ = [
    "CommandError",
    "NotFound",
    "IssueInput",
    "SubmitResult",
    "RejectResult",
    "ResolveResult",
    "VerifyResult",
    "PassResult",
    "CorrectResult",
    "RejectionTimeResult",
    "submit_acceptance",
    "reject_round",
    "resolve_follow_up",
    "verify_follow_up",
    "pass_round",
    "correct_follow_up",
    "correct_rejection_time",
]
