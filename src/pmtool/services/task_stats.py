"""看板式任务统计（度量页「快速跟进」页签的数据源）。

为什么不再按项目统计：
项目层的度量回答的是「哪个项目健康」，但小团队每天真正要看的是
「手上还有多少活没干、哪些要到期了、哪些已经逾期、谁压了多少」——
这是看板式任务统计，和板栗看板的「统计」页一个口径。

**统计对象是需求（不是卡片）**（用户口径 2026-12-24）：
    卡片不再是任务，卡片就是需求在看板上的另一种展示形式（需求 : 卡片 = 1 : 1）。
    所以「还剩多少活」说的是需求还剩多少条，不是卡片还剩多少张 ——
    否则一条需求改了标题、卡片跟着变，计数就会莫名其妙地跳。
    每条需求的进度由它那张卡片的流转状态带出来。

口径（写死在代码里，改口径必须升版本并改文档）：
- 统计对象 = 全部需求（含它那张卡片的状态）。
  没有卡片的需求（存量库里的老需求）算「未接受」——它确实还没人开始做。
- 已完成 = 卡片的状态是「已关闭」，或需求自己标了「已完成」。
- 未来 1 天内到期 = 未完成 且 卡片 due_at ∈ (现在, 现在 + 24h]。
- 已逾期 = 未完成 且 卡片 due_at < 现在。
- 没有截止日期的既不进「到期」也不进「逾期」，单独一个数写出来 ——
  否则「已逾期 0」会被误读成「一切正常」。
- 累积完成趋势按「完成当天」累加（卡片 verified_at 优先、退回 resolved_at；
  没有卡片的已完成需求用需求的 completed_at）。

响应与完成时效（对应「研发响应与完成时效」看板）：
- 接受 = 第一次从「待处理」进「处理中」的那条状态转移事件（= 研发点了「开始处理」）；
  事件留在被纠错取代的旧行上，按 supersedes_id 沿链取最早一条。
- 接受耗时 = 接受时间 − 需求创建时间；完成耗时 = 完成时间 − 接受时间。
- 未接受 = 没完成 且 从没被接受过。
- 已完成(未标记接受) = 已完成 但 从没被接受过（直接关掉的单）。
- 未接受挂起时长 = 现在 − 需求创建时间（只算未接受的）。
- 各月统计按需求创建月份（Asia/Shanghai）分组；均值只对有时长的需求求。
- 均值没有样本时返回 None，不写成 0（「0 小时」会被误读成「都秒关」）。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pmtool.models import FollowUp, FollowUpEvent, Requirement, User

OPEN_STATUSES = ("待处理", "处理中", "待确认")
DONE_STATUS = "已关闭"

TASK_STATS_VERSION = "task_stats_v3"
LOCAL_TZ = ZoneInfo("Asia/Shanghai")

# 任务状态分布（「接受/完成」两个维度切出来的四类）
ACCEPT_STATE_DONE = "已完成"
ACCEPT_STATE_ACCEPTED_OPEN = "已接受未完成"
ACCEPT_STATE_DONE_NO_ACCEPT = "已完成(未标记接受)"
ACCEPT_STATE_UNACCEPTED = "未接受"


def _dt(v: datetime | None) -> datetime | None:
    if v is None:
        return None
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)


def _payload(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 1)


def _accept_times(session: Session, cards: list[FollowUp]) -> dict[str, datetime]:
    """每张卡片的「接受时间」= 第一次「待处理 → 处理中」的状态转移时间。

    纠错会换一行（新行 supersedes_id 指回旧行），事件留在旧行上，所以沿链把
    所有 id 都算进来；同一张卡片被纠过多次也能找到最早的那次接受。
    """
    if not cards:
        return {}
    parent = dict(session.execute(select(FollowUp.id, FollowUp.supersedes_id)).all())
    chains: dict[str, list[str]] = {}
    all_ids: set[str] = set()
    for f in cards:
        ids = [f.id]
        seen = {f.id}
        cur = f.id
        while parent.get(cur) and parent[cur] not in seen:
            cur = parent[cur]
            seen.add(cur)
            ids.append(cur)
        chains[f.id] = ids
        all_ids.update(ids)

    events = (
        session.execute(
            select(FollowUpEvent).where(
                FollowUpEvent.follow_up_id.in_(list(all_ids)),
                FollowUpEvent.type == "状态转移",
            )
        )
        .scalars()
        .all()
    )
    first: dict[str, datetime] = {}
    for ev in events:
        p = _payload(ev.payload)
        if p.get("from") != "待处理" or p.get("to") != "处理中":
            continue
        at = _dt(ev.at)
        if at is None:
            continue
        if ev.follow_up_id not in first or at < first[ev.follow_up_id]:
            first[ev.follow_up_id] = at

    out: dict[str, datetime] = {}
    for f in cards:
        times = [first[i] for i in chains[f.id] if i in first]
        if times:
            out[f.id] = min(times)
    return out


def task_stats(
    session: Session,
    *,
    now: datetime | None = None,
    days: int = 7,
    project_id: str | None = None,
) -> dict:
    now = _dt(now or datetime.now(timezone.utc)) or datetime.now(timezone.utc)
    days = max(1, min(int(days or 7), 30))

    # ---- 统计对象：需求 ----
    q = select(Requirement)
    if project_id:
        q = q.where(Requirement.project_id == project_id)
    reqs = session.execute(q.order_by(Requirement.created_at, Requirement.id)).scalars().all()

    # ---- 每条需求它那张卡片 ----
    req_ids = [r.id for r in reqs]
    cards: list[FollowUp] = []
    any_card_reqs: set[str] = set()
    if req_ids:
        all_cards = (
            session.execute(
                select(FollowUp).where(FollowUp.requirement_id.in_(req_ids))
            )
            .scalars()
            .all()
        )
        any_card_reqs = {c.requirement_id for c in all_cards if c.requirement_id}
        # 活跃卡片 = 没有被纠错取代的那一张（纠错后新行接管）
        cards = [c for c in all_cards if c.superseded_by is None]
    card_by_req = {c.requirement_id: c for c in cards}

    soon_cutoff = now + timedelta(hours=24)
    accepts = _accept_times(session, cards)

    # 每条需求的「状态 / 截止日期 / 负责人 / 完成时间」
    states: list[dict] = []
    for r in reqs:
        card = card_by_req.get(r.id)
        # 有卡片历史、但活跃卡片没了（数据被搞坏）：不计入，免得一条活被数两次。
        # 从来没有过卡片的老需求照常算「未接受」——它确实还没人开始做。
        if card is None and r.id in any_card_reqs:
            continue
        card_status = card.status if card else None
        done = (card_status == DONE_STATUS) or (card is None and r.status == "已完成")
        due = _dt(card.due_at) if card else None
        closed_at = None
        if card is not None and done:
            closed_at = _dt(card.verified_at or card.resolved_at)
        elif card is None and r.status == "已完成":
            closed_at = _dt(r.completed_at)
        states.append(
            {
                "requirement": r,
                "card": card,
                "status": card_status or "待处理",
                "done": done,
                "due_at": due,
                "closed_at": closed_at,
                "assignee_id": card.assignee_id if card else None,
            }
        )

    closed = [s for s in states if s["done"]]
    open_rows = [s for s in states if not s["done"]]
    total = len(states)

    due_soon = 0
    overdue = 0
    no_due = 0
    for s in open_rows:
        due = s["due_at"]
        if due is None:
            no_due += 1
        elif due < now:
            overdue += 1
        elif due <= soon_cutoff:
            due_soon += 1

    by_status = [
        {"status": st, "count": sum(1 for s in open_rows if s["status"] == st)}
        for st in OPEN_STATUSES
    ]

    # 近 N 日趋势：每天新增 / 当天完成 / 截至当天累计完成
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_day = today - timedelta(days=days - 1)
    created_map: dict[str, int] = {}
    closed_map: dict[str, int] = {}
    for s in states:
        c_at = _dt(s["requirement"].created_at)
        if c_at and c_at >= start_day:
            k = c_at.date().isoformat()
            created_map[k] = created_map.get(k, 0) + 1
        if s["done"]:
            d_at = s["closed_at"]
            if d_at and d_at >= start_day:
                k = d_at.date().isoformat()
                closed_map[k] = closed_map.get(k, 0) + 1
    # 窗口开始前就已经完成的，是累积曲线的起点
    before = 0
    for s in closed:
        d_at = s["closed_at"]
        if d_at is None:
            # 老数据没有完成时间：只有当它确实完成才计入起点，否则曲线会缺一截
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

    # 响应与完成时效：接受时间 / 四个状态 / 月度 / 未接受挂起
    state_counts = {
        ACCEPT_STATE_DONE: 0,
        ACCEPT_STATE_ACCEPTED_OPEN: 0,
        ACCEPT_STATE_DONE_NO_ACCEPT: 0,
        ACCEPT_STATE_UNACCEPTED: 0,
    }
    accept_hours: list[float] = []
    complete_hours: list[float] = []
    unaccepted_pending: list[float] = []
    monthly_map: dict[str, dict] = {}
    assignee_complete: dict[str, list[float]] = {}
    unaccepted_rows: list[tuple[float, dict]] = []

    for s in states:
        r = s["requirement"]
        card = s["card"]
        c_at = _dt(r.created_at)
        acc = accepts.get(card.id) if card is not None else None
        is_done = s["done"]
        close_at = s["closed_at"]

        if is_done and acc:
            state = ACCEPT_STATE_DONE
        elif is_done:
            state = ACCEPT_STATE_DONE_NO_ACCEPT
        elif acc:
            state = ACCEPT_STATE_ACCEPTED_OPEN
        else:
            state = ACCEPT_STATE_UNACCEPTED
        state_counts[state] += 1

        acc_hours = (acc - c_at).total_seconds() / 3600.0 if (c_at and acc) else None
        done_hours = (
            (close_at - acc).total_seconds() / 3600.0
            if (is_done and acc and close_at)
            else None
        )
        if acc_hours is not None:
            accept_hours.append(acc_hours)
        if done_hours is not None:
            complete_hours.append(done_hours)
            if s["assignee_id"]:
                assignee_complete.setdefault(s["assignee_id"], []).append(done_hours)

        if c_at is not None:
            month = c_at.astimezone(LOCAL_TZ).strftime("%Y-%m")
            m = monthly_map.setdefault(month, {"count": 0, "accept": [], "complete": []})
            m["count"] += 1
            if acc_hours is not None:
                m["accept"].append(acc_hours)
            if done_hours is not None:
                m["complete"].append(done_hours)

        if state == ACCEPT_STATE_UNACCEPTED and c_at is not None:
            pending = (now - c_at).total_seconds() / 3600.0
            unaccepted_pending.append(pending)
            unaccepted_rows.append((pending, s))

    # 各成员任务统计：按负责人分组（没有负责人的单列一组）
    assignee_ids = {s["assignee_id"] for s in states if s["assignee_id"]}
    names = (
        dict(session.execute(select(User.id, User.name).where(User.id.in_(assignee_ids))).all())
        if assignee_ids
        else {}
    )
    buckets: dict[str, dict] = {}
    for s in states:
        key = s["assignee_id"] or ""
        name = names.get(s["assignee_id"], "未指派") if s["assignee_id"] else "未指派"
        b = buckets.setdefault(
            key,
            {
                "user_id": s["assignee_id"],
                "name": name,
                "total": 0,
                "closed": 0,
                "open": 0,
                "overdue": 0,
                "avg_complete_hours": None,
            },
        )
        b["total"] += 1
        if s["done"]:
            b["closed"] += 1
        else:
            b["open"] += 1
            due = s["due_at"]
            if due is not None and due < now:
                b["overdue"] += 1
    for key, b in buckets.items():
        b["avg_complete_hours"] = _mean(assignee_complete.get(key, []))
    members = sorted(
        buckets.values(), key=lambda b: (-b["open"], -b["total"], b["name"] or "")
    )

    monthly = [
        {
            "month": month,
            "count": m["count"],
            "avg_accept_hours": _mean(m["accept"]),
            "avg_complete_hours": _mean(m["complete"]),
        }
        for month, m in sorted(monthly_map.items())
    ]

    unaccepted_tasks = [
        {
            "id": s["requirement"].id,
            "code": s["card"].code if s["card"] is not None else None,
            "title": s["requirement"].title,
            "created_at": s["requirement"].created_at.isoformat()
            if s["requirement"].created_at
            else None,
            "pending_hours": round(pending, 1),
            "assignee_name": names.get(s["assignee_id"]) if s["assignee_id"] else None,
        }
        for pending, s in sorted(unaccepted_rows, key=lambda x: -x[0])[:10]
    ]

    return {
        "version": TASK_STATS_VERSION,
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
        # 响应与完成时效
        "accept_states": [
            {"state": ACCEPT_STATE_DONE, "count": state_counts[ACCEPT_STATE_DONE]},
            {
                "state": ACCEPT_STATE_ACCEPTED_OPEN,
                "count": state_counts[ACCEPT_STATE_ACCEPTED_OPEN],
            },
            {
                "state": ACCEPT_STATE_DONE_NO_ACCEPT,
                "count": state_counts[ACCEPT_STATE_DONE_NO_ACCEPT],
            },
            {
                "state": ACCEPT_STATE_UNACCEPTED,
                "count": state_counts[ACCEPT_STATE_UNACCEPTED],
            },
        ],
        "unaccepted": state_counts[ACCEPT_STATE_UNACCEPTED],
        "avg_accept_hours": _mean(accept_hours),
        "avg_complete_hours": _mean(complete_hours),
        "avg_unaccepted_pending_hours": _mean(unaccepted_pending),
        "monthly": monthly,
        "unaccepted_tasks": unaccepted_tasks,
        "project_id": project_id,
    }


def total_open(session: Session) -> int:
    """未完成需求数（别处要做小徽标时用）。"""
    cards = session.execute(
        select(FollowUp).where(
            FollowUp.superseded_by.is_(None),
            FollowUp.status != DONE_STATUS,
            FollowUp.requirement_id.isnot(None),
        )
    ).scalars().all()
    without_card = session.execute(
        select(func.count())
        .select_from(Requirement)
        .where(
            Requirement.status != "已完成",
            Requirement.id.notin_([c.requirement_id for c in cards]),
        )
    ).scalar()
    return len(cards) + int(without_card or 0)
