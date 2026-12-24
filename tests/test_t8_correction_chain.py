"""纠错链的可追溯性测试：事件历史 / reopen_count / 防分叉。

（与 test_t8_correction_semantics.py 共用同一套 world fixture 定义，
拆成两个文件是为了守住「单文件 ≤500 行」的约束。）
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
# 6. 纠错后 reopen_count 与事件链仍然可追溯
# ---------------------------------------------------------------------------
def test_reopen_count_survives_correction(db, world):
    """纠错后可见的那行 reopen_count 不能是 0。"""
    from pmtool.services import audit as audit_svc

    fu = world["follow_up"]
    # 造一条复验不通过事件
    audit_svc.add_event(db, fu.id, "复验不通过", actor_id=world["qa"].id)
    db.flush()
    assert audit_svc.reopen_count(db, fu.id) == 1

    # lead 纠 severity
    res = cmd.correct_follow_up(
        db, world["lead"], fu.id, {"severity": "P1"}, "严重度下调"
    )
    db.flush()
    new_id = res.superseded_by

    # 新行的 reopen_count 必须仍是 1（跨纠错链数）
    assert audit_svc.reopen_count(db, new_id) == 1


def test_metrics_reopen_counts_survives_correction(db, world):
    """metrics.reopen_counts 也要跨纠错链。"""
    from pmtool.services import audit as audit_svc

    fu = world["follow_up"]
    audit_svc.add_event(db, fu.id, "复验不通过", actor_id=world["qa"].id)
    db.flush()
    res = cmd.correct_follow_up(db, world["lead"], fu.id, {"severity": "P1"}, "下调")
    db.flush()
    got = metrics.reopen_counts(db, [res.superseded_by])
    assert got[res.superseded_by] == 1


def test_events_survive_correction(db, world):
    """纠错后可见行的事件时间线包含历史事件（跨链）。"""
    from sqlalchemy import select

    from pmtool.models import FollowUpEvent
    from pmtool.services import audit as audit_svc

    fu = world["follow_up"]
    audit_svc.add_event(db, fu.id, "状态转移", actor_id=world["dev"].id)
    audit_svc.add_event(db, fu.id, "复验不通过", actor_id=world["qa"].id)
    db.flush()

    res = cmd.correct_follow_up(db, world["lead"], fu.id, {"severity": "P1"}, "下调")
    db.flush()
    new_id = res.superseded_by

    chain = audit_svc.chain_ids(db, new_id)
    rows = db.execute(
        select(FollowUpEvent).where(FollowUpEvent.follow_up_id.in_(chain))
    ).scalars().all()
    assert len(rows) >= 3  # 2 条历史 + 1 条纠错


def test_supersedes_id_points_back(db, world):
    """新行 supersedes_id 指回被它取代的旧行。"""
    fu = world["follow_up"]
    res = cmd.correct_follow_up(db, world["lead"], fu.id, {"severity": "P1"}, "下调")
    db.flush()
    new = db.get(FollowUp, res.superseded_by)
    assert new.supersedes_id == fu.id


def test_chained_corrections_still_traceable(db, world):
    """连续纠错两次：链上三行，reopen_count 仍是同一个值。"""
    from pmtool.services import audit as audit_svc

    fu = world["follow_up"]
    audit_svc.add_event(db, fu.id, "复验不通过", actor_id=world["qa"].id)
    db.flush()

    r1 = cmd.correct_follow_up(db, world["lead"], fu.id, {"severity": "P1"}, "第一次")
    db.flush()
    r2 = cmd.correct_follow_up(db, world["lead"], r1.superseded_by, {"severity": "P2"}, "第二次")
    db.flush()

    chain = audit_svc.chain_ids(db, r2.superseded_by)
    assert len(chain) == 3
    assert audit_svc.reopen_count(db, r2.superseded_by) == 1


# ---------------------------------------------------------------------------
# 7. 纠错链不得分叉（审计员第五轮发现）
# ---------------------------------------------------------------------------
def test_correct_against_superseded_row_is_rejected(db, world):
    """对已作废的行再纠必须被拒（否则链分叉、上次裁决被静默撤销）。"""
    fu = world["follow_up"]
    r1 = cmd.correct_follow_up(db, world["lead"], fu.id, {"responsibility": "需求"}, "裁决")
    db.flush()

    with pytest.raises(cmd.CommandError) as exc:
        cmd.correct_follow_up(db, world["lead"], fu.id, {"severity": "P2"}, "再纠一次")
    # 报错要指出当前有效行
    assert r1.superseded_by in str(exc.value)


def test_correct_via_returned_id_keeps_one_live_row(db, world):
    """按 API 返回的 follow_up_id 接着纠，链条仍是一条、不产生第二个活跃行。"""
    fu = world["follow_up"]
    r1 = cmd.correct_follow_up(db, world["lead"], fu.id, {"responsibility": "需求"}, "裁决")
    db.flush()
    # 客户端拿响应里的 follow_up_id 再纠一次
    r2 = cmd.correct_follow_up(db, world["lead"], r1.follow_up_id, {"severity": "P2"}, "严重度")
    db.flush()

    # 第一次纠错产生了新行（不是原行），第二次纠错又产生新行
    assert r1.follow_up_id != fu.id
    assert r2.follow_up_id != r1.follow_up_id
    assert r1.previous_id == fu.id
    assert r2.previous_id == r1.follow_up_id
    # 只有一行是活跃的（superseded_by 为 None）
    live = db.query(FollowUp).filter(
        FollowUp.id.in_([fu.id, r1.follow_up_id, r2.follow_up_id]),
        FollowUp.superseded_by.is_(None),
    ).all()
    assert len(live) == 1
    # 上一个裁决（责任归属=需求）没被撤销
    assert live[0].responsibility == "需求"
    assert live[0].severity == "P2"


def test_correct_against_superseded_row_does_not_break_metrics(db, world):
    """分叉被拒后，打回责任计数 / reopen_count 仍是 1 份。"""
    from pmtool.services import audit as audit_svc

    fu = world["follow_up"]
    audit_svc.add_event(db, fu.id, "复验不通过", actor_id=world["qa"].id)
    db.flush()

    r1 = cmd.correct_follow_up(db, world["lead"], fu.id, {"responsibility": "需求"}, "裁决")
    db.flush()
    with pytest.raises(cmd.CommandError):
        cmd.correct_follow_up(db, world["lead"], fu.id, {"severity": "P2"}, "再纠一次")
    db.flush()

    wide_start, wide_end = _dt(2000, 1, 1), _dt(2100, 1, 1)
    n = metrics.reject_issue_counts(db, wide_start, wide_end)
    # 分叉被拒后：该 rejection 只被计一次（原来会算成 2 条活跃记录 → 翻倍）
    assert sum(n.values()) == 1, n
    assert audit_svc.reopen_count(db, r1.follow_up_id) == 1


def test_db_trigger_blocks_chain_fork(db, world):
    """数据库层兜底：直接把 superseded_by 改到别处会被触发器拦住。"""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    fu = world["follow_up"]
    r1 = cmd.correct_follow_up(db, world["lead"], fu.id, {"responsibility": "需求"}, "裁决")
    db.flush()
    # 手工试图把旧行的 superseded_by 改回指向别的行
    with pytest.raises(DBAPIError) as exc:
        db.execute(
            text("UPDATE follow_ups SET superseded_by = :new WHERE id = :i"),
            {"new": fu.id, "i": fu.id},
        )
    assert "immutable" in str(exc.value).lower()


def test_audit_superseded_by_record_is_truthful(db, world):
    """superseded_by 审计的 old_value 不能说谎（第二次纠错不该写 None）。"""
    from pmtool.services import audit as audit_svc

    fu = world["follow_up"]
    r1 = cmd.correct_follow_up(db, world["lead"], fu.id, {"responsibility": "需求"}, "裁决")
    db.flush()
    logs = [l for l in audit_svc.trail(db, "follow_up", fu.id) if l.field == "superseded_by"]
    assert len(logs) == 1
    assert logs[0].old_value is None
    assert logs[0].new_value == r1.superseded_by


def test_resolve_against_superseded_row_is_rejected(db, world):
    """对已作废的行提交复验必须被拒（否则状态写到历史行、活跃行不动）。"""
    fu = world["follow_up"]
    r1 = cmd.correct_follow_up(db, world["lead"], fu.id, {"responsibility": "需求"}, "裁决")
    db.flush()

    with pytest.raises(cmd.CommandError) as exc:
        cmd.resolve_follow_up(db, world["dev"], fu.id)
    assert r1.follow_up_id in str(exc.value)
    # 活跃行状态没被动过
    live = db.get(FollowUp, r1.follow_up_id)
    assert live.status == "待处理"


def test_verify_against_superseded_row_is_rejected(db, world):
    """对已作废的行复验也必须被拒。"""
    fu = world["follow_up"]
    r1 = cmd.correct_follow_up(db, world["lead"], fu.id, {"responsibility": "需求"}, "裁决")
    db.flush()

    with pytest.raises(cmd.CommandError):
        cmd.verify_follow_up(db, world["qa"], fu.id, passed=True)


def test_resolve_on_live_row_still_works_after_correction(db, world):
    """正常路径不受影响：纠错后对当前有效行提交复验仍能走通。"""
    fu = world["follow_up"]
    r1 = cmd.correct_follow_up(db, world["lead"], fu.id, {"responsibility": "需求"}, "裁决")
    db.flush()
    res = cmd.resolve_follow_up(db, world["dev"], r1.follow_up_id)
    db.flush()
    assert res.status == "待确认"
    assert db.get(FollowUp, r1.follow_up_id).status == "待确认"
