"""命令：set_follow_up_due，设置工单的截止日期。

为什么单独一个命令而不是通用 CRUD：
- 截止日期是度量页「未来 1 天内到期 / 已逾期」的输入，改了它等于改了别人
  看到的统计口径，所以要留审计（谁在什么时候把日期从哪天改到了哪天）。
- 谁可以改：这张工单的负责人本人，或 pm / qa / lead（负责人不在时由他们代定）。

只写 due_at，不碰任何业绩字段（责任归属 / 严重度 / 时间戳），
所以不走 lead 纠错那套作废+替代链 —— 它不改历史结论，只是排期。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from pmtool.models import FollowUp, User
from pmtool.services import audit as audit_svc
from pmtool.services.commands_base import CommandError, NotFound
from pmtool.services.permissions import PermissionDenied

EDITOR_ROLES = ("pm", "qa", "lead")


@dataclass(frozen=True)
class SetDueResult:
    follow_up_id: str
    due_at: str | None


def _parse_due(value: str | None) -> datetime | None:
    """接受 ISO 日期或带时间的 ISO 串；空值表示清空截止日期。"""
    if value is None or str(value).strip() == "":
        return None
    raw = str(value).strip()
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise CommandError(f"截止日期格式错误: {raw}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def set_follow_up_due(
    session: Session,
    actor: User,
    follow_up_id: str,
    due_at: str | None,
) -> SetDueResult:
    fu = session.get(FollowUp, follow_up_id)
    if fu is None:
        raise NotFound(f"工单不存在: {follow_up_id}")
    if fu.superseded_by:
        raise CommandError("这条记录已被纠正替代，改它的截止日期没有意义")
    if actor.id != fu.assignee_id and actor.role not in EDITOR_ROLES:
        raise PermissionDenied("只有负责人本人或 pm / qa / lead 能定截止日期")

    new_due = _parse_due(due_at)
    old_due = fu.due_at
    fu.due_at = new_due
    audit_svc.record_changes(
        session,
        "follow_up",
        fu.id,
        {
            "due_at": (
                old_due.isoformat() if old_due else None,
                new_due.isoformat() if new_due else None,
            )
        },
        actor.id,
    )
    return SetDueResult(
        follow_up_id=fu.id, due_at=new_due.isoformat() if new_due else None
    )
