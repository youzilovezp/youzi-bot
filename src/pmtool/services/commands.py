"""三个原子命令：submit_acceptance / reject_round / verify_follow_up。

对应 docs/01-solution-v2.md 4.2（深模块）：
    对外只暴露三个命令，隐藏状态机、审计、通知、事件写入。
    调用方不需要知道 13 张表的 CRUD。
    业绩字段（responsibility / rejected_at / verified_at）只能由这些命令或 lead 纠错写入。

每个命令做四件事（顺序固定）：
    1. 权限校验（services/permissions.py）
    2. 状态机校验（state_machines.py）
    3. 写领域数据 + 审计 + 事件
    4. 写通知 outbox（T4 的入口，这里先落 outbox 记录）
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from pmtool.models import (
    DevAssignment,
    FollowUp,
    NotificationOutbox,
    Project,
    Rejection,
    TestRound,
    User,
)
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm
from pmtool.state_machines import (
    IllegalTransition,
    follow_up_can_transition,
    round_can_transition,
)


class CommandError(Exception):
    """命令层的业务错误。"""


class NotFound(CommandError):
    pass


# ---------------------------------------------------------------------------
# 通知 outbox（T4 会消费它；这里只负责落一条记录，不实际发送）
# ---------------------------------------------------------------------------
def _enqueue_notice(
    session: Session,
    event_type: str,
    entity_id: str,
    payload: str,
) -> NotificationOutbox:
    """落一条通知 outbox。

    幂等键 = 事件类型 + 实体 id + 序号（序号按已有同键记录自增）。
    同一实体可能反复被复验（不通过 → 通过），所以序号不能写死。
    """
    prefix = f"{event_type}:{entity_id}:"
    existing = (
        session.query(NotificationOutbox)
        .filter(NotificationOutbox.idempotency_key.like(f"{prefix}%"))
        .count()
    )
    key = f"{prefix}{existing}"
    out = NotificationOutbox(
        event_type=event_type, idempotency_key=key, payload=payload, status="待发"
    )
    session.add(out)
    return out


# ---------------------------------------------------------------------------
# 命令 1：submit_acceptance —— 研发提交验收，新建一轮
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
# 命令 2：reject_round —— 验收人判打回（一轮一结论 + n 条问题）
# ---------------------------------------------------------------------------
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
    follow_up_ids: list[str] = []
    for issue in issues:
        if issue.responsibility not in ("研发", "需求", "环境", "第三方"):
            raise CommandError(f"责任归属非法: {issue.responsibility}")
        if issue.severity not in ("P0", "P1", "P2", "P3"):
            raise CommandError(f"严重度非法: {issue.severity}")
        fu = FollowUp(
            title=issue.title,
            detail=issue.detail,
            source="验收打回",
            project_id=rnd.project_id,
            rejection_id=rej.id,
            severity=issue.severity,
            priority=issue.priority or issue.severity,
            status="待处理",
            assignee_id=issue.assignee_id,
            verifier_id=issue.verifier_id,
            responsibility=issue.responsibility,
            # 问题引入人 = 本轮被验收的接手记录（转手后接手人不背前任轮次）
            origin_assignment_id=rnd.assignment_id,
        )
        session.add(fu)
        session.flush()
        follow_up_ids.append(fu.id)
        audit_svc.add_event(session, fu.id, "状态转移", actor_id=actor.id)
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
    _enqueue_notice(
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


# ---------------------------------------------------------------------------
# 命令 3.5：resolve_follow_up —— 研发修复完成，提交复验（→ 待确认）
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

    为什么需要这个命令：待确认是一个状态转移，必须留审计（T2 要求在审计里）。
    权限：只有被指派的研发、验收人、lead 可以做。
    """
    fu = session.get(FollowUp, follow_up_id)
    if fu is None:
        raise NotFound(f"工单不存在: {follow_up_id}")

    # 权限：被指派的研发 / 验收人 / lead
    role = actor.role
    if role not in ("qa", "lead") and fu.assignee_id != actor.id:
        raise perm.PermissionDenied(
            f"用户 {actor.name}({role}) 无权对该工单提交复验"
        )

    if not follow_up_can_transition(fu.status, "待确认"):
        # 待处理时直接修完提交：先自动过一手「处理中」，每步都留审计
        if fu.status == "待处理" and follow_up_can_transition(fu.status, "处理中"):
            fu.status = "处理中"
            audit_svc.add_event(session, fu.id, "状态转移", actor_id=actor.id)
            audit_svc.record_transition(
                session, "follow_up", fu.id, "待处理", "处理中", actor.id
            )
        else:
            raise IllegalTransition(f"「{fu.status}」不能转到「待确认」")

    old_status = fu.status
    old_resolved = fu.resolved_at
    fu.status = "待确认"
    # 未显式传时默认取当前时间：否则 resolved_at 在真实使用里永远是 NULL（审计员指出），
    # 修复时长 / 返工周期这类指标就拿不到数据
    if fu.resolved_at is None:
        fu.resolved_at = resolved_at or datetime.now(timezone.utc)

    audit_svc.add_event(session, fu.id, "状态转移", actor_id=actor.id)
    audit_svc.record_transition(session, "follow_up", fu.id, old_status, "待确认", actor.id)
    # 业绩字段审计：resolved_at 是业绩字段（审计员指出原实现未落审计）
    if fu.resolved_at != old_resolved:
        audit_svc.record_changes(
            session,
            "follow_up",
            fu.id,
            {"resolved_at": (old_resolved, fu.resolved_at)},
            actor.id,
        )
    return ResolveResult(follow_up_id=fu.id, status=fu.status)


# ---------------------------------------------------------------------------
# 命令 3：verify_follow_up —— 研发修复 / 验收人复验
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

    # 1. 权限：复验只有验收人 / lead；研发「登记修复」另走内部状态推进
    perm.assert_can_verdict(actor)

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
    audit_svc.add_event(session, fu.id, "状态转移", actor_id=actor.id)
    if not passed:
        audit_svc.add_event(session, fu.id, "复验不通过", actor_id=actor.id)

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
        "follow_up.verified",
        fu.id,
        payload=f'{{"follow_up_id":"{fu.id}","passed":{str(passed).lower()}}}',
    )
    return VerifyResult(follow_up_id=fu.id, status=fu.status, reopened=not passed)


# ---------------------------------------------------------------------------
# 命令 4：correct_follow_up —— lead 纠错（责任归属 / 时间戳），必须留痕
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CorrectResult:
    follow_up_id: str
    superseded_by: str
    corrected_fields: list[str]


def correct_follow_up(
    session: Session,
    actor: User,
    follow_up_id: str,
    corrected_fields: dict,
    reason: str,
) -> CorrectResult:
    """纠错：不覆盖原值，写新记录 + superseded_by + 「纠错」事件 + 审计。

    权限（矩阵 1.1 / 3.5）：**仅 lead**，且必须填理由。
    可纠错字段：responsibility / origin_assignment_id / rejected_at /
    resolved_at / verified_at / severity（都是业绩字段）。
    时间戳的纠错由审计留痕，不改原记录的不可变列（触发器会拦）。
    """
    fu = session.get(FollowUp, follow_up_id)
    if fu is None:
        raise NotFound(f"工单不存在: {follow_up_id}")

    # 1. 权限：仅 lead
    if not perm.can_correct_responsibility(actor):
        raise perm.PermissionDenied(
            f"用户 {actor.name}({actor.role}) 无权纠错，仅 lead 可纠错"
        )

    # 2. 必须填理由
    if not reason or not reason.strip():
        raise CommandError("纠错必须填写理由")

    # 3. 只允许纠「可纠字段」：不含 status / result（那两项只能经命令走状态机）
    unknown = set(corrected_fields) - set(audit_svc.CORRECTABLE_FIELDS)
    if unknown:
        banned = sorted(unknown & {"status", "result"})
        if banned:
            raise CommandError(
                f"{banned} 不能经纠错修改（状态只能走状态机命令：resolve/verify/pass）"
            )
        if "rejected_at" in unknown:
            raise CommandError(
                "rejected_at 在 rejections 表上，请用 correct_rejection_time(rejection_id, ...)"
            )
        raise CommandError(f"不可纠错的字段: {sorted(unknown)}")

    # 4. 填过了的才需要纠错；首次填写走 reject_round 时的责任归属
    new = audit_svc.supersede_follow_up(
        session, fu, corrected_fields, actor.id, reason
    )

    # 5. 审计：字段级审计已在 supersede_follow_up 里写入（带理由），
    # 这里不再重复写（审计员指出同一字段被记两次）。
    return CorrectResult(
        follow_up_id=fu.id,
        superseded_by=new.id,
        corrected_fields=sorted(corrected_fields),
    )


# ---------------------------------------------------------------------------
# 命令 1.5：pass_round —— 验收人判通过（终态）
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
    return PassResult(round_id=rnd.id, round_no=rnd.round_no, result=rnd.result)


# ---------------------------------------------------------------------------
# 命令 5：correct_rejection_time —— lead 纠 rejected_at（在 rejections 表上）
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RejectionTimeResult:
    rejection_id: str
    old_rejected_at: datetime | None
    new_rejected_at: datetime


def correct_rejection_time(
    session: Session,
    actor: User,
    rejection_id: str,
    rejected_at: datetime,
    reason: str,
) -> RejectionTimeResult:
    """lead 纠 `rejections.rejected_at`（业绩字段，仅纠错可改）。

    为什么单独一个命令：`rejected_at` 是 rejections 的列，不是 follow_ups 的列。
    在工单级纠错里改它只会写一条「原值新值都是 None」的假审计（审计员实测），
    而且 rejection 的时间是所有「被打回轮次 / 打回问题数」窗口的口径输入。

    不可变触发器要求：只有本命令（同事务 `SET LOCAL pmtool.allow_ts_correction=on`）
    能改；手写 SQL 仍被拦。
    """
    from sqlalchemy import text

    rej = session.get(Rejection, rejection_id)
    if rej is None:
        raise NotFound(f"打回结论不存在: {rejection_id}")

    # 1. 权限：仅 lead 纠错（矩阵 1.1：改 rejected_at 只有 lead）
    if not perm.can_correct_timestamps(actor):
        raise perm.PermissionDenied(
            f"用户 {actor.name}({actor.role}) 无权纠 rejected_at，仅 lead 可纠错"
        )

    # 2. 必须填理由
    if not reason or not reason.strip():
        raise CommandError("纠错必须填写理由")

    old = rej.rejected_at

    # 3. 打开本事务的纠错开关（触发器放行），改完立刻关回
    session.execute(text("SET LOCAL pmtool.allow_ts_correction = 'on'"))
    rej.rejected_at = rejected_at
    session.flush()
    session.execute(text("SET LOCAL pmtool.allow_ts_correction = 'off'"))

    # 4. 审计（实体是 rejection，不是 follow_up）
    audit_svc.record(
        session,
        audit_svc.AuditEntry(
            "rejection",
            rej.id,
            "rejected_at",
            old,
            f"{rejected_at.isoformat()}（纠错，理由: {reason}）",
            actor.id,
        ),
    )
    return RejectionTimeResult(
        rejection_id=rej.id, old_rejected_at=old, new_rejected_at=rejected_at
    )
