"""需求统计（度量页「需求」页签的数据源）。

和「快速跟进」页签不是同一份数据（那份看的是需求还剩多少、什么时候到期）：
这份按需求聚合，回答的是「需求从建到完用了多久、测试打回了几次、打回几个问题」。

口径（写死在代码里，改口径必须升版本并改文档 docs/11）：
- 范围 = 全部需求（进行中 + 已完成）；可按 project_id 收窄。
- 处理时长：需求从创建到被标为「已完成」的天数（completed_at − created_at）。
  只有已完成且有完成时间的需求才有时长；没有样本时返回 None，不写成 0 天。
- 提交复验次数：需求下卡片（需求 : 卡片 = 1 : 1）的「状态转移」事件里
  to == 待确认 的次数（一张卡片每次交到验收人手里算一次）。
- 测试打回次数：同一张卡片的「复验不通过」事件数（和卡片详情的「被打回次数」同源，
  跨纠错链照数：事件留在被取代的旧行上，按归属需求归拢）。
- 打回率 = 打回次数 ÷ 提交复验次数；没有提交复验记录时返回 None。
- 打回问题数：被打回过的卡片数（同一张被打回多次只算 1 个问题；纠错链合并算一张）。
- 均值 = 打回问题数 ÷ 需求总数；没有需求时返回 None。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from pmtool.models import FollowUp, FollowUpEvent, Project, Requirement

REQUIREMENT_STATS_VERSION = "requirement_stats_v1"

REJECT_EVENT = "复验不通过"
TRANSITION_EVENT = "状态转移"
PENDING_VERIFY = "待确认"


def _dt(v: datetime | None) -> datetime | None:
    if v is None:
        return None
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)


def _payload(raw: str | None) -> dict:
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _root_map(rows: list[FollowUp]) -> dict[str, str]:
    """同一张工单的纠错链（supersedes_id 一路向前）归到根上的那张，避免重复算问题数。"""
    by_id = {f.id: f for f in rows}
    parent: dict[str, str | None] = {}
    for f in rows:
        parent[f.id] = (
            f.supersedes_id if f.supersedes_id and f.supersedes_id in by_id else None
        )

    roots: dict[str, str] = {}
    for fid in by_id:
        cur = fid
        seen: set[str] = set()
        while parent.get(cur) and cur not in seen:
            seen.add(cur)
            cur = parent[cur]  # type: ignore[assignment]
        roots[fid] = cur
    return roots


def requirement_stats(
    session: Session,
    *,
    now: datetime | None = None,
    project_id: str | None = None,
) -> dict:
    now = _dt(now or datetime.now(timezone.utc)) or datetime.now(timezone.utc)

    q = select(Requirement)
    if project_id:
        q = q.where(Requirement.project_id == project_id)
    reqs = session.execute(q.order_by(Requirement.created_at, Requirement.id)).scalars().all()
    req_ids = [r.id for r in reqs]

    project_names = dict(session.execute(select(Project.id, Project.name)).all())

    fus: list[FollowUp] = []
    if req_ids:
        fus = (
            session.execute(
                select(FollowUp).where(FollowUp.requirement_id.in_(req_ids))
            )
            .scalars()
            .all()
        )
    fu_to_req = {f.id: f.requirement_id for f in fus}
    roots = _root_map(fus)

    events: list[FollowUpEvent] = []
    if fu_to_req:
        events = (
            session.execute(
                select(FollowUpEvent).where(
                    FollowUpEvent.follow_up_id.in_(list(fu_to_req))
                )
            )
            .scalars()
            .all()
        )

    per_req: dict[str, dict] = {
        rid: {"reject_count": 0, "submit_count": 0, "rejected_roots": set()}
        for rid in req_ids
    }
    for ev in events:
        rid = fu_to_req.get(ev.follow_up_id)
        if rid is None or rid not in per_req:
            continue
        if ev.type == REJECT_EVENT:
            per_req[rid]["reject_count"] += 1
            per_req[rid]["rejected_roots"].add(
                roots.get(ev.follow_up_id, ev.follow_up_id)
            )
        elif ev.type == TRANSITION_EVENT and _payload(ev.payload).get("to") == PENDING_VERIFY:
            per_req[rid]["submit_count"] += 1

    rows: list[dict] = []
    handle_days_raw: list[float] = []
    for r in reqs:
        st = per_req[r.id]
        handle_days = None
        c_at = _dt(r.created_at)
        d_at = _dt(r.completed_at)
        if r.status == "已完成" and c_at is not None and d_at is not None:
            raw_days = max(0.0, (d_at - c_at).total_seconds() / 86400.0)
            handle_days_raw.append(raw_days)
            handle_days = round(raw_days, 1)
        rows.append(
            {
                "id": r.id,
                "title": r.title,
                "project_id": r.project_id,
                "project_name": project_names.get(r.project_id),
                "status": r.status,
                "created_at": c_at.isoformat() if c_at else None,
                "completed_at": d_at.isoformat() if d_at else None,
                "handle_days": handle_days,
                "reject_count": st["reject_count"],
                "submit_count": st["submit_count"],
                "rejected_issue_count": len(st["rejected_roots"]),
            }
        )

    total = len(reqs)
    done = sum(1 for r in reqs if r.status == "已完成")
    reject_count = sum(row["reject_count"] for row in rows)
    submit_count = sum(row["submit_count"] for row in rows)
    rejected_issue_count = sum(row["rejected_issue_count"] for row in rows)

    return {
        "version": REQUIREMENT_STATS_VERSION,
        "generated_at": now.isoformat(),
        "total": total,
        "doing": total - done,
        "done": done,
        "avg_handle_days": (
            round(sum(handle_days_raw) / len(handle_days_raw), 1)
            if handle_days_raw
            else None
        ),
        "handle_samples": len(handle_days_raw),
        "reject_count": reject_count,
        "submit_count": submit_count,
        "reject_rate": round(reject_count / submit_count, 4) if submit_count else None,
        "rejected_issue_count": rejected_issue_count,
        "avg_rejected_issues": (
            round(rejected_issue_count / total, 2) if total else None
        ),
        "by_requirement": rows,
        "project_id": project_id,
    }
