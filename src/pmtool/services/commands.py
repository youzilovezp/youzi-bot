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
    Requirement,
    TestRound,
    User,
)
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm
from pmtool.services.commands_base import (
    CommandError,
    NotFound,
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
def _can_act_on_follow_up(
    session: Session, actor: User, fu: FollowUp
) -> bool:
    """能不能在**这张工单**上做「推进」类动作（开始处理 / 提交复验）。

    这两个动作的口径相同（这是旧口径，别混成一套）：
        工单负责人 / 测试 / 管理员。产品不在里面 —— 旧口径「不顺手扩权」。

    项目级角色优先（权限随项目走）：
        管理员在项目里把某人标成 qa → 他在这个项目里能复验；
        标成 product → 只能判结论，不能替研发把活干完（判结论走 can_verdict）；
        标成 dev → 只能动自己负责的卡。
        项目级角色比全局身份更具体，所以它可以覆盖全局口径。

    也不看 is_admin 标记：那个标记给的是「管人、管空间、纠错」的权限，
    不是流程里的位置（与 can_verdict 同一原则）。
    """
    if actor.role == "admin":
        return True
    pr = perm.project_role(session, fu.project_id, actor.id) if fu.project_id else None
    if pr:
        if pr in ("qa", "admin"):
            return True
        # 项目级 product：能判结论，但不能替研发「开始处理 / 提交复验」——
        # 那两件事是研发把活干完的动作。
        if pr == "dev":
            return fu.assignee_id == actor.id
        return False
    # 不是本项目成员 → 回落全局角色（旧口径：qa/admin 或工单负责人）
    if actor.role in ("qa", "admin"):
        return True
    return fu.assignee_id == actor.id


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
    perm.assert_can_submit(session, actor, assignment, project)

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

    # 5. 审计
    audit_svc.record(
        session,
        audit_svc.AuditEntry("test_round", rnd.id, "result", None, "待验收", actor.id),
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

    # 权限：被指派的研发 / 测试 / 管理员
    # 项目级角色优先（权限随项目走）：本项目里被标成 qa 的人能提交复验，
    # 被标成 dev 的人仍只能提交自己负责的工单。
    if not _can_act_on_follow_up(session, actor, fu):
        raise perm.PermissionDenied("只有这张工单的负责人能提交复验")

    # 业绩字段不得由非管理员指定：resolved_at 是修复时长的输入（矩阵 1.1）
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
    reason: str | None = None,
) -> VerifyResult:
    """复验：通过 → 已关闭；不通过 → 回退到「处理中」并记「复验不通过」事件。

    不通过（打回）必须写原因：产品要回答的第一个问题是「这一轮为什么被打回」，
    次数由事件派生得出，原因不落库就永远查不到。原因写进「复验不通过」事件的
    payload，时间线直接读它（FollowUpModal 的 eventView）。
    """
    fu = session.get(FollowUp, follow_up_id)
    if fu is None:
        raise NotFound(f"工单不存在: {follow_up_id}")
    _reject_superseded(session, fu)

    # 1. 权限：复验只有验收人 / lead；研发「登记修复」另走内部状态推进
    # 项目级角色优先（权限随项目走）：本项目里被标成 dev 的人不能复验。
    perm.assert_can_verdict(session, actor, fu.project_id)
    # 同上：业绩时间戳不能被非 lead 指定（否则修复时长 / 返工周期可伪造）
    perm.assert_can_specify_timestamps(actor, resolved_at, verified_at)

    if fu.status != "待确认":
        raise IllegalTransition(f"工单状态为「{fu.status}」，只有「待确认」才能复验")

    # 权限与状态校验之后再校验入参：403 / 409 的用例不该先被入参校验拦成 400
    reason_text = (reason or "").strip()
    if not passed and not reason_text:
        raise CommandError("打回（复验不通过）必须填写原因")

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
            payload=json.dumps(
                {"from": "待确认", "to": "处理中", "reason": reason_text},
                ensure_ascii=False,
            ),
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

    # 5. 卡片就是需求（1:1）：卡片关了就等于这条需求做完了。
    #
    # 完成时间取卡片的关闭时间（verified_at 优先）——需求统计的「处理时长」
    # 就是拿它跟需求创建时间相减。被打回（回到处理中）时需求也回到「进行中」，
    # 否则需求状态说「已完成」而卡片还在改，两边对不上。
    _sync_requirement_status(session, fu, actor, done=target == "已关闭")
    return VerifyResult(follow_up_id=fu.id, status=fu.status, reopened=not passed)


def _sync_requirement_status(
    session: Session, fu: FollowUp, actor: User, *, done: bool
) -> None:
    """卡片状态变了，同步它那条需求的状态（卡片就是需求的两张皮）。"""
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
    perm.assert_can_verdict(session, actor, rnd.project_id)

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
