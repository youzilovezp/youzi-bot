"""验收 SLA：待验收轮次超时判定。

口径（保守默认，可由环境变量覆盖）：
- SLA 时长：`ACCEPTANCE_SLA_HOURS`（默认 24 小时，实时读取，便于按环境调整）。
- 超时判定：`result == '待验收'` 且 `submitted_at` 早于 `now - SLA`。
  只对「待验收」生效 —— 已通过/已打回是终态，不必再催。

2026-12 修订：超时**不再**自动发通知（通知只在指派时发），验收轮次列表里
仍然用 is_overdue 标出「超时」。
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from pmtool.models import TestRound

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


__all__ = [
    "DEFAULT_SLA_HOURS",
    "sla_hours",
    "overdue_cutoff",
    "is_overdue",
    "overdue_rounds",
]
