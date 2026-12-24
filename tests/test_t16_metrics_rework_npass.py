"""返工率 + N 次内通过率：严格按 docs/11-caliber-v1.md §3 的口径实现。

每条断言都标注它对应口径表的哪一句（手算期望值取自 docs/11 §4.4）。
"""

from __future__ import annotations

import pytest
from datetime import datetime, timezone
from sqlalchemy import select

from pmtool.models import DevAssignment, Project, Rejection, TestRound, User
from pmtool.services import metrics

Q1_START = datetime(2026, 1, 1, tzinfo=timezone.utc)
Q1_END = datetime(2026, 4, 1, tzinfo=timezone.utc)  # 半开区间 [start, end)
EMPTY_START = datetime(2025, 1, 1, tzinfo=timezone.utc)
EMPTY_END = datetime(2025, 2, 1, tzinfo=timezone.utc)


def _dt(*args):
    return datetime(*args, tzinfo=timezone.utc)


@pytest.fixture()
def abc(db):
    """按 docs/11 §4.1–4.3 灌库：项目 A/B/C。

    - A：第 1 轮通过
    - B：第 1 轮打回（研发+需求两个问题），第 2 轮通过
    - C：第 1、2 轮打回（研发+环境），第 3 轮通过
    """
    pm = User(feishu_open_id="ou_pm_rn", name="张敏", role="product")
    lisi = User(feishu_open_id="ou_lisi_rn", name="李四", role="dev")
    zhangsan = User(feishu_open_id="ou_zs_rn", name="张三", role="dev")
    wangwu = User(feishu_open_id="ou_ww_rn", name="王五", role="dev")
    wangfang = User(feishu_open_id="ou_wf_rn", name="王芳", role="qa")
    db.add_all([pm, lisi, zhangsan, wangwu, wangfang])
    db.flush()

    def project(name):
        p = Project(name=name, pm_id=pm.id)
        db.add(p)
        db.flush()
        return p

    def assignment(proj, dev, assigned, ended=None):
        a = DevAssignment(
            project_id=proj.id, dev_id=dev.id, role="主责",
            assigned_at=assigned, ended_at=ended,
        )
        db.add(a)
        db.flush()
        return a

    def rnd(proj, a, no, submitted, result):
        r = TestRound(
            project_id=proj.id, assignment_id=a.id, round_no=no,
            submitted_at=submitted, tester_id=wangfang.id, result=result,
        )
        db.add(r)
        db.flush()
        return r

    # A：一次通过
    pa = project("官网改版")
    a1 = assignment(pa, lisi, _dt(2026, 1, 5), _dt(2026, 1, 20))
    rnd(pa, a1, 1, _dt(2026, 1, 8), "通过")

    # B：打回 1 次 + 转手
    pb = project("订单系统重构")
    b1 = assignment(pb, zhangsan, _dt(2026, 2, 1), _dt(2026, 2, 20))
    b2 = assignment(pb, lisi, _dt(2026, 2, 20))
    br1 = rnd(pb, b1, 1, _dt(2026, 2, 15), "打回")
    rb1 = Rejection(
        test_round_id=br1.id, rejected_at=_dt(2026, 2, 16),
        rejected_by=wangfang.id, reason_category="功能缺陷",
    )
    db.add(rb1)
    db.flush()
    rnd(pb, b2, 2, _dt(2026, 2, 25), "通过")

    # C：打回 2 次，第 3 轮通过
    pc = project("数据看板")
    c1 = assignment(pc, wangwu, _dt(2026, 3, 1))
    cr1 = rnd(pc, c1, 1, _dt(2026, 3, 2), "打回")
    cr2 = rnd(pc, c1, 2, _dt(2026, 3, 10), "打回")
    cr3 = rnd(pc, c1, 3, _dt(2026, 3, 20), "通过")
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

    db.commit()
    return {"pm": pm, "lisi": lisi, "zhangsan": zhangsan, "wangwu": wangwu}


# ---------------------------------------------------------------------------
# 返工率
# ---------------------------------------------------------------------------
def test_rework_rate_matches_hand_calc(db, abc):
    """docs/11 §4.4：返工率 = 打回 3 ÷ 总轮次 6 = 50%。"""
    got = metrics.rework_rate(db, Q1_START, Q1_END)
    assert got["numerator"] == 3, "打回轮次：B-r1、C-r1、C-r2"
    assert got["denominator"] == 6, "验收总轮次：A-r1、B-r1、B-r2、C-r1、C-r2、C-r3"
    assert got["value"] == pytest.approx(0.5, abs=0.0001)


def test_rework_rate_is_round_dimension_not_project_dimension(db, abc):
    """口径表 §3：返工率是轮次维度，≠ 1 − 一次通过率。

    本例里 C 项目被打回 2 次：一次通过率口径下它只算 1 个项目（1/3 = 33.3%），
    但返工率口径下它占 2 个打回轮次。两者互不推导。
    """
    rework = metrics.rework_rate(db, Q1_START, Q1_END)
    first_pass = metrics.first_pass_rate(db, Q1_START, Q1_END)
    assert rework["value"] == pytest.approx(0.5)
    assert first_pass["value"] == pytest.approx(1 / 3, abs=0.001)
    assert rework["value"] != pytest.approx(1 - first_pass["value"], abs=0.001)


def test_rework_rate_empty_window_returns_no_value(db, abc):
    """分母为 0 时不出值（显示「—」），不能返回 0 或除零崩。"""
    got = metrics.rework_rate(db, EMPTY_START, EMPTY_END)
    assert got["value"] is None
    assert got["denominator"] == 0
    assert "note" in got


def test_rework_rate_counts_pending_rounds_in_denominator(db, abc):
    """「待验收」的轮次已是一次验收动作，计入分母；分子只算「打回」。"""
    pa = db.execute(select(Project).where(Project.name == "官网改版")).scalar_one()
    a1 = db.execute(
        select(DevAssignment).where(DevAssignment.project_id == pa.id)
    ).scalars().first()
    db.add(TestRound(
        project_id=pa.id, assignment_id=a1.id, round_no=2,
        submitted_at=_dt(2026, 1, 25), result="待验收",
    ))
    db.commit()

    got = metrics.rework_rate(db, Q1_START, Q1_END)
    assert got["denominator"] == 7, "待验收轮次算进验收总轮次"
    assert got["numerator"] == 3, "待验收不算打回"


# ---------------------------------------------------------------------------
# N 次内通过率
# ---------------------------------------------------------------------------
def test_within_n_pass_rate_n2_matches_hand_calc(db, abc):
    """docs/11 §4.4：N=2 → A(1轮)、B(2轮) = 2；已通过 3 → 66.7%。"""
    got = metrics.within_n_pass_rate(db, Q1_START, Q1_END, 2)
    assert got["numerator"] == 2
    assert got["denominator"] == 3
    assert got["value"] == pytest.approx(2 / 3, abs=0.001)


def test_within_n_pass_rate_n3_matches_hand_calc(db, abc):
    """docs/11 §4.4：N=3 → A、B、C 全在内 → 100%。"""
    got = metrics.within_n_pass_rate(db, Q1_START, Q1_END, 3)
    assert got["numerator"] == 3
    assert got["denominator"] == 3
    assert got["value"] == pytest.approx(1.0, abs=0.0001)


def test_within_n_pass_rate_denominator_excludes_unpassed_project(db, abc):
    """口径表 §3：分母是「期内已通过项目数」，在验中的项目不进分母。

    加一个只提交了第 1 轮、还没通过的项目 D（首次提交日在期内）。
    """
    pm = abc["pm"]
    pd = Project(name="在验中的项目", pm_id=pm.id)
    db.add(pd)
    db.flush()
    d1 = DevAssignment(
        project_id=pd.id, dev_id=abc["lisi"].id, role="主责",
        assigned_at=_dt(2026, 3, 25), ended_at=None,
    )
    db.add(d1)
    db.flush()
    db.add(TestRound(
        project_id=pd.id, assignment_id=d1.id, round_no=1,
        submitted_at=_dt(2026, 3, 28), result="待验收",
    ))
    db.commit()

    got = metrics.within_n_pass_rate(db, Q1_START, Q1_END, 3)
    assert got["denominator"] == 3, "在验中的项目不进分母"
    assert got["numerator"] == 3

    # 对照：一次通过率的分母**要**包含它（有 round_no=1 就算）
    first_pass = metrics.first_pass_rate(db, Q1_START, Q1_END)
    assert first_pass["denominator"] == 4, "一次通过率的分母含在验中项目（口径表 §4.6）"


def test_within_n_pass_rate_empty_window(db, abc):
    got = metrics.within_n_pass_rate(db, EMPTY_START, EMPTY_END, 2)
    assert got["value"] is None
    assert got["denominator"] == 0


def test_within_n_pass_rate_rejects_invalid_n(db, abc):
    with pytest.raises(ValueError):
        metrics.within_n_pass_rate(db, Q1_START, Q1_END, 0)


# ---------------------------------------------------------------------------
# 汇总载荷
# ---------------------------------------------------------------------------
def test_team_metrics_includes_new_metrics(db, abc):
    """看板汇总里要同时带上返工率与 N=2/N=3 的 N 次内通过率。"""
    got = metrics.team_metrics(db, Q1_START, Q1_END)
    assert got["rework_rate"]["value"] == pytest.approx(0.5)
    assert got["within_n_pass_rate"]["n2"]["value"] == pytest.approx(2 / 3, abs=0.001)
    assert got["within_n_pass_rate"]["n3"]["value"] == pytest.approx(1.0)
    assert got["caliber_version"] == "v1", "口径版本要跟着指标一起返回"


def test_team_metrics_keeps_existing_three_core_metrics(db, abc):
    """新增指标不能挤掉原来的三个核心指标。"""
    got = metrics.team_metrics(db, Q1_START, Q1_END)
    assert got["assignment_count"]["value"] == 4
    assert got["first_pass_rate"]["value"] == pytest.approx(1 / 3, abs=0.001)
    assert got["avg_acceptance_rounds"]["value"] == pytest.approx(2.0)
