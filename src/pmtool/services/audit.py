"""审计日志：谁在何时改了什么。

设计要点（docs/01-solution-v2.md 1.1 / 3.5 / 6.3）：
- 所有「业绩字段」与状态转移必须留痕：responsibility / rejected_at /
  resolved_at / verified_at / status / result / origin_assignment_id。
- audit_log 只增不改（append-only）。
- 纠错不覆盖原值：写新记录 + superseded_by 指向旧记录，原记录保留。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from pmtool.models import AuditLog, FollowUp, FollowUpEvent

# 业绩关键字段：改了必须留审计，且只能走命令或 lead 纠错（01-solution-v2 4.2）
PERFORMANCE_FIELDS = frozenset(
    {
        "responsibility",
        "origin_assignment_id",
        "rejected_at",
        "resolved_at",
        "verified_at",
        "status",
        "result",
        "severity",
    }
)

# lead 可纠错的字段（docs/01 1.1：lead 只能纠责任归属与时间戳；
# 以及 severity 这类问题属性）。**不含 status / result**：
# 那两项是状态机管的，只能经命令走合法转移，经纠错改就是绕过状态机。
#
# 也**不含 rejected_at**：它在 rejections 表上（不是 follow_ups 的列），
# 在工单级纠错里传它只会写一条假审计（原值新值都是 None），
# 真正的改法走独立的 correct_rejection_time 命令。
CORRECTABLE_FIELDS = frozenset(
    {
        "responsibility",
        "origin_assignment_id",
        "severity",
        "resolved_at",
        "verified_at",
    }
)

# rejected_at 在 rejections 表，单独的纠错命令管它
REJECTION_CORRECTABLE_FIELDS = frozenset({"rejected_at"})


@dataclass(frozen=True)
class AuditEntry:
    entity: str
    entity_id: str
    field: str
    old_value: Any
    new_value: Any
    actor_id: str | None = None


def _to_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        # 结构化 payload 存成合法 JSON。之前用 str() 写成了 Python repr
        # （单引号），前端 JSON.parse 解析不了，修改记录的时间线只剩一个标题。
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def record(session: Session, entry: AuditEntry) -> AuditLog:
    """写一条审计。append-only，不提供 update/delete。"""
    log = AuditLog(
        entity=entry.entity,
        entity_id=entry.entity_id,
        field=entry.field,
        old_value=_to_text(entry.old_value),
        new_value=_to_text(entry.new_value),
        actor_id=entry.actor_id,
    )
    session.add(log)
    return log


def record_changes(
    session: Session,
    entity: str,
    entity_id: str,
    changes: dict[str, tuple[Any, Any]],
    actor_id: str | None = None,
) -> list[AuditLog]:
    """按字段批量记审计。changes: {字段: (旧值, 新值)}"""
    logs = []
    for field, (old, new) in changes.items():
        if old == new:
            continue
        logs.append(
            record(session, AuditEntry(entity, entity_id, field, old, new, actor_id))
        )
    return logs


def record_transition(
    session: Session,
    entity: str,
    entity_id: str,
    old_status: str,
    new_status: str,
    actor_id: str | None = None,
) -> AuditLog:
    """状态转移留痕。"""
    return record(
        session, AuditEntry(entity, entity_id, "status", old_status, new_status, actor_id)
    )


def trail(session: Session, entity: str, entity_id: str) -> list[AuditLog]:
    """查实体的审计轨迹（按时间正序）。"""
    from sqlalchemy import select

    stmt = (
        select(AuditLog)
        .where(AuditLog.entity == entity, AuditLog.entity_id == entity_id)
        .order_by(AuditLog.id)
    )
    return list(session.execute(stmt).scalars())


# ---------------------------------------------------------------------------
# follow_up 事件（只增不改）
# ---------------------------------------------------------------------------
def add_event(
    session: Session,
    follow_up_id: str,
    event_type: str,
    actor_id: str | None = None,
    payload: str | None = None,
) -> FollowUpEvent:
    """写一条 follow_up_event。只增不改。"""
    ev = FollowUpEvent(
        follow_up_id=follow_up_id, type=event_type, actor_id=actor_id, payload=payload
    )
    session.add(ev)
    return ev


def chain_ids(session: Session, follow_up_id: str) -> list[str]:
    """返回纠错链上的全部 follow_up id（含自己），按时间正序。

    纠错会新建一行并让旧行 superseded_by 指向新行；新行 supersedes_id 指回旧行。
    事件（状态转移 / 复验不通过）留在旧行上，所以：
      - reopen_count 必须跨整条链数
      - 事件时间线必须跨整条链返回
    否则纠错后可见的那行 reopen_count=0、事件为空（审计员发现的 bug）。
    """
    from pmtool.models import FollowUp as FollowUpModel

    seen: list[str] = []
    cursor: str | None = follow_up_id
    # 先向未来走（superseded_by）
    while cursor is not None and cursor not in seen:
        seen.append(cursor)
        row = session.get(FollowUpModel, cursor)
        cursor = row.superseded_by if row is not None else None
    # 再向过去走（supersedes_id），把已有顺序反转后拼到前面
    back: list[str] = []
    cursor = follow_up_id
    while cursor is not None:
        row = session.get(FollowUpModel, cursor)
        nxt = row.supersedes_id if row is not None else None
        if nxt is None or nxt in seen or nxt in back:
            break
        back.append(nxt)
        cursor = nxt
    return list(reversed(back)) + seen


def reopen_count(session: Session, follow_up_id: str) -> int:
    """「这个问题被打回几次」：复验不通过事件计数。派生值，不落库。

    跨纠错链数：纠错产生新行后，历史事件留在旧行上，
    只看单行会把 reopen_count 算成 0（审计员发现的 bug）。
    """
    from sqlalchemy import func, select

    ids = chain_ids(session, follow_up_id)
    stmt = select(func.count()).select_from(FollowUpEvent).where(
        FollowUpEvent.follow_up_id.in_(ids),
        FollowUpEvent.type == "复验不通过",
    )
    return int(session.execute(stmt).scalar_one())


# ---------------------------------------------------------------------------
# 纠错：不覆盖原值，写新记录 + superseded_by
# ---------------------------------------------------------------------------
def supersede_follow_up(
    session: Session,
    original: FollowUp,
    corrected_fields: dict[str, Any],
    actor_id: str | None,
    reason: str,
) -> FollowUp:
    """纠错：新建一条 follow_up，原记录标 superseded_by，并写「纠错」事件。

    规定（01-solution-v2 3.5）：正确作废原记录但不删除它；指标按新记录重算。
    """
    from pmtool.models import FollowUp as FollowUpModel

    payload = {"reason": reason, "corrected_fields": {k: _to_text(v) for k, v in corrected_fields.items()}}
    new = FollowUpModel(
        title=corrected_fields.get("title", original.title),
        detail=corrected_fields.get("detail", original.detail),
        source=corrected_fields.get("source", original.source),
        project_id=corrected_fields.get("project_id", original.project_id),
        requirement_id=corrected_fields.get("requirement_id", original.requirement_id),
        rejection_id=corrected_fields.get("rejection_id", original.rejection_id),
        severity=corrected_fields.get("severity", original.severity),
        priority=corrected_fields.get("priority", original.priority),
        status=corrected_fields.get("status", original.status),
        assignee_id=corrected_fields.get("assignee_id", original.assignee_id),
        verifier_id=corrected_fields.get("verifier_id", original.verifier_id),
        responsibility=corrected_fields.get("responsibility", original.responsibility),
        origin_assignment_id=corrected_fields.get(
            "origin_assignment_id", original.origin_assignment_id
        ),
        # 时间戳必须继承（否则纠错后修复时长 / 返工周期会变成空值）
        created_at=corrected_fields.get("created_at", original.created_at),
        resolved_at=corrected_fields.get("resolved_at", original.resolved_at),
        verified_at=corrected_fields.get("verified_at", original.verified_at),
        # 截止日期也必须继承：它不在可纠字段里，漏拷一次纠错就把排期丢了，
        # 度量页的「未来 1 天内到期 / 已逾期」跟着变（用户只改了责任归属）。
        due_at=corrected_fields.get("due_at", original.due_at),
        # 反向指针：新行指回被取代的旧行（追溯链）。
        # 没有它就从新行找不到历史事件（审计员发现的 bug）。
        supersedes_id=original.id,
    )
    # 顺序反了会撞唯一索引 uq_follow_ups_requirement_active（一条需求最多一张活跃卡片）：
    # 插入新行那一刻旧行的 superseded_by 还是 NULL，数据库看到两条同需求的活跃卡。
    #
    # ID 是列默认值（default=_uuid），INSERT 时才生成，所以这里先自己把 id 落到新行上：
    # 先把旧行标成「已被取代」，再 insert 新行 —— 唯一索引就不会同时看到两条活跃卡。
    new.id = new.id or str(uuid.uuid4())
    original.superseded_by = new.id
    session.add(new)
    session.flush()

    add_event(session, original.id, "纠错", actor_id=actor_id, payload=_to_text(payload))
    record(
        session,
        AuditEntry(
            "follow_up", original.id, "superseded_by", None, new.id, actor_id
        ),
    )
    for field, value in corrected_fields.items():
        # 带理由（纠错必须留痕理由，docs/01 3.5）
        record(
            session,
            AuditEntry(
                "follow_up",
                new.id,
                field,
                getattr(original, field, None),
                f"{_to_text(value)}（改记录，理由: {reason}）",
                actor_id,
            ),
        )
    return new


__all__ = [
    "PERFORMANCE_FIELDS",
    "CORRECTABLE_FIELDS",
    "REJECTION_CORRECTABLE_FIELDS",
    "chain_ids",
    "AuditEntry",
    "record",
    "record_changes",
    "record_transition",
    "trail",
    "add_event",
    "reopen_count",
    "supersede_follow_up",
]
