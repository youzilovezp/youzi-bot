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

from sqlalchemy import func, or_, select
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
        return {"value": None, "numerator": 0, "denominator": 0, "note": "这段时间没有项目，不出数"}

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
        # docs/11 §3 其余口径（本轮补齐，窗口各按口径表）
        "in_hand_projects": in_hand_projects(session, start, end),
        "blocked_rounds_count": {"value": blocked_rounds_count(session, start, end)},
        "reject_issue_counts": reject_issue_counts(session, start, end),
        "dev_reject_counts": dev_reject_counts(session, start, end),
        "fix_duration": fix_duration(session, start, end),
        "rework_cycle": rework_cycle(session, start, end),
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
    #
    # 口径必须与团队层 dev_reject_counts 同源（docs/11 §3）：
    #   - 只算由验收打回生成的工单（join rejection），
    #     日常/手动补录、没有打回来源的工单不是「被打回」；
    #   - 事件队列按 rejection.rejected_at 落窗（不是 follow_up.created_at）。
    # 之前这里没 join rejection 也不限窗口，个人层比团队层多算 —— 同一个人
    # 看到两个数字（实测李四：团队 2 / 个人 3）。
    rejected_rows = []
    if my_assignment_ids:
        rejected_rows = session.execute(
            select(FollowUp, Rejection)
            .join(Rejection, FollowUp.rejection_id == Rejection.id)
            .where(
                FollowUp.origin_assignment_id.in_(my_assignment_ids),
                FollowUp.responsibility == "研发",
                FollowUp.superseded_by.is_(None),
                Rejection.rejected_at >= start,
                Rejection.rejected_at < end,
            )
            .order_by(Rejection.rejected_at, FollowUp.id)
        ).all()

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

    rej_project_names = {}
    rej_project_ids = {f.project_id for f, _rej in rejected_rows}
    if rej_project_ids:
        rej_project_names = {
            p.id: p.name
            for p in session.query(Project).filter(Project.id.in_(rej_project_ids))
        }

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
                "project_id": f.project_id,
                "project_name": rej_project_names.get(f.project_id),
                "rejected_at": rej.rejected_at.isoformat() if rej.rejected_at else None,
                "severity": f.severity,
                "status": f.status,
                "origin_assignment_id": f.origin_assignment_id,
            }
            for f, rej in rejected_rows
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
    - 「待验收」的轮次算不算验收总轮次？算，它已经是一次验收动作（已提交），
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
            "note": "这段时间没有项目，不出数",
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
      项目数」，在验中的项目不进分母（与一次通过率的分母不同，别混）。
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
            "note": "这段时间没有项目，不出数",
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


# ---------------------------------------------------------------------------
# 其余口径补齐（docs/11 §3）：在手项目数 / 研发被打回次数 / 修复时长 / 返工周期
# ---------------------------------------------------------------------------
def in_hand_projects(session: Session, start: datetime, end: datetime) -> dict:
    """在手项目数 = 期末（窗口止）仍在手的接手记录数。

    口径表公式：`count(assignment where ended_at is null)`，窗口是「时点值（期末）」。
    对任意窗口的「期末」= `end` 时刻仍在手：`assigned_at < end` 且
    `ended_at is null 或 ended_at > end`（窗口是半开区间 [start, end)）。

    手算对账（docs/11 §4.4）：B2、C1 的 ended_at is null → 2。
    """
    total = session.execute(
        select(func.count(DevAssignment.id)).where(
            DevAssignment.assigned_at < end,
            or_(DevAssignment.ended_at.is_(None), DevAssignment.ended_at > end),
        )
    ).scalar_one()
    return {"value": total}


def dev_reject_counts(session: Session, start: datetime, end: datetime) -> dict:
    """研发被打回次数（按研发分列），事件队列：rejection.rejected_at 落在 [start, end)。

    口径（docs/11 §3）：
    - 只算 `responsibility == '研发'`（责任分类先行：需求/环境/第三方单列，不进研发打回）。
    - 归属看 `origin_assignment_id`（转手后接手人不背前任轮次）→ 经 DevAssignment 找 dev。
    - 已作废行（superseded_by 非空）不计：纠错后按新记录重算。
    - 窗口按 rejection.rejected_at（与「打回问题数」同源），不是 follow_up.created_at。

    手算对账（docs/11 §4.4）：张三 1（FB1）／王五 1（FC1）／李四 0。
    """
    rows = session.execute(
        select(DevAssignment.dev_id, func.count(FollowUp.id))
        .join(Rejection, FollowUp.rejection_id == Rejection.id)
        .join(DevAssignment, FollowUp.origin_assignment_id == DevAssignment.id)
        .where(
            Rejection.rejected_at >= start,
            Rejection.rejected_at < end,
            FollowUp.responsibility == "研发",
            FollowUp.superseded_by.is_(None),
        )
        .group_by(DevAssignment.dev_id)
    ).all()

    by_dev: dict[str, int] = {}
    for dev_id, cnt in rows:
        user = session.get(User, dev_id)
        by_dev[user.name if user else dev_id] = cnt
    return {"value": sum(by_dev.values()), "by_dev": by_dev}


def _percentile(sorted_values: list[float], p: float) -> float:
    """分位数（线性插值，与 Postgres `percentile_cont` 同定义）。

    `sorted_values` 必须已升序。位置 `(n-1)*p`，落在相邻两值之间按比例插值。
    """
    if not sorted_values:
        raise ValueError("空样本没有分位数")
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (len(sorted_values) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = pos - lo
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac


def fix_duration(session: Session, start: datetime, end: datetime) -> dict:
    """修复时长 = median 与 P90(`resolved_at − created_at`)，按 severity 分列。

    口径（docs/11 §3）：
    - 窗口「期内关闭的问题」：`status == '已关闭'` 且 `resolved_at` 落在 [start, end)。
      （入窗按 resolved_at：公式的终点就是它；手算里 FC1/FC2 没有 verified_at 也在样本里。
      同时要求 status='已关闭'，避免撤销复验后状态回退的工单仍被算成已关闭。）
    - 已作废行（superseded_by 非空）不计。
    - 单位：天（秒数 ÷ 86400）。

    手算对账（docs/11 §4.4）：P0 2d；P1（3d、1d）median 2d；P2 1d。
    """
    rows = session.execute(
        select(FollowUp.severity, FollowUp.created_at, FollowUp.resolved_at).where(
            FollowUp.status == "已关闭",
            FollowUp.resolved_at.is_not(None),
            FollowUp.resolved_at >= start,
            FollowUp.resolved_at < end,
            FollowUp.superseded_by.is_(None),
        )
    ).all()

    by_sev: dict[str, list[float]] = {}
    for sev, created, resolved in rows:
        if created is None or resolved is None:
            continue
        by_sev.setdefault(sev, []).append((resolved - created).total_seconds() / 86400)

    out: dict[str, dict] = {}
    sample_size = 0
    for sev in sorted(by_sev):
        vals = sorted(by_sev[sev])
        out[sev] = {
            "median_days": round(_percentile(vals, 0.5), 2),
            "p90_days": round(_percentile(vals, 0.9), 2),
            "sample_size": len(vals),
        }
        sample_size += len(vals)

    if sample_size == 0:
        return {"by_severity": {}, "sample_size": 0, "note": "期内无已关闭问题"}
    return {"by_severity": out, "sample_size": sample_size}


def rework_cycle(session: Session, start: datetime, end: datetime) -> dict:
    """返工周期 = median(下一轮 submitted_at − rejection.rejected_at)。

    口径（docs/11 §3）：
    - 事件队列：`rejection.rejected_at` 落在 [start, end)。
    - 「下一轮」= 同项目 `round_no` 大于被打回那轮的最小一轮。
    - 没有下一轮的 rejection（最后一轮被打回后没再提交）不进样本。
    - 单位：天。样本为 0 时不出值（返回 note）。

    手算对账（docs/11 §4.4）：
        B: 02-16 → 02-25 = 9d；C: 03-03 → 03-10 = 7d；03-11 → 03-20 = 9d
        median([7, 9, 9]) = 9d
    """
    rows = session.execute(
        select(Rejection.rejected_at, TestRound.project_id, TestRound.round_no)
        .join(TestRound, Rejection.test_round_id == TestRound.id)
        .where(
            Rejection.rejected_at >= start,
            Rejection.rejected_at < end,
        )
    ).all()

    deltas: list[float] = []
    for rejected_at, project_id, round_no in rows:
        nxt = session.execute(
            select(TestRound.submitted_at)
            .where(
                TestRound.project_id == project_id,
                TestRound.round_no > round_no,
            )
            .order_by(TestRound.round_no)
            .limit(1)
        ).scalar_one_or_none()
        if nxt is None:
            continue
        deltas.append((nxt - rejected_at).total_seconds() / 86400)

    if not deltas:
        return {"value": None, "sample_size": 0, "note": "期内无返工样本"}
    deltas.sort()
    return {
        "value": round(_percentile(deltas, 0.5), 2),
        "sample_size": len(deltas),
    }
