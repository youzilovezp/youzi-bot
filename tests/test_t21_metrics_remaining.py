"""其余冻结口径：在手项目数 / 研发被打回次数 / 修复时长 / 返工周期。

严格按 docs/11-caliber-v1.md §3 的公式 + §4.4 的手算期望值。
另覆盖口径边界：时点值（期末）语义、已作废行不计、责任分类先行、无样本不出值。
"""

from __future__ import annotations

import pytest
from datetime import datetime, timezone

from pmtool.models import (
    DevAssignment,
    FollowUp,
    Project,
    Rejection,
    TestRound,
    User,
)
from pmtool.services import metrics

Q1_START = datetime(2026, 1, 1, tzinfo=timezone.utc)
Q1_END = datetime(2026, 4, 1, tzinfo=timezone.utc)  # 半开区间 [start, end)
EMPTY_START = datetime(2025, 1, 1, tzinfo=timezone.utc)
EMPTY_END = datetime(2025, 2, 1, tzinfo=timezone.utc)


def _dt(*args):
    return datetime(*args, tzinfo=timezone.utc)


@pytest.fixture()
def abc(db):
    """docs/11 §4.1–4.3 的示例数据（A 一次通过 / B 打回 1 次 / C 打回 2 次）。"""
    pm = User(feishu_open_id="ou_pm_mr", name="张敏", role="product")
    lisi = User(feishu_open_id="ou_lisi_mr", name="李四", role="dev")
    zhangsan = User(feishu_open_id="ou_zs_mr", name="张三", role="dev")
    wangwu = User(feishu_open_id="ou_ww_mr", name="王五", role="dev")
    wangfang = User(feishu_open_id="ou_wf_mr", name="王芳", role="qa")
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
    db.add(FollowUp(
        title="订单状态机死锁", project_id=pb.id, rejection_id=rb1.id,
        severity="P0", status="已关闭", assignee_id=zhangsan.id,
        responsibility="研发", origin_assignment_id=b1.id,
        created_at=_dt(2026, 2, 16), resolved_at=_dt(2026, 2, 18),
        verified_at=_dt(2026, 2, 19),
    ))
    db.add(FollowUp(
        title="需求文档缺字段", project_id=pb.id, rejection_id=rb1.id,
        severity="P2", status="已关闭",
        responsibility="需求", origin_assignment_id=b1.id,
        created_at=_dt(2026, 2, 16), resolved_at=_dt(2026, 2, 17),
        verified_at=_dt(2026, 2, 18),
    ))
    rnd(pb, b2, 2, _dt(2026, 2, 25), "通过")

    # C：打回 2 次，第 3 轮通过
    pc = project("数据看板")
    c1 = assignment(pc, wangwu, _dt(2026, 3, 1))
    cr1 = rnd(pc, c1, 1, _dt(2026, 3, 2), "打回")
    cr2 = rnd(pc, c1, 2, _dt(2026, 3, 10), "打回")
    rnd(pc, c1, 3, _dt(2026, 3, 20), "通过")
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
    db.commit()
    return {
        "pm": pm, "lisi": lisi, "zhangsan": zhangsan, "wangwu": wangwu,
        "pa": pa, "pb": pb, "pc": pc, "a1": a1, "b1": b1, "b2": b2, "c1": c1,
    }


# ---------------------------------------------------------------------------
# 在手项目数
# ---------------------------------------------------------------------------
def test_in_hand_projects_matches_hand_calc(db, abc):
    """docs/11 §4.4：在手项目数（期末）= B2、C1 = 2。"""
    got = metrics.in_hand_projects(db, Q1_START, Q1_END)
    assert got["value"] == 2


def test_in_hand_is_as_of_window_end(db, abc):
    """时点值是「窗口止」那一刻：之后才结束的接手也算在期末在手。"""
    pb = abc["pb"]
    late = DevAssignment(
        project_id=pb.id, dev_id=abc["lisi"].id, role="协作",
        assigned_at=_dt(2026, 6, 1), ended_at=_dt(2026, 9, 1),
    )
    db.add(late)
    db.flush()
    # 对 Q1 期末（2026-04-01）来说它还没接手 → 不算
    assert metrics.in_hand_projects(db, Q1_START, Q1_END)["value"] == 2
    # 对 Q3 期末（2026-10-01）来说它已经结束了 → 不算；Q2 期末（2026-07-01）在办 → 算
    q2_end = _dt(2026, 7, 1)
    assert metrics.in_hand_projects(db, _dt(2026, 4, 1), q2_end)["value"] == 3


def test_in_hand_projects_empty_window(db, abc):
    assert metrics.in_hand_projects(db, EMPTY_START, EMPTY_END)["value"] == 0


# ---------------------------------------------------------------------------
# 研发被打回次数
# ---------------------------------------------------------------------------
def test_dev_reject_counts_matches_hand_calc(db, abc):
    """docs/11 §4.4：张三 1（FB1）／王五 1（FC1）／李四 0；FB2 需求、FC2 环境不计。"""
    got = metrics.dev_reject_counts(db, Q1_START, Q1_END)
    assert got["value"] == 2
    assert got["by_dev"].get("张三") == 1
    assert got["by_dev"].get("王五") == 1
    assert got["by_dev"].get("李四", 0) == 0


def test_dev_reject_counts_excludes_superseded(db, abc):
    """已作废行（superseded_by 非空）不计：纠错后只看新记录。"""
    db.add(FollowUp(
        title="被纠错掉的旧记录", project_id=abc["pb"].id,
        severity="P0", status="已关闭",
        responsibility="研发", origin_assignment_id=abc["b1"].id,
        created_at=_dt(2026, 2, 16),
        superseded_by="newer-row",
    ))
    db.flush()
    got = metrics.dev_reject_counts(db, Q1_START, Q1_END)
    assert got["value"] == 2
    assert got["by_dev"].get("张三") == 1


def test_dev_reject_counts_empty_window(db, abc):
    got = metrics.dev_reject_counts(db, EMPTY_START, EMPTY_END)
    assert got["value"] == 0
    assert got["by_dev"] == {}


# ---------------------------------------------------------------------------
# 修复时长
# ---------------------------------------------------------------------------
def test_fix_duration_matches_hand_calc(db, abc):
    """docs/11 §4.4：P0 2d；P1（3d、1d）median 2d；P2 1d。"""
    got = metrics.fix_duration(db, Q1_START, Q1_END)
    assert got["sample_size"] == 4
    by = got["by_severity"]
    assert by["P0"]["median_days"] == pytest.approx(2.0)
    assert by["P0"]["sample_size"] == 1
    assert by["P1"]["median_days"] == pytest.approx(2.0)
    assert by["P1"]["sample_size"] == 2
    assert by["P2"]["median_days"] == pytest.approx(1.0)
    assert by["P2"]["sample_size"] == 1


def test_fix_duration_p90_linear_interpolation(db, abc):
    """P90 用线性插值（与 percentile_cont 同定义）：P1 样本 [1, 3] → 1+0.9*(3-1)=2.8。"""
    got = metrics.fix_duration(db, Q1_START, Q1_END)
    by = got["by_severity"]
    assert by["P0"]["p90_days"] == pytest.approx(2.0)
    assert by["P1"]["p90_days"] == pytest.approx(2.8)
    assert by["P2"]["p90_days"] == pytest.approx(1.0)


def test_fix_duration_excludes_unclosed_and_superseded(db, abc):
    """窗口是「期内关闭的问题」：待确认的不进样本；已作废行不计。"""
    pb = abc["pb"]
    db.add(FollowUp(
        title="还在待确认", project_id=pb.id, severity="P0", status="待确认",
        responsibility="研发", origin_assignment_id=abc["b1"].id,
        created_at=_dt(2026, 2, 20), resolved_at=_dt(2026, 2, 22),
    ))
    db.add(FollowUp(
        title="被纠错的旧行", project_id=pb.id, severity="P0", status="已关闭",
        responsibility="研发", origin_assignment_id=abc["b1"].id,
        created_at=_dt(2026, 2, 16), resolved_at=_dt(2026, 2, 16),
        superseded_by="newer-row",
    ))
    db.flush()
    got = metrics.fix_duration(db, Q1_START, Q1_END)
    assert got["sample_size"] == 4
    assert got["by_severity"]["P0"]["median_days"] == pytest.approx(2.0)


def test_fix_duration_empty_window(db, abc):
    got = metrics.fix_duration(db, EMPTY_START, EMPTY_END)
    assert got["sample_size"] == 0
    assert got["by_severity"] == {}
    assert got.get("note")


# ---------------------------------------------------------------------------
# 返工周期
# ---------------------------------------------------------------------------
def test_rework_cycle_matches_hand_calc(db, abc):
    """docs/11 §4.4：B 9d、C 7d/9d → median([7,9,9]) = 9d。"""
    got = metrics.rework_cycle(db, Q1_START, Q1_END)
    assert got["value"] == pytest.approx(9.0)
    assert got["sample_size"] == 3


def test_rework_cycle_skips_rejection_without_next_round(db, abc):
    """最后一轮被打回、之后没再提交 → 没有「下一轮」，不进样本。"""
    pc = abc["pc"]
    c1 = abc["c1"]
    last = TestRound(
        project_id=pc.id, assignment_id=c1.id, round_no=4,
        submitted_at=_dt(2026, 3, 25), result="打回",
    )
    db.add(last)
    db.flush()
    db.add(Rejection(
        test_round_id=last.id, rejected_at=_dt(2026, 3, 26),
        reason_category="功能缺陷",
    ))
    db.flush()
    got = metrics.rework_cycle(db, Q1_START, Q1_END)
    assert got["sample_size"] == 3, "无下一轮的 rejection 不入样"
    assert got["value"] == pytest.approx(9.0)


def test_rework_cycle_empty_window(db, abc):
    got = metrics.rework_cycle(db, EMPTY_START, EMPTY_END)
    assert got["value"] is None
    assert got["sample_size"] == 0
    assert got.get("note")


# ---------------------------------------------------------------------------
# team_metrics 汇总
# ---------------------------------------------------------------------------
def test_team_metrics_includes_remaining_caliber(db, abc):
    """汇总载荷要带上全部新指标，且口径版本跟着返回。"""
    got = metrics.team_metrics(db, Q1_START, Q1_END)
    assert got["caliber_version"] == "v1"
    assert got["in_hand_projects"]["value"] == 2
    assert got["blocked_rounds_count"]["value"] == 3
    assert got["reject_issue_counts"]["P0"] == 1
    assert got["reject_issue_counts"]["P1"] == 2
    assert got["reject_issue_counts"]["P2"] == 1
    assert got["dev_reject_counts"]["value"] == 2
    assert got["fix_duration"]["sample_size"] == 4
    assert got["rework_cycle"]["value"] == pytest.approx(9.0)


def test_team_metrics_keeps_existing_fields(db, abc):
    """新指标不能挤掉原有 5 个团队层指标。"""
    got = metrics.team_metrics(db, Q1_START, Q1_END)
    assert got["assignment_count"]["value"] == 4
    assert got["first_pass_rate"]["value"] == pytest.approx(1 / 3, abs=0.001)
    assert got["avg_acceptance_rounds"]["value"] == pytest.approx(2.0)
    assert got["rework_rate"]["value"] == pytest.approx(0.5)
    assert got["within_n_pass_rate"]["n2"]["value"] == pytest.approx(2 / 3, abs=0.001)
    assert got["within_n_pass_rate"]["n3"]["value"] == pytest.approx(1.0)
