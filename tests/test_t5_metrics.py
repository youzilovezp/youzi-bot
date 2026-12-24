"""T5 验收测试：看板 v1 三个指标与 T0 手算对账一致。

对账基准：docs/11-caliber-v1.md 第 4 节（3 个示例项目，2026-Q1）。
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.models import (  # noqa: E402
    DevAssignment,
    FollowUp,
    FollowUpEvent,
    Project,
    Rejection,
    TestRound,
    User,
)
from pmtool.services import metrics  # noqa: E402

Q1_START = datetime(2026, 1, 1, tzinfo=timezone.utc)
Q1_END = datetime(2026, 4, 1, tzinfo=timezone.utc)  # 半开区间 [start, end)


def _dt(y, m, d):
    return datetime(y, m, d, tzinfo=timezone.utc)


@pytest.fixture()
def seed_abc(db):
    """按 T0 第 4 节的示例数据灌库：项目 A/B/C + 人员。"""
    pm = User(feishu_open_id="ou_pm", name="张敏", role="product")
    lisi = User(feishu_open_id="ou_lisi", name="李四", role="dev")
    zhangsan = User(feishu_open_id="ou_zs", name="张三", role="dev")
    wangwu = User(feishu_open_id="ou_ww", name="王五", role="dev")
    wangfang = User(feishu_open_id="ou_wf", name="王芳", role="qa")
    db.add_all([pm, lisi, zhangsan, wangwu, wangfang])
    db.flush()

    # ---- 项目 A：一次通过 ----
    pa = Project(name="官网改版", pm_id=pm.id)
    db.add(pa)
    db.flush()
    a1 = DevAssignment(
        project_id=pa.id, dev_id=lisi.id, role="主责",
        assigned_at=_dt(2026, 1, 5), ended_at=_dt(2026, 1, 20),
    )
    db.add(a1)
    db.flush()
    db.add(TestRound(
        project_id=pa.id, assignment_id=a1.id, round_no=1,
        submitted_at=_dt(2026, 1, 8), tester_id=wangfang.id, result="通过",
    ))

    # ---- 项目 B：打回 1 次（研发责任）+ 中途转手 ----
    pb = Project(name="订单系统重构", pm_id=pm.id)
    db.add(pb)
    db.flush()
    b1 = DevAssignment(
        project_id=pb.id, dev_id=zhangsan.id, role="主责",
        assigned_at=_dt(2026, 2, 1), ended_at=_dt(2026, 2, 20),
    )
    b2 = DevAssignment(
        project_id=pb.id, dev_id=lisi.id, role="主责",
        assigned_at=_dt(2026, 2, 20), ended_at=None,
    )
    db.add_all([b1, b2])
    db.flush()
    br1 = TestRound(
        project_id=pb.id, assignment_id=b1.id, round_no=1,
        submitted_at=_dt(2026, 2, 15), tester_id=wangfang.id, result="打回",
    )
    db.add(br1)
    db.flush()
    rb1 = Rejection(
        test_round_id=br1.id, rejected_at=_dt(2026, 2, 16),
        rejected_by=wangfang.id, reason_category="功能缺陷",
    )
    db.add(rb1)
    db.flush()
    # FB1: 研发责任，origin=B1（张三），P0
    db.add(FollowUp(
        title="订单状态机死锁", project_id=pb.id, rejection_id=rb1.id,
        severity="P0", status="已关闭", assignee_id=zhangsan.id,
        responsibility="研发", origin_assignment_id=b1.id,
        created_at=_dt(2026, 2, 16), resolved_at=_dt(2026, 2, 18),
        verified_at=_dt(2026, 2, 19),
    ))
    # FB2: 需求责任，origin=B1，P2（不计入研发打回）
    db.add(FollowUp(
        title="需求文档缺字段", project_id=pb.id, rejection_id=rb1.id,
        severity="P2", status="已关闭",
        responsibility="需求", origin_assignment_id=b1.id,
        created_at=_dt(2026, 2, 16), resolved_at=_dt(2026, 2, 17),
        verified_at=_dt(2026, 2, 18),
    ))
    db.add(TestRound(
        project_id=pb.id, assignment_id=b2.id, round_no=2,
        submitted_at=_dt(2026, 2, 25), tester_id=wangfang.id, result="通过",
    ))

    # ---- 项目 C：打回 2 次，第 3 轮通过 ----
    pc = Project(name="数据看板", pm_id=pm.id)
    db.add(pc)
    db.flush()
    c1 = DevAssignment(
        project_id=pc.id, dev_id=wangwu.id, role="主责",
        assigned_at=_dt(2026, 3, 1), ended_at=None,
    )
    db.add(c1)
    db.flush()
    cr1 = TestRound(
        project_id=pc.id, assignment_id=c1.id, round_no=1,
        submitted_at=_dt(2026, 3, 2), tester_id=wangfang.id, result="打回",
    )
    cr2 = TestRound(
        project_id=pc.id, assignment_id=c1.id, round_no=2,
        submitted_at=_dt(2026, 3, 10), tester_id=wangfang.id, result="打回",
    )
    cr3 = TestRound(
        project_id=pc.id, assignment_id=c1.id, round_no=3,
        submitted_at=_dt(2026, 3, 20), tester_id=wangfang.id, result="通过",
    )
    db.add_all([cr1, cr2, cr3])
    db.flush()

    rc1 = Rejection(
        test_round_id=cr1.id, rejected_at=_dt(2026, 3, 3),
        rejected_by=wangfang.id, reason_category="功能缺陷",
    )
    rc2 = Rejection(
        test_round_id=cr2.id, rejected_at=_dt(2026, 3, 11),
        rejected_by=wangfang.id, reason_category="环境问题",
    )
    db.add_all([rc1, rc2])
    db.flush()

    db.add(FollowUp(
        title="看板查询慢", project_id=pc.id, rejection_id=rc1.id,
        severity="P1", status="已关闭", assignee_id=wangwu.id,
        responsibility="研发", origin_assignment_id=c1.id,
        created_at=_dt(2026, 3, 3), resolved_at=_dt(2026, 3, 6),
    ))
    db.add(FollowUp(
        title="测试环境数据缺失", project_id=pc.id, rejection_id=rc2.id,
        severity="P1", status="已关闭", assignee_id=wangwu.id,
        responsibility="环境", origin_assignment_id=c1.id,
        created_at=_dt(2026, 3, 11), resolved_at=_dt(2026, 3, 12),
    ))
    db.flush()

    return {
        "pm": pm, "lisi": lisi, "zhangsan": zhangsan, "wangwu": wangwu,
        "wangfang": wangfang, "projects": [pa, pb, pc], "b1": b1, "b2": b2,
        "c1": c1, "a1": a1,
    }


# ---------------------------------------------------------------------------
# 核心三指标对账
# ---------------------------------------------------------------------------
def test_assignment_count_matches_hand_calc(db, seed_abc):
    """接手数 = 4；按人 李四2 / 张三1 / 王五1。"""
    got = metrics.assignment_count(db, Q1_START, Q1_END)
    assert got["value"] == 4
    assert got["by_dev"]["李四"] == 2
    assert got["by_dev"]["张三"] == 1
    assert got["by_dev"]["王五"] == 1


def test_first_pass_rate_matches_hand_calc(db, seed_abc):
    """一次通过率 = 1/3 ≈ 33.3%。"""
    got = metrics.first_pass_rate(db, Q1_START, Q1_END)
    assert got["numerator"] == 1
    assert got["denominator"] == 3
    assert got["value"] == pytest.approx(0.3333, abs=0.001)


def test_avg_acceptance_rounds_matches_hand_calc(db, seed_abc):
    """平均验收轮次 = (1+2+3)/3 = 2.0。"""
    got = metrics.avg_acceptance_rounds(db, Q1_START, Q1_END)
    assert got["value"] == pytest.approx(2.0, abs=0.001)
    assert got["sample_size"] == 3


def test_team_metrics_payload_has_caliber_and_time(db, seed_abc):
    """看板必须带口径版本与计算时间。"""
    got = metrics.team_metrics(db, Q1_START, Q1_END)
    assert got["caliber_version"] == "v1"
    assert "computed_at" in got
    assert got["assignment_count"]["value"] == 4


# ---------------------------------------------------------------------------
# 个人层：不出比率、不排名
# ---------------------------------------------------------------------------
def test_personal_facts_no_ratio_fields(db, seed_abc):
    """个人层返回体里不能出现任何比率/排名类字段名。"""
    got = metrics.personal_facts(db, seed_abc["lisi"].id, Q1_START, Q1_END)
    flat_keys = set(got.keys())
    for k in ("rate", "ratio", "percent", "rank", "ranking", "score", "pass_rate"):
        assert k not in flat_keys, f"个人层不应出现比率/排名键 {k}"
    # 嵌套的 counts 也只应放原始计数
    for k in got["counts"]:
        assert not any(x in k for x in ("rate", "ratio", "percent", "rank"))


def test_personal_facts_attribution_by_origin(db, seed_abc):
    """李四不背前任张三的打回（归属看 origin_assignment_id）。"""
    got = metrics.personal_facts(db, seed_abc["lisi"].id, Q1_START, Q1_END)
    assert got["counts"]["assignments"] == 2  # A1 + B2
    assert got["counts"]["rejects_attributed"] == 0
    assert got["counts"]["in_hand"] == 1  # B2 在办

    # 张三背 1 次（FB1 origin=B1）
    zs = metrics.personal_facts(db, seed_abc["zhangsan"].id, Q1_START, Q1_END)
    assert zs["counts"]["rejects_attributed"] == 1
    item = zs["rejected_items"][0]
    assert item["project_name"] == "订单系统重构"
    assert item["rejected_at"]

    # 王五背 1 次（FC1 origin=C1，FC2 是环境责任不计）
    ww = metrics.personal_facts(db, seed_abc["wangwu"].id, Q1_START, Q1_END)
    assert ww["counts"]["rejects_attributed"] == 1


def test_personal_facts_small_sample_flag(db, seed_abc):
    """个人期内项目 < 5 → 标 small_sample。"""
    got = metrics.personal_facts(db, seed_abc["lisi"].id, Q1_START, Q1_END)
    assert got["small_sample"] is True


def test_personal_rejects_match_team_caliber(db, seed_abc):
    """个人层「归属打回」只算由验收打回生成的工单，且按 rejected_at 入窗。

    之前个人层没 join rejection 也不限窗口：不是打回来源的日常工单被算成
    「被打回」，同一个研发在度量页看到两个不同的数字（实测李四 团队 2 / 个人 3）。
    """
    zhangsan = seed_abc["zhangsan"]
    b1 = seed_abc["b1"]
    pb = seed_abc["projects"][1]

    # 没有 rejection 的日常工单：不是「被打回」，两边都不该算
    db.add(
        FollowUp(
            title="日常补录的问题",
            project_id=pb.id,
            severity="P2",
            status="待处理",
            responsibility="研发",
            origin_assignment_id=b1.id,
            created_at=_dt(2026, 2, 20),
        )
    )
    # 有 rejection 但打回时间在窗口外：Q1 口径里也不该算
    rnd = TestRound(
        project_id=pb.id,
        assignment_id=b1.id,
        round_no=5,
        submitted_at=_dt(2026, 5, 1),
        tester_id=seed_abc["wangfang"].id,
        result="打回",
    )
    db.add(rnd)
    db.flush()
    late_rej = Rejection(
        test_round_id=rnd.id,
        rejected_at=_dt(2026, 5, 2),
        rejected_by=seed_abc["wangfang"].id,
        reason_category="功能缺陷",
    )
    db.add(late_rej)
    db.flush()
    db.add(
        FollowUp(
            title="窗口外打回的问题",
            project_id=pb.id,
            rejection_id=late_rej.id,
            severity="P1",
            status="待处理",
            responsibility="研发",
            origin_assignment_id=b1.id,
            created_at=_dt(2026, 5, 2),
        )
    )
    db.flush()

    personal = metrics.personal_facts(db, zhangsan.id, Q1_START, Q1_END)
    team = metrics.dev_reject_counts(db, Q1_START, Q1_END)
    assert personal["counts"]["rejects_attributed"] == 1
    assert team["by_dev"].get("张三") == 1
    assert [i["title"] for i in personal["rejected_items"]] == ["订单状态机死锁"]


def test_personal_facts_contains_fact_rows(db, seed_abc):
    """个人层给的是可下钻的事实清单。"""
    got = metrics.personal_facts(db, seed_abc["lisi"].id, Q1_START, Q1_END)
    assert len(got["facts"]) == 2
    names = {f["project_name"] for f in got["facts"]}
    assert names == {"官网改版", "订单系统重构"}
    b2_fact = next(f for f in got["facts"] if f["project_name"] == "订单系统重构")
    assert b2_fact["rounds"][0]["round_no"] == 2


# ---------------------------------------------------------------------------
# 边界：在验中的项目
# ---------------------------------------------------------------------------
def test_in_progress_project_in_denominator_not_avg(db, seed_abc):
    """在验中项目：进一次通过率分母，不进平均验收轮次（docs/11 4.6）。"""
    wf = seed_abc["wangfang"]
    pm = seed_abc["pm"]
    pd = Project(name="在验中项目", pm_id=pm.id)
    db.add(pd)
    db.flush()
    d1 = DevAssignment(
        project_id=pd.id, dev_id=seed_abc["lisi"].id, role="主责",
        assigned_at=_dt(2026, 3, 5), ended_at=None,
    )
    db.add(d1)
    db.flush()
    db.add(TestRound(
        project_id=pd.id, assignment_id=d1.id, round_no=1,
        submitted_at=_dt(2026, 3, 6), tester_id=wf.id, result="待验收",
    ))
    db.flush()

    fr = metrics.first_pass_rate(db, Q1_START, Q1_END)
    assert fr["denominator"] == 4  # 分母多了它
    assert fr["numerator"] == 1    # 分子不变

    avg = metrics.avg_acceptance_rounds(db, Q1_START, Q1_END)
    assert avg["sample_size"] == 3  # 平均值样本不变
    assert avg["value"] == pytest.approx(2.0, abs=0.001)


def test_empty_window_returns_null_not_zero(db):
    """分母 0 不出值（显示「—」），不是 0%。"""
    got = metrics.first_pass_rate(db, Q1_START, Q1_END)
    assert got["value"] is None
    assert got["denominator"] == 0


# ---------------------------------------------------------------------------
# reopen_count 派生
# ---------------------------------------------------------------------------
def test_reopen_count_is_derived_from_events(db):
    """reopen_count 从 follow_up_event 数，不落库。"""
    user = User(feishu_open_id="ou_x", name="某研发", role="dev")
    db.add(user)
    db.flush()
    proj = Project(name="P", pm_id=user.id)
    db.add(proj)
    db.flush()
    fu = FollowUp(title="工单", project_id=proj.id)
    db.add(fu)
    db.flush()
    for i in range(2):
        db.add(FollowUpEvent(follow_up_id=fu.id, type="复验不通过", actor_id=user.id))
    db.add(FollowUpEvent(follow_up_id=fu.id, type="状态转移", actor_id=user.id))
    db.flush()

    # 模型上不存在 reopen_count 列
    assert not hasattr(FollowUp, "reopen_count")
    assert "reopen_count" not in FollowUp.__table__.columns

    counts = metrics.reopen_counts(db, [fu.id])
    assert counts[fu.id] == 2


# ---------------------------------------------------------------------------
# v2 口径（先实现备查）
# ---------------------------------------------------------------------------
def test_blocked_rounds_count(db, seed_abc):
    """被打回轮次 = 3（B-r1、C-r1、C-r2）。"""
    assert metrics.blocked_rounds_count(db, Q1_START, Q1_END) == 3


def test_reject_issue_counts_by_severity(db, seed_abc):
    """打回问题数按 severity：P0=1 / P1=2 / P2=1。"""
    got = metrics.reject_issue_counts(db, Q1_START, Q1_END)
    assert got.get("P0") == 1
    assert got.get("P1") == 2
    assert got.get("P2") == 1
