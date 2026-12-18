"""指标计算：T5 看板 v1 的三个核心指标 + 派生口径。

严格对齐 docs/11-caliber-v1.md（口径版本 v1）。
- 接手数：事件队列（assigned_at）
- 一次通过率：项目队列（round_no=1 的 submitted_at），分子=第一轮就通过的项目数
- 平均验收轮次：只统计已通过项目，取最终通过那轮的 round_no

铁律（05/01 已定）：
- 个人层只出事实清单，**不出比率、不排名**
- 归属看 origin_assignment_id（转手后接手人不背前任轮次）
- reopen_count 派生（数 follow_up_event 的「复验不通过」），不落库
- 小样本（个人期内项目 < 5）只给原始计数
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pmtool.models import (
    DevAssignment,
    FollowUp,
    FollowUpEvent,
    Project,
    Rejection,
    TestRound,
    User,
)

CALIBER_VERSION = "v1"
SMALL_SAMPLE_THRESHOLD = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class CaliberMeta:
    """看板必须显示口径版本与计算时间。"""

    caliber_version: str = CALIBER_VERSION
    computed_at: datetime = field(default_factory=_now)

    def as_dict(self) -> dict:
        return {
            "caliber_version": self.caliber_version,
            "computed_at": self.computed_at.isoformat(),
        }


# ---------------------------------------------------------------------------
# 项目维度：一次通过率 / 平均验收轮次
# ---------------------------------------------------------------------------
def _project_queue(session: Session, start: datetime, end: datetime):
    """项目队列：按 round_no=1 的 submitted_at 落在 [start, end) 的项目。"""
    return session.execute(
        select(TestRound.project_id, TestRound.submitted_at)
        .where(
            TestRound.round_no == 1,
            TestRound.submitted_at >= start,
            TestRound.submitted_at < end,
        )
    ).all()


def first_pass_rate(session: Session, start: datetime, end: datetime) -> dict:
    """一次通过率 = 第一轮就通过的项目数 ÷ 有 round_no=1 的项目数。

    在验中的项目进分母、不进分子（docs/11 4.6）。
    """
    queue = _project_queue(session, start, end)
    project_ids = [row[0] for row in queue]
    if not project_ids:
        return {"value": None, "numerator": 0, "denominator": 0, "note": "分母为 0，不出值"}

    # 每个项目第 1 轮的结论
    passed_first = session.execute(
        select(TestRound.project_id)
        .where(
            TestRound.project_id.in_(project_ids),
            TestRound.round_no == 1,
            TestRound.result == "通过",
        )
    ).scalars().all()

    numerator = len(set(passed_first))
    denominator = len(set(project_ids))
    return {
        "value": round(numerator / denominator, 4),
        "numerator": numerator,
        "denominator": denominator,
    }


def avg_acceptance_rounds(session: Session, start: datetime, end: datetime) -> dict:
    """平均验收轮次 = avg(最终通过那轮的 round_no)，只统计已通过项目。"""
    queue = _project_queue(session, start, end)
    project_ids = [row[0] for row in queue]
    if not project_ids:
        return {"value": None, "sample_size": 0, "note": "无样本"}

    # 每个已通过项目取最大 round_no（即最终通过轮）
    final_rounds = session.execute(
        select(TestRound.project_id, func.max(TestRound.round_no))
        .where(
            TestRound.project_id.in_(project_ids),
            TestRound.result == "通过",
        )
        .group_by(TestRound.project_id)
    ).all()

    if not final_rounds:
        return {"value": None, "sample_size": 0, "note": "期内无已通过项目"}

    values = [r[1] for r in final_rounds]
    return {
        "value": round(sum(values) / len(values), 4),
        "sample_size": len(values),
    }


# ---------------------------------------------------------------------------
# 事件维度：接手数
# ---------------------------------------------------------------------------
def assignment_count(session: Session, start: datetime, end: datetime) -> dict:
    """接手数 = count(dev_assignment) where assigned_at in [start, end)。"""
    total = session.execute(
        select(func.count(DevAssignment.id)).where(
            DevAssignment.assigned_at >= start,
            DevAssignment.assigned_at < end,
        )
    ).scalar_one()

    by_dev_rows = session.execute(
        select(DevAssignment.dev_id, func.count(DevAssignment.id))
        .where(
            DevAssignment.assigned_at >= start,
            DevAssignment.assigned_at < end,
        )
        .group_by(DevAssignment.dev_id)
    ).all()

    by_dev = {}
    for dev_id, cnt in by_dev_rows:
        user = session.get(User, dev_id)
        by_dev[user.name if user else dev_id] = cnt

    return {"value": total, "by_dev": by_dev}


# ---------------------------------------------------------------------------
# 团队层汇总（三个核心指标）
# ---------------------------------------------------------------------------
def team_metrics(session: Session, start: datetime, end: datetime) -> dict:
    """团队层指标：出比率、出排名无关的汇总。"""
    return {
        **CaliberMeta().as_dict(),
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "assignment_count": assignment_count(session, start, end),
        "first_pass_rate": first_pass_rate(session, start, end),
        "avg_acceptance_rounds": avg_acceptance_rounds(session, start, end),
        # 返工率（轮次维度）+ N 次内通过率（项目队列）
        "rework_rate": rework_rate(session, start, end),
        "within_n_pass_rate": {
            "n2": within_n_pass_rate(session, start, end, 2),
            "n3": within_n_pass_rate(session, start, end, 3),
        },
    }


# ---------------------------------------------------------------------------
# 个人层：只出事实清单，不出比率、不排名
# ---------------------------------------------------------------------------
def personal_facts(
    session: Session,
    dev_id: str,
    start: datetime,
    end: datetime,
    project_ids: set[str] | None = None,
) -> dict:
    """个人层事实清单。

    绝不返回比率字段（无 rate / ratio / percent / rank）；只给原始计数与事实行。
    归属看 origin_assignment_id：转手接手人不背前任的打回。

    project_ids：数据范围过滤（权限矩阵 1.1）。PM 只能看「所管项目」里的业绩，
    PM 甲管两个项目、与研发共事甲项目时，不得从这份清单里看到乙项目的轮次与打回
    （审计员实测：payload 未过滤 → 乙的机密项目被泄露）。
    None = 不限（lead / qa / 自己看自己）。
    """
    user = session.get(User, dev_id)
    if user is None:
        raise ValueError(f"用户不存在: {dev_id}")

    if project_ids is not None and not project_ids:
        # 没有任何可见项目（如 PM 与此人无共管项目）：直接空清单，不泄任何行
        assignments = []
    else:
        # 期内接手记录
        stmt = select(DevAssignment).where(
            DevAssignment.dev_id == dev_id,
            DevAssignment.assigned_at >= start,
            DevAssignment.assigned_at < end,
        )
        if project_ids is not None:
            stmt = stmt.where(DevAssignment.project_id.in_(project_ids))
        assignments = session.execute(stmt.order_by(DevAssignment.assigned_at)).scalars().all()

    my_assignment_ids = [a.id for a in assignments]

    # 归属到我的打回问题：responsibility=研发 且 origin_assignment_id 属于我的接手记录
    # 已作废行（superseded_by 非空）不计：纠错后按新记录重算
    rejected_rows = []
    if my_assignment_ids:
        rejected_rows = session.execute(
            select(FollowUp).where(
                FollowUp.origin_assignment_id.in_(my_assignment_ids),
                FollowUp.responsibility == "研发",
                FollowUp.superseded_by.is_(None),
            )
        ).scalars().all()

    # 事实清单：每条接手 + 对应轮次结果
    facts = []
    for a in assignments:
        proj = session.get(Project, a.project_id)
        rounds = session.execute(
            select(TestRound)
            .where(TestRound.assignment_id == a.id)
            .order_by(TestRound.round_no)
        ).scalars().all()
        facts.append(
            {
                "assignment_id": a.id,
                "project_id": a.project_id,
                "project_name": proj.name if proj else None,
                "role": a.role,
                "assigned_at": a.assigned_at.isoformat() if a.assigned_at else None,
                "ended_at": a.ended_at.isoformat() if a.ended_at else None,
                "rounds": [
                    {
                        "round_no": r.round_no,
                        "result": r.result,
                        "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None,
                    }
                    for r in rounds
                ],
                "in_hand": a.ended_at is None,
            }
        )

    return {
        **CaliberMeta().as_dict(),
        "user": {"id": user.id, "name": user.name},
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        # 原始计数（不是比率）
        "counts": {
            "assignments": len(assignments),
            "in_hand": sum(1 for a in assignments if a.ended_at is None),
            "rejects_attributed": len(rejected_rows),
        },
        "small_sample": len(assignments) < SMALL_SAMPLE_THRESHOLD,
        "facts": facts,
        "rejected_items": [
            {
                "follow_up_id": f.id,
                "title": f.title,
                "severity": f.severity,
                "status": f.status,
                "origin_assignment_id": f.origin_assignment_id,
            }
            for f in rejected_rows
        ],
    }


# ---------------------------------------------------------------------------
# 派生值：reopen_count
# ---------------------------------------------------------------------------
def reopen_counts(session: Session, follow_up_ids: list[str]) -> dict[str, int]:
    """reopen_count 派生：数该工单的「复验不通过」事件，不落库。

    跨纠错链数（历史事件留在旧行上，只看单行会算成 0）。
    """
    if not follow_up_ids:
        return {}
    # 把每个 id 展开成整条纠错链
    from pmtool.services import audit as audit_svc

    chain_of: dict[str, list[str]] = {}
    all_ids: set[str] = set()
    for fid in follow_up_ids:
        ids = audit_svc.chain_ids(session, fid)
        chain_of[fid] = ids
        all_ids.update(ids)

    rows = session.execute(
        select(FollowUpEvent.follow_up_id, func.count(FollowUpEvent.id))
        .where(
            FollowUpEvent.follow_up_id.in_(all_ids),
            FollowUpEvent.type == "复验不通过",
        )
        .group_by(FollowUpEvent.follow_up_id)
    ).all()
    per_row = {fid: cnt for fid, cnt in rows}
    return {
        fid: sum(per_row.get(x, 0) for x in chain_of[fid]) for fid in follow_up_ids
    }


# ---------------------------------------------------------------------------
# 返工率（轮次维度）
# ---------------------------------------------------------------------------
def rework_rate(session: Session, start: datetime, end: datetime) -> dict:
    """返工率 = 打回轮次 ÷ 验收总轮次（docs/11 §3）。

    口径要点：
    - **轮次维度**，不是项目维度（所以 ≠ 1 − 一次通过率：一个项目被打回 2 次，
      在返工率里占 2 个打回轮次，在一次通过率里只占 1 个项目）。
    - 分子分母**同源**：都是期内提交的验收轮次，按轮次的 result 分类。
      分母为 0 时不出值，显示「—」。
    - 「待验收」的轮次算不算验收总轮次？算——它已经是一次验收动作（已提交），
      只是还没出结论。分子只算结论为「打回」的。

    手算对账（docs/11 §4.4，A/B/C 三个项目）：
        打回 3（B-r1、C-r1、C-r2）÷ 总轮次 6（A-r1、B-r1、B-r2、C-r1、C-r2、C-r3）= 50%
    """
    rows = session.execute(
        select(TestRound.result, func.count(TestRound.id))
        .where(
            TestRound.submitted_at >= start,
            TestRound.submitted_at < end,
        )
        .group_by(TestRound.result)
    ).all()
    by_result = {r: c for r, c in rows}
    total = sum(by_result.values())
    rejected = by_result.get("打回", 0)
    if total == 0:
        return {
            "value": None,
            "numerator": 0,
            "denominator": 0,
            "rejected_rounds": 0,
            "total_rounds": 0,
            "note": "分母为 0，不出值",
        }
    return {
        "value": round(rejected / total, 4),
        "numerator": rejected,
        "denominator": total,
        "rejected_rounds": rejected,
        "total_rounds": total,
    }


# ---------------------------------------------------------------------------
# N 次内通过率（项目队列）
# ---------------------------------------------------------------------------
def within_n_pass_rate(session: Session, start: datetime, end: datetime, n: int) -> dict:
    """N 次内通过率 = 最终通过且 round_no ≤ N 的项目数 ÷ 期内已通过项目数。

    口径要点（docs/11 §3）：
    - **项目队列**：按项目首次提交日（round_no=1 的 submitted_at）落期内入选。
    - 分母是**期内已通过项目数**（有 result=通过 的轮次），不是「有 round_no=1 的
      项目数」——在验中的项目不进分母（与一次通过率的分母不同，别混）。
    - 分子：最终通过那轮的 round_no ≤ N。

    手算对账（docs/11 §4.4）：
        N=2 → A(1轮)、B(2轮) = 2；已通过 3 → 66.7%
        N=3 → A、B、C(3轮) = 3；已通过 3 → 100%
    """
    if n < 1:
        raise ValueError("N 必须 ≥ 1")

    queue = _project_queue(session, start, end)
    project_ids = [row[0] for row in queue]
    if not project_ids:
        return {
            "n": n,
            "value": None,
            "numerator": 0,
            "denominator": 0,
            "note": "分母为 0，不出值",
        }

    # 每个已通过项目的最终通过轮次
    final_rows = session.execute(
        select(TestRound.project_id, func.max(TestRound.round_no))
        .where(
            TestRound.project_id.in_(project_ids),
            TestRound.result == "通过",
        )
        .group_by(TestRound.project_id)
    ).all()

    denominator = len(final_rows)
    if denominator == 0:
        return {
            "n": n,
            "value": None,
            "numerator": 0,
            "denominator": 0,
            "note": "期内无已通过项目",
        }

    numerator = sum(1 for _pid, final_no in final_rows if final_no <= n)
    return {
        "n": n,
        "value": round(numerator / denominator, 4),
        "numerator": numerator,
        "denominator": denominator,
    }


# ---------------------------------------------------------------------------
# v2 口径（不在 T5 看板，但先实现，供后续直接用）
# ---------------------------------------------------------------------------
def blocked_rounds_count(session: Session, start: datetime, end: datetime) -> int:
    """被打回轮次：rejection.rejected_at 落在期内。"""
    return session.execute(
        select(func.count(Rejection.id)).where(
            Rejection.rejected_at >= start,
            Rejection.rejected_at < end,
        )
    ).scalar_one()


def reject_issue_counts(session: Session, start: datetime, end: datetime) -> dict:
    """打回问题数（按 severity 分列），窗口看 rejection.rejected_at。

    已作废行（superseded_by 非空）不计：lead 纠错后指标按新记录重算
    （docs/01 3.5），否则一次纠错会把计数翻倍。
    """
    rows = session.execute(
        select(FollowUp.severity, func.count(FollowUp.id))
        .join(Rejection, FollowUp.rejection_id == Rejection.id)
        .where(
            Rejection.rejected_at >= start,
            Rejection.rejected_at < end,
            FollowUp.superseded_by.is_(None),
        )
        .group_by(FollowUp.severity)
    ).all()
    return {sev: cnt for sev, cnt in rows}
