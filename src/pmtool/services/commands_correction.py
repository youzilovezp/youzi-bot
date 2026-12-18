"""纠错命令：correct_follow_up / correct_rejection_time（仅 lead，必须留痕）。

为什么单独一个模块（而不是塞进 commands.py）：
    业务命令是「状态机上的动作」，纠错是「改历史口径」，两者性质不同；
    拆开后 commands.py 保持在 500 行以内。

纠错的两条硬规则：
    1. 不覆盖原值 —— 写新记录 + 旧记录标 superseded_by + 新记录 supersedes_id 指回；
    2. 不得让链分叉 —— 已被作废的行不能再纠（否则一条问题变两条活跃记录、
       上一次 lead 裁决被静默撤销）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from pmtool.models import FollowUp, Rejection, User
from pmtool.services import audit as audit_svc
from pmtool.services import permissions as perm
from pmtool.services.commands import CommandError, NotFound


@dataclass(frozen=True)
class CorrectResult:
    follow_up_id: str  # 纠错后的「当前有效行」
    superseded_by: str  # 同上（与 follow_up_id 相同，保留兼容）
    previous_id: str  # 被本次纠错取代的那一行
    corrected_fields: list[str]


def _live_follow_up_id(session: Session, follow_up_id: str) -> str:
    """顺着 superseded_by 走到链尾（当前有效行）。"""
    cursor = follow_up_id
    seen: set[str] = set()
    while cursor and cursor not in seen:
        seen.add(cursor)
        row = session.get(FollowUp, cursor)
        if row is None or row.superseded_by is None:
            break
        cursor = row.superseded_by
    return cursor or follow_up_id


def correct_follow_up(
    session: Session,
    actor: User,
    follow_up_id: str,
    corrected_fields: dict,
    reason: str,
) -> CorrectResult:
    """纠错：不覆盖原值，写新记录 + superseded_by + 「纠错」事件 + 审计。

    权限（矩阵 1.1 / 3.5）：**仅 lead**，且必须填理由。
    可纠错字段：responsibility / origin_assignment_id / severity /
    resolved_at / verified_at（都是业绩字段；rejected_at 在 rejections 表，
    走 correct_rejection_time）。

    纠错只能针对「当前有效的那一行」：对已作废（superseded_by 非空）的行再纠
    会覆盖旧指针 → 一条问题变两条活跃记录、上次 lead 裁决被静默撤销
    （审计员实测的分叉）。所以这里直接拒，并告诉调用方该对哪一行纠。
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

    # 2.5 已是历史记录（被后续纠错取代）：拒，并指回当前有效行
    if fu.superseded_by is not None:
        live = _live_follow_up_id(session, fu.id)
        raise CommandError(
            f"工单 {fu.id} 已被纠错作废（现在有效的是 {live}）；"
            f"请对 {live} 纠错，不要对历史行纠"
        )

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
    # 返回的 follow_up_id 是「纠错后的当前有效行」：客户端拿它继续纠不会分叉。
    return CorrectResult(
        follow_up_id=new.id,
        superseded_by=new.id,
        previous_id=fu.id,
        corrected_fields=sorted(corrected_fields),
    )


# ---------------------------------------------------------------------------
# 命令：correct_rejection_time —— lead 纠 rejected_at（在 rejections 表上）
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

def reject_superseded(session: Session, fu: FollowUp) -> None:
    """已作废（被纠错取代）的行不能再推进状态 / 再被纠错。

    否则状态会写到历史行上、可见的活跃行不动；纠错则会让链条分叉
    （审计员实测：一条问题变两条活跃记录、上次 lead 裁决被静默撤销）。
    报错里给出当前有效行，避免调用方拿着旧 id 反复试。
    """
    if fu.superseded_by is None:
        return
    live = _live_follow_up_id(session, fu.id)
    raise CommandError(
        f"工单 {fu.id} 已被纠错作废（现在有效的是 {live}）；"
        f"请对 {live} 操作，不要对历史行操作"
    )

__all__ = [
    "CorrectResult",
    "RejectionTimeResult",
    "correct_follow_up",
    "correct_rejection_time",
    "reject_superseded",
]
