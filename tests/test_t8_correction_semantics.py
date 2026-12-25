"""纠错（superseded_by）后的口径一致性测试。

审计员发现的三个真问题（已修，这里锁死）：
1. 纠错后指标不重算，指标必须按新记录算（docs/01 3.5）
2. 纠错把计数翻倍，原行与克隆行都被计入
3. 纠错能绕过状态机，纠错不得接受 status/result
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.models import (  # noqa: E402
    DevAssignment,
    FollowUp,
    Project,
    Rejection,
    TestRound,
    User,
)
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services import metrics  # noqa: E402
from pmtool.services import permissions as perm  # noqa: E402

Q1_START = datetime(2026, 1, 1, tzinfo=timezone.utc)
Q1_END = datetime(2026, 4, 1, tzinfo=timezone.utc)


def _dt(y, m, d):
    return datetime(y, m, d, tzinfo=timezone.utc)


@pytest.fixture()
def world(db):
    """一个项目：第一轮打回，登记 1 条 P0 研发责任的问题（origin=张三的接手）。"""
    pm = User(feishu_open_id="ou_c_pm", name="张敏", role="product")
    dev = User(feishu_open_id="ou_c_dev", name="张三", role="dev")
    qa = User(feishu_open_id="ou_c_qa", name="王芳", role="qa")
    lead = User(feishu_open_id="ou_c_lead", name="李总", role="admin")
    db.add_all([pm, dev, qa, lead])
    db.flush()

    proj = Project(name="纠错测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    asg = DevAssignment(
        project_id=proj.id, dev_id=dev.id, role="主责", assigned_at=_dt(2026, 2, 1)
    )
    db.add(asg)
    db.flush()

    rnd = TestRound(
        project_id=proj.id, assignment_id=asg.id, round_no=1,
        submitted_at=_dt(2026, 2, 15), tester_id=qa.id, result="待验收",
    )
    db.add(rnd)
    db.flush()
    rej = Rejection(
        test_round_id=rnd.id, rejected_at=_dt(2026, 2, 16),
        rejected_by=qa.id, reason_category="功能缺陷",
    )
    db.add(rej)
    db.flush()
    fu = FollowUp(
        title="状态机死锁", project_id=proj.id, rejection_id=rej.id,
        severity="P0", status="待处理", assignee_id=dev.id,
        responsibility="研发", origin_assignment_id=asg.id,
        created_at=_dt(2026, 2, 16),
    )
    db.add(fu)
    db.flush()
    return {
        "pm": pm, "dev": dev, "qa": qa, "lead": lead,
        "project": proj, "assignment": asg, "round": rnd,
        "rejection": rej, "follow_up": fu,
    }


# ---------------------------------------------------------------------------
# 1. 纠错后指标按新记录重算
# ---------------------------------------------------------------------------
def test_correction_recomputes_personal_rejects(db, world):
    """lead 把 responsibility 从 研发 改成 需求 → 该研发被打回次数 1 → 0。"""
    dev_id = world["dev"].id

    before = metrics.personal_facts(db, dev_id, Q1_START, Q1_END)
    assert before["counts"]["rejects_attributed"] == 1

    cmd.correct_follow_up(
        db, world["lead"], world["follow_up"].id,
        {"responsibility": "需求"}, "裁决：这是需求缺口",
    )
    db.flush()

    after = metrics.personal_facts(db, dev_id, Q1_START, Q1_END)
    assert after["counts"]["rejects_attributed"] == 0


def test_correction_does_not_double_count_personal(db, world):
    """只改 severity 不改归属 → 计数仍是 1（不是 2）。"""
    cmd.correct_follow_up(
        db, world["lead"], world["follow_up"].id,
        {"severity": "P1"}, "严重度下调",
    )
    db.flush()
    got = metrics.personal_facts(db, world["dev"].id, Q1_START, Q1_END)
    assert got["counts"]["rejects_attributed"] == 1


def test_correction_recomputes_severity_counts(db, world):
    """P0 → P1 纠错后：severity 分列里 P0=0、P1=1（不出现 P0+P1 并存）。"""
    before = metrics.reject_issue_counts(db, Q1_START, Q1_END)
    assert before == {"P0": 1}, before

    cmd.correct_follow_up(
        db, world["lead"], world["follow_up"].id,
        {"severity": "P1"}, "严重度下调",
    )
    db.flush()

    after = metrics.reject_issue_counts(db, Q1_START, Q1_END)
    assert after == {"P1": 1}, after
    assert after.get("P0", 0) == 0


def test_correction_recomputes_team_issue_counts_total(db, world):
    """团队层打回问题总数不因纠错而增加。"""
    cmd.correct_follow_up(
        db, world["lead"], world["follow_up"].id,
        {"severity": "P2"}, "统一成 P2",
    )
    db.flush()
    got = metrics.reject_issue_counts(db, Q1_START, Q1_END)
    assert sum(got.values()) == 1, got


# ---------------------------------------------------------------------------
# 2. 纠错后 supersede 的克隆行继承时间戳
# ---------------------------------------------------------------------------
def test_correction_copies_timestamps(db, world):
    """纠错的新记录要继承 created_at（否则修复时长/返工周期算不出来）。"""
    cmd.correct_follow_up(
        db, world["lead"], world["follow_up"].id,
        {"responsibility": "需求"}, "裁决",
    )
    db.flush()
    rows = db.query(FollowUp).filter(FollowUp.title == "状态机死锁").all()
    assert len(rows) == 2
    new = next(r for r in rows if r.superseded_by is None and r.id != world["follow_up"].id)
    assert new.created_at is not None
    assert new.created_at.replace(microsecond=0) == _dt(2026, 2, 16).replace(microsecond=0)


# ---------------------------------------------------------------------------
# 3. 纠错不能绕过状态机
# ---------------------------------------------------------------------------
def test_correction_cannot_set_status(db, world):
    with pytest.raises(cmd.CommandError) as exc:
        cmd.correct_follow_up(
            db, world["lead"], world["follow_up"].id,
            {"status": "已关闭"}, "直接关闭",
        )
    assert "状态机" in str(exc.value) or "status" in str(exc.value)


def test_correction_cannot_set_result(db, world):
    with pytest.raises(cmd.CommandError):
        cmd.correct_follow_up(
            db, world["lead"], world["follow_up"].id,
            {"result": "通过"}, "直接通过",
        )


def test_correction_rejects_unknown_field(db, world):
    with pytest.raises(cmd.CommandError):
        cmd.correct_follow_up(
            db, world["lead"], world["follow_up"].id,
            {"title": "改标题"}, "想改标题",
        )


# ---------------------------------------------------------------------------
# 4. 已作废行不出现在列表（避免 UI 重复）
# ---------------------------------------------------------------------------
def test_superseded_row_hidden_from_list(db, world):
    """纠错后列表只返回新行，不返回已作废的原行。"""
    original_id = world["follow_up"].id
    cmd.correct_follow_up(
        db, world["lead"], original_id, {"severity": "P1"}, "严重度下调"
    )
    db.flush()

    # 效果等同 GET /api/follow-ups 的查询
    rows = (
        db.query(FollowUp)
        .filter(FollowUp.superseded_by.is_(None), FollowUp.project_id == world["project"].id)
        .all()
    )
    assert len(rows) == 1
    assert rows[0].id != original_id


def test_superseded_row_still_queryable_for_audit(db, world):
    """作废的行仍在库里（审计追溯用），只是不进列表与指标。"""
    original_id = world["follow_up"].id
    cmd.correct_follow_up(
        db, world["lead"], original_id, {"severity": "P1"}, "严重度下调"
    )
    db.flush()
    original = db.get(FollowUp, original_id)
    assert original is not None
    assert original.superseded_by is not None
    assert original.severity == "P0"  # 原值未被覆盖


# ---------------------------------------------------------------------------
# 5. rejected_at 纠错（在 rejections 表上，独立命令）
# ---------------------------------------------------------------------------
def test_correct_follow_up_rejects_rejected_at_with_pointer(db, world):
    """工单级纠错不能传 rejected_at（它在 rejections 表），要指路到专门命令。"""
    with pytest.raises(cmd.CommandError) as exc:
        cmd.correct_follow_up(
            db, world["lead"], world["follow_up"].id,
            {"rejected_at": _dt(2026, 1, 5)}, "手工时间错了",
        )
    assert "correct_rejection_time" in str(exc.value)


def test_correct_rejection_time_actually_changes_it(db, world):
    """lead 纠 rejected_at 必须真的改到 rejections 表上。"""
    rj = world["rejection"]
    before = rj.rejected_at
    new_time = _dt(2026, 1, 5)

    res = cmd.correct_rejection_time(
        db, world["lead"], rj.id, new_time, "手工时间错了"
    )
    db.flush()
    db.refresh(rj)

    assert res.new_rejected_at == new_time
    assert rj.rejected_at == new_time
    assert rj.rejected_at != before


def test_correct_rejection_time_audits_with_reason(db, world):
    from pmtool.services import audit as audit_svc

    rj = world["rejection"]
    cmd.correct_rejection_time(db, world["lead"], rj.id, _dt(2026, 1, 5), "手工时间错了")
    db.flush()
    logs = audit_svc.trail(db, "rejection", rj.id)
    got = [entry for entry in logs if entry.field == "rejected_at"]
    assert got, [entry.field for entry in logs]
    assert any("手工时间错了" in (entry.new_value or "") for entry in got)
    assert any(entry.new_value and "2026-01-05" in entry.new_value for entry in got)


def test_correct_rejection_time_requires_lead(db, world):
    """只有 lead 能纠 rejected_at（矩阵 1.1）。"""
    for actor in (world["dev"], world["qa"], world["pm"]):
        with pytest.raises(perm.PermissionDenied):
            cmd.correct_rejection_time(
                db, actor, world["rejection"].id, _dt(2026, 1, 5), "改时间"
            )


def test_correct_rejection_time_requires_reason(db, world):
    with pytest.raises(cmd.CommandError):
        cmd.correct_rejection_time(
            db, world["lead"], world["rejection"].id, _dt(2026, 1, 5), "   "
        )


def test_manual_sql_still_blocked_by_trigger(db, world):
    """手写 SQL 仍被不可变触发器拦住（纠错命令的开关只在它自己的事务里）。"""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    with pytest.raises(DBAPIError) as exc:
        db.execute(
            text("UPDATE rejections SET rejected_at = now() WHERE id = :i"),
            {"i": world["rejection"].id},
        )
    assert "immutable" in str(exc.value).lower()


def test_correction_after_trigger_flag_does_not_leak(db, world):
    """纠错打开过开关后，同事务里后续的手写改时间仍被拦（SET LOCAL off 了）。"""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    rj = world["rejection"]
    cmd.correct_rejection_time(db, world["lead"], rj.id, _dt(2026, 1, 5), "改时间")
    db.flush()
    with pytest.raises(DBAPIError):
        db.execute(
            text("UPDATE rejections SET rejected_at = now() WHERE id = :i"),
            {"i": rj.id},
        )
