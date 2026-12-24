"""T2 验收测试：事件与审计。

覆盖契约：
1. follow_up_event 写入（状态转移 / 复验不通过 / 重开 / 纠错）
2. audit_log 覆盖所有业绩字段与状态转移
3. 纠错走 superseded_by 且原记录保留
4. reopen_count 由事件派生，不落库
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select, text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.models import (  # noqa: E402
    AuditLog,
    DevAssignment,
    FollowUp,
    FollowUpEvent,
    Project,
    Rejection,
    TestRound,
    User,
)
from pmtool.services import audit as audit_svc  # noqa: E402


def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def seed(db):
    pm = User(id=_uid(), name="张敏", role="product")
    dev = User(id=_uid(), name="张三", role="dev")
    qa = User(id=_uid(), name="王芳", role="qa")
    db.add_all([pm, dev, qa])
    db.flush()

    proj = Project(id=_uid(), name="示例项目", pm_id=pm.id)
    db.add(proj)
    db.flush()

    asg = DevAssignment(id=_uid(), project_id=proj.id, dev_id=dev.id, role="主责")
    db.add(asg)
    db.flush()

    rnd = TestRound(
        id=_uid(), project_id=proj.id, assignment_id=asg.id, round_no=1, result="待验收"
    )
    db.add(rnd)
    db.flush()

    rej = Rejection(id=_uid(), test_round_id=rnd.id, reason_category="功能缺陷")
    db.add(rej)
    db.flush()

    fu = FollowUp(
        id=_uid(),
        title="登录按钮错位",
        source="验收打回",
        project_id=proj.id,
        rejection_id=rej.id,
        severity="P1",
        status="待处理",
        responsibility="研发",
        origin_assignment_id=asg.id,
    )
    db.add(fu)
    db.flush()
    return {
        "pm": pm,
        "dev": dev,
        "qa": qa,
        "project": proj,
        "assignment": asg,
        "round": rnd,
        "rejection": rej,
        "follow_up": fu,
    }


# ---------------------------------------------------------------------------
# 1. follow_up_event 写入
# ---------------------------------------------------------------------------
def test_event_is_written_for_state_transition(db, seed):
    fu = seed["follow_up"]
    audit_svc.add_event(db, fu.id, "状态转移", actor_id=seed["dev"].id, payload='{"from":"待处理","to":"处理中"}')
    db.flush()

    events = db.execute(
        select(FollowUpEvent).where(FollowUpEvent.follow_up_id == fu.id)
    ).scalars().all()
    assert len(events) == 1
    assert events[0].type == "状态转移"
    assert events[0].actor_id == seed["dev"].id


def test_event_types_are_constrained(db, seed):
    """事件类型只允许 4 种。"""
    with pytest.raises(Exception):
        audit_svc.add_event(db, seed["follow_up"].id, "乱填的类型")
        db.flush()


def test_event_is_append_only_no_update_api(db):
    """事件只增不改：没有 update/delete 的公开入口。"""
    public = [n for n in dir(audit_svc) if not n.startswith("_")]
    assert "add_event" in public
    assert "update_event" not in public
    assert "delete_event" not in public


# ---------------------------------------------------------------------------
# 2. audit_log 覆盖业绩字段与状态转移
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "field", ["responsibility", "origin_assignment_id", "rejected_at", "resolved_at",
              "verified_at", "status", "result", "severity"]
)
def test_performance_fields_are_declared(field):
    """业绩关键字段清单必须包含这些字段（实现与方案 4.2 对齐）。"""
    assert field in audit_svc.PERFORMANCE_FIELDS


def test_audit_records_responsibility_change(db, seed):
    fu = seed["follow_up"]
    db.execute(
        text("UPDATE follow_ups SET responsibility='需求' WHERE id=:i"), {"i": fu.id}
    )
    logs = audit_svc.record_changes(
        db, "follow_up", fu.id, {"responsibility": ("研发", "需求")}, actor_id=seed["pm"].id
    )
    db.flush()
    assert len(logs) == 1
    assert logs[0].field == "responsibility"
    assert logs[0].old_value == "研发"
    assert logs[0].new_value == "需求"
    assert logs[0].actor_id == seed["pm"].id


def test_audit_records_status_transition(db, seed):
    fu = seed["follow_up"]
    log = audit_svc.record_transition(db, "follow_up", fu.id, "待处理", "处理中", seed["dev"].id)
    db.flush()
    assert log.field == "status"
    assert (log.old_value, log.new_value) == ("待处理", "处理中")


def test_audit_skips_unchanged_fields(db, seed):
    """值没变时不记审计（避免噪声）。"""
    logs = audit_svc.record_changes(
        db, "follow_up", seed["follow_up"].id, {"responsibility": ("研发", "研发")}
    )
    assert logs == []


def test_audit_trail_returns_records_in_order(db, seed):
    fu = seed["follow_up"]
    audit_svc.record_changes(
        db, "follow_up", fu.id, {"responsibility": ("研发", "需求")}, seed["pm"].id
    )
    audit_svc.record_transition(db, "follow_up", fu.id, "待处理", "处理中", seed["dev"].id)
    db.flush()

    rows = audit_svc.trail(db, "follow_up", fu.id)
    assert len(rows) == 2
    assert rows[0].field == "responsibility"
    assert rows[1].field == "status"


def test_audit_log_is_append_only(db, seed):
    """audit_log 没有 update/delete 入口。"""
    public = [n for n in dir(audit_svc) if not n.startswith("_")]
    assert "record" in public
    assert "update_log" not in public
    assert "delete_log" not in public


# ---------------------------------------------------------------------------
# 3. 纠错走 superseded_by，原记录保留
# ---------------------------------------------------------------------------
def test_correction_keeps_original_and_sets_superseded_by(db, seed):
    fu = seed["follow_up"]
    new = audit_svc.supersede_follow_up(
        db, fu, {"responsibility": "需求"}, actor_id=seed["pm"].id, reason="原判责任有误"
    )
    db.flush()
    db.refresh(fu)

    # 原记录仍然存在，且被标记作废
    assert fu.superseded_by == new.id
    assert new.id != fu.id
    # 新记录带修正后的值
    assert new.responsibility == "需求"
    # 原记录的值没被改写
    assert fu.responsibility == "研发"


def test_correction_writes_event_and_audit(db, seed):
    fu = seed["follow_up"]
    new = audit_svc.supersede_follow_up(
        db, fu, {"responsibility": "需求"}, actor_id=seed["pm"].id, reason="原判责任有误"
    )
    db.flush()

    events = db.execute(
        select(FollowUpEvent).where(
            FollowUpEvent.follow_up_id == fu.id, FollowUpEvent.type == "纠错"
        )
    ).scalars().all()
    assert len(events) == 1
    assert "原判责任有误" in (events[0].payload or "")

    logs = audit_svc.trail(db, "follow_up", fu.id)
    assert any(l.field == "superseded_by" and l.new_value == new.id for l in logs)


def test_corrected_record_gets_its_own_audit(db, seed):
    """新记录也留审计，便于追新值来源（带纠错理由）。"""
    fu = seed["follow_up"]
    new = audit_svc.supersede_follow_up(
        db, fu, {"responsibility": "需求"}, actor_id=seed["pm"].id, reason="纠错"
    )
    db.flush()
    logs = audit_svc.trail(db, "follow_up", new.id)
    got = [l for l in logs if l.field == "responsibility"]
    assert got, [l.field for l in logs]
    # 字段级审计写在新行上，new_value 带理由（docs/01 3.5 要求留痕）
    assert any("需求" in (l.new_value or "") for l in got)
    assert any("纠错" in (l.new_value or "") for l in got)


# ---------------------------------------------------------------------------
# 4. reopen_count 由事件派生，不落库
# ---------------------------------------------------------------------------
def test_reopen_count_derived_from_events(db, seed):
    fu = seed["follow_up"]
    assert audit_svc.reopen_count(db, fu.id) == 0

    audit_svc.add_event(db, fu.id, "复验不通过", actor_id=seed["qa"].id)
    audit_svc.add_event(db, fu.id, "复验不通过", actor_id=seed["qa"].id)
    db.flush()
    assert audit_svc.reopen_count(db, fu.id) == 2


def test_reopen_count_counts_only_reopen_events(db, seed):
    """只有「复验不通过」计数，状态转移/重开/纠错不计数。"""
    fu = seed["follow_up"]
    audit_svc.add_event(db, fu.id, "状态转移")
    audit_svc.add_event(db, fu.id, "复验不通过")
    audit_svc.add_event(db, fu.id, "重开")
    audit_svc.add_event(db, fu.id, "纠错")
    db.flush()
    assert audit_svc.reopen_count(db, fu.id) == 1


def test_reopen_count_not_stored_in_db(db):
    """数据库 schema 里没有 reopen_count 列（派生值不落库）。"""
    cols = db.execute(
        text(
            "SELECT column_name FROM information_schema.columns WHERE table_name='follow_ups'"
        )
    ).scalars().all()
    assert "reopen_count" not in cols


def test_reopen_count_survives_reopen_cycle(db, seed):
    """关单重开也不删事件，reopen_count 洗不掉。"""
    fu = seed["follow_up"]
    db.execute(text("UPDATE follow_ups SET status='已关闭' WHERE id=:i"), {"i": fu.id})
    audit_svc.add_event(db, fu.id, "复验不通过")
    db.execute(text("UPDATE follow_ups SET status='处理中' WHERE id=:i"), {"i": fu.id})
    audit_svc.add_event(db, fu.id, "状态转移")
    db.flush()
    assert audit_svc.reopen_count(db, fu.id) == 1
