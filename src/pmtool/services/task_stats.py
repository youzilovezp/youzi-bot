"""看板式任务统计（度量页的数据源）。

为什么不再按项目统计：
项目层的度量回答的是「哪个项目健康」，但小团队每天真正要看的是
「手上还有多少活没干、哪些要到期了、哪些已经逾期、谁压了多少」——
这是看板式任务统计，和板栗看板的「统计」页一个口径。

口径（写死在代码里，改口径必须升版本并改文档）：
- 任务 = 有效的快速跟进工单（已作废的纠错行不算，不然一条缺陷会被数两次）。
- 已完成 = 状态是「已关闭」。
- 未来 1 天内到期 = 未关闭 且 due_at ∈ (现在, 现在 + 24h]。
- 已逾期 = 未关闭 且 due_at < 现在。
- 没有截止日期的工单既不进「到期」也不进「逾期」，单独一个数写出来 ——
  否则「已逾期 0」会被误读成「一切正常」。
- 累积完成趋势按「关闭当天」累加（verified_at 优先，退回 resolved_at）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pmtool.models import FollowUp, User

OPEN_STATUSES = ("待处理", "处理中", "待确认")
DONE_STATUS = "已关闭"


def _closed_on(fu: FollowUp) -> datetime | None:
    return fu.verified_at or fu.resolved_at


def task_stats(
    session: Session,
    *,
    now: datetime | None = None,
    days: int = 7,
    project_id: str | None = None,
) -> dict:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    days = max(1, min(int(days or 7), 30))

    q = select(FollowUp).where(FollowUp.superseded_by.is_(None))
    if project_id:
        q = q.where(FollowUp.project_id == project_id)
    rows = session.execute(q).scalars().all()

    soon_cutoff = now + timedelta(hours=24)
    total = len(rows)
    closed = [f for f in rows if f.status == DONE_STATUS]
    open_rows = [f for f in rows if f.status != DONE_STATUS]

    def _dt(v: datetime | None) -> datetime | None:
        if v is None:
            return None
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)

    due_soon = 0
    overdue = 0
    no_due = 0
    for f in open_rows:
        due = _dt(f.due_at)
        if due is None:
            no_due += 1
        elif due < now:
            overdue += 1
        elif due <= soon_cutoff:
            due_soon += 1

    by_status = [
        {"status": s, "count": sum(1 for f in open_rows if f.status == s)}
        for s in OPEN_STATUSES
    ]

    # 近 N 日趋势：每天新增 / 当天关闭 / 截至当天累计关闭
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_day = today - timedelta(days=days - 1)
    created_map: dict[str, int] = {}
    closed_map: dict[str, int] = {}
    for f in rows:
        c_at = _dt(f.created_at)
        if c_at and c_at >= start_day:
            k = c_at.date().isoformat()
            created_map[k] = created_map.get(k, 0) + 1
        if f.status == DONE_STATUS:
            d_at = _dt(_closed_on(f))
            if d_at and d_at >= start_day:
                k = d_at.date().isoformat()
                closed_map[k] = closed_map.get(k, 0) + 1
    # 窗口开始前就已经关闭的，是累积曲线的起点
    before = 0
    for f in closed:
        d_at = _dt(_closed_on(f))
        if d_at is None:
            # 老数据没有关闭时间：只有当它确实已关闭才计入起点，否则曲线会缺一截
            before += 1
        elif d_at < start_day:
            before += 1
    trend = []
    running = before
    for i in range(days):
        k = (start_day + timedelta(days=i)).date().isoformat()
        c = closed_map.get(k, 0)
        running += c
        trend.append(
            {
                "date": k,
                "created": created_map.get(k, 0),
                "closed": c,
                "cumulative_closed": running,
            }
        )

    # 各成员任务统计：按负责人分组（没有负责人的单列一组）
    names = dict(
        session.execute(
            select(User.id, User.name).where(
                User.id.in_([f.assignee_id for f in rows if f.assignee_id])
            )
        ).all()
    )
    buckets: dict[str, dict] = {}
    for f in rows:
        key = f.assignee_id or ""
        name = names.get(f.assignee_id, "未指派") if f.assignee_id else "未指派"
        b = buckets.setdefault(
            key, {"user_id": f.assignee_id, "name": name, "total": 0, "closed": 0, "open": 0, "overdue": 0}
        )
        b["total"] += 1
        if f.status == DONE_STATUS:
            b["closed"] += 1
        else:
            b["open"] += 1
            due = _dt(f.due_at)
            if due is not None and due < now:
                b["overdue"] += 1
    members = sorted(
        buckets.values(), key=lambda b: (-b["open"], -b["total"], b["name"] or "")
    )

    return {
        "generated_at": now.isoformat(),
        "total": total,
        "closed": len(closed),
        "open": len(open_rows),
        "due_soon": due_soon,
        "overdue": overdue,
        "no_due": no_due,
        "completion_rate": round(len(closed) / total, 4) if total else None,
        "by_status": by_status,
        "trend": trend,
        "by_assignee": members,
        "project_id": project_id,
    }


def total_open(session: Session) -> int:
    """未关闭工单数（别处要做小徽标时用）。"""
    return int(
        session.execute(
            select(func.count())
            .select_from(FollowUp)
            .where(
                FollowUp.superseded_by.is_(None),
                FollowUp.status != DONE_STATUS,
            )
        ).scalar()
        or 0
    )
