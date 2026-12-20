"""验收 SLA：待验收轮次超时判定 + 超时自动升级。

对应 docs/README.md 需求 3「流程」的缺口：无「验收 SLA / 超时自动升级」。

口径（保守默认，可由环境变量覆盖）：
- SLA 时长：`ACCEPTANCE_SLA_HOURS`（默认 24 小时，实时读取，便于按环境调整）。
- 超时判定：`result == '待验收'` 且 `submitted_at` 早于 `now - SLA`。
  只对「待验收」生效 —— 已通过/已打回是终态，不必再催。
- 自动升级：每轮只升级一次 —— 落一条 `round.sla_overdue` 通知进 outbox
  （默认路由：lead + 项目 PM），用 outbox 幂等键前缀去重，重复扫描不会重复发。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from pmtool.models import NotificationOutbox, TestRound

SLA_EVENT_TYPE = "round.sla_overdue"
DEFAULT_SLA_HOURS = 24.0


def sla_hours() -> float:
    """SLA 时长（小时）。`ACCEPTANCE_SLA_HOURS` 覆盖，非法值退回默认 24。"""
    raw = os.environ.get("ACCEPTANCE_SLA_HOURS")
    if raw is None or not str(raw).strip():
        return DEFAULT_SLA_HOURS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_SLA_HOURS
    return value if value >= 0 else DEFAULT_SLA_HOURS


def overdue_cutoff(now: datetime | None = None) -> datetime:
    """超时分界线：提交时间早于它 = 已超时。"""
    now = now or datetime.now(timezone.utc)
    return now - timedelta(hours=sla_hours())


def is_overdue(rnd: TestRound, now: datetime | None = None) -> bool:
    """这一轮是否已超过验收 SLA。"""
    if rnd.result != "待验收" or rnd.submitted_at is None:
        return False
    return rnd.submitted_at < overdue_cutoff(now)


def overdue_rounds(session: Session, now: datetime | None = None) -> list[TestRound]:
    """当前所有超时的待验收轮次。"""
    cutoff = overdue_cutoff(now)
    return (
        session.query(TestRound)
        .filter(TestRound.result == "待验收", TestRound.submitted_at < cutoff)
        .order_by(TestRound.submitted_at)
        .all()
    )


def escalate_overdue(session: Session, now: datetime | None = None) -> list[str]:
    """扫描超时的待验收轮次，各升级一条通知（幂等）。

    返回本次**新升级**的轮次 id 列表：已经升级过的轮次跳过
    （按 outbox 幂等键前缀 `round.sla_overdue:{round_id}:` 去重）。
    """
    from pmtool.services import commands_base

    newly: list[str] = []
    hours = sla_hours()
    for rnd in overdue_rounds(session, now):
        prefix = f"{SLA_EVENT_TYPE}:{rnd.id}:"
        exists = (
            session.query(NotificationOutbox)
            .filter(NotificationOutbox.idempotency_key.like(f"{prefix}%"))
            .first()
        )
        if exists is not None:
            continue
        payload = json.dumps(
            {
                "round_id": rnd.id,
                "project_id": rnd.project_id,
                "round_no": rnd.round_no,
                "sla_hours": hours,
                "submitted_at": rnd.submitted_at.isoformat() if rnd.submitted_at else None,
            },
            ensure_ascii=False,
        )
        commands_base.enqueue_notice(session, SLA_EVENT_TYPE, rnd.id, payload)
        newly.append(rnd.id)
    return newly


__all__ = [
    "SLA_EVENT_TYPE",
    "DEFAULT_SLA_HOURS",
    "sla_hours",
    "overdue_cutoff",
    "is_overdue",
    "overdue_rounds",
    "escalate_overdue",
]
