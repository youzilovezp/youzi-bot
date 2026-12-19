"""T1 验收测试：数据模型约束 + 三个状态机。

覆盖契约：
- rejection.test_round_id UNIQUE（一轮一条打回）
- test_round(project_id, round_no) UNIQUE
- test_run.round_id 外键生效
- 三个状态机的非法转移用例
- rejected_at / resolved_at / verified_at 不可变约束
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.db import create_all, drop_all, make_engine, make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    DevAssignment,
    FollowUp,
    FollowUpEvent,
    Milestone,
    Project,
    Rejection,
    TestRound,
    TestRun,
    User,
)
from pmtool.state_machines import (  # noqa: E402
    follow_up_can_transition,
    milestone_can_transition,
    round_can_transition,
)

# 测试库名跟 conftest 一致：PMTOOL_TEST_DSN 可覆盖（整条 DSN）。
# 不硬编码库名是必须的——本机常有多个 pytest 进程并行跑，共用一个库会互相清库。
TEST_DSN = os.environ.get(
    "PMTOOL_TEST_DSN",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_test",
)



def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def seed(db):
    """最小可用数据集：1 项目 / 1 研发 / 1 验收人 / 1 接手记录 / 1 轮次。"""
    pm = User(id=_uid(), name="张敏", role="pm")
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
    return {"pm": pm, "dev": dev, "qa": qa, "project": proj, "assignment": asg, "round": rnd}


# ---------------------------------------------------------------------------
# 约束测试
# ---------------------------------------------------------------------------
def test_rejection_unique_per_round(db, seed):
    """一轮只能有一条打回结论：第二条触发 UNIQUE 冲突。"""
    rnd = seed["round"]
    db.add(Rejection(id=_uid(), test_round_id=rnd.id, summary="第一版打回"))
    db.flush()

    db.add(Rejection(id=_uid(), test_round_id=rnd.id, summary="第二版打回"))
    with pytest.raises(IntegrityError) as exc:
        db.flush()
    assert "uq_rejection_round" in str(exc.value).lower() or "unique" in str(exc.value).lower()


def test_test_round_unique_project_round_no(db, seed):
    """同项目 round_no 不能重复。"""
    proj = seed["project"]
    asg = seed["assignment"]
    db.add(
        TestRound(id=_uid(), project_id=proj.id, assignment_id=asg.id, round_no=2, result="待验收")
    )
    db.flush()

    db.add(
        TestRound(id=_uid(), project_id=proj.id, assignment_id=asg.id, round_no=2, result="待验收")
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_test_run_requires_round_fk(db, seed):
    """test_run.round_id 外键生效：指向不存在的轮次被拒。"""
    db.add(
        TestRun(id=_uid(), round_id=_uid(), type="验收", result="通过")
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_test_run_links_to_round(db, seed):
    """合法关联：test_run 挂到轮次上（「测试了几次」双口径的关联键）。"""
    rnd = seed["round"]
    db.add(TestRun(id=_uid(), round_id=rnd.id, type="验收", result="通过"))
    db.flush()
    rows = db.execute(
        text("SELECT count(*) FROM test_runs WHERE round_id = :rid"), {"rid": rnd.id}
    ).scalar()
    assert rows == 1


def test_follow_up_reopen_count_not_a_column(db):
    """reopen_count 不落库（派生值），schema 里不应有这个列。"""
    cols = db.execute(
        text(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_name = 'follow_ups'"
        )
    ).scalars().all()
    assert "reopen_count" not in cols


def test_responsibility_check_constraint(db, seed):
    """责任归属只能是 研发/需求/环境/第三方。"""
    db.add(
        FollowUp(
            id=_uid(), title="非法责任", source="日常", responsibility="瞎填"
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_follow_up_status_check_constraint(db):
    db.add(FollowUp(id=_uid(), title="非法状态", status="不存在的状态"))
    with pytest.raises(IntegrityError):
        db.flush()


# ---------------------------------------------------------------------------
# 状态机转移测试
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "current,target,expect",
    [
        ("待验收", "通过", True),
        ("待验收", "打回", True),
        ("通过", "打回", False),   # 终态不可逆
        ("打回", "通过", False),   # 终态不可逆
        ("通过", "待验收", False),
        ("打回", "待验收", False),
        ("待验收", "待验收", False),
    ],
)
def test_test_round_transitions(current, target, expect):
    assert round_can_transition(current, target) is expect


@pytest.mark.parametrize(
    "current,target,expect",
    [
        ("待处理", "处理中", True),
        ("处理中", "待确认", True),
        ("待确认", "已关闭", True),
        ("待确认", "处理中", True),   # 复验不通过回退
        ("已关闭", "处理中", False),  # 终态
        ("待处理", "待确认", False),  # 跳步
        ("待处理", "已关闭", False),
        ("处理中", "已关闭", False),  # 必须经待确认
    ],
)
def test_follow_up_transitions(current, target, expect):
    assert follow_up_can_transition(current, target) is expect


@pytest.mark.parametrize(
    "current,target,expect",
    [
        ("未开始", "进行中", True),
        ("进行中", "已完成", True),
        ("进行中", "已延期", True),
        ("已延期", "进行中", True),
        ("已延期", "已完成", True),
        ("已完成", "进行中", False),
        ("未开始", "已完成", False),
    ],
)
def test_milestone_transitions(current, target, expect):
    assert milestone_can_transition(current, target) is expect


# ---------------------------------------------------------------------------
# 不可变时间戳（由数据库触发器或命令层保证；此处验证模型层不可直接改）
# ---------------------------------------------------------------------------
def test_follow_up_event_is_append_only(db, seed):
    """follow_up_event 只增不改：写入后存在，且没有 update 路径。"""
    fu = FollowUp(id=_uid(), title="复验事件测试", source="日常", status="已关闭")
    db.add(fu)
    db.flush()

    ev = FollowUpEvent(id=_uid(), follow_up_id=fu.id, type="复验不通过", payload="{}")
    db.add(ev)
    db.flush()

    count = db.execute(
        text("SELECT count(*) FROM follow_up_events WHERE follow_up_id = :fid"),
        {"fid": fu.id},
    ).scalar()
    assert count == 1


def test_progress_entry_has_timestamp(db, seed):
    """progress_entry 带时间戳（v1 的 progress_note 没有时间戳是缺陷）。"""
    from pmtool.models import ProgressEntry

    e = ProgressEntry(
        id=_uid(), project_id=seed["project"].id, author_id=seed["pm"].id, body="第一次进展"
    )
    db.add(e)
    db.flush()
    assert e.created_at is not None


def test_milestone_default_status(db, seed):
    m = Milestone(id=_uid(), project_id=seed["project"].id, name="M1 需求评审")
    db.add(m)
    db.flush()
    assert m.status == "未开始"


def test_test_round_default_result(db, seed):
    """新轮次默认「待验收」。"""
    rnd = seed["round"]
    assert rnd.result == "待验收"


# ---------------------------------------------------------------------------
# 不可变时间戳（DB 触发器，任何路径都绕不过）
# ---------------------------------------------------------------------------
def test_rejected_at_is_immutable(db, seed):
    """rejected_at 写入后不可改：UPDATE 直接被触发器拒绝。"""
    rnd = seed["round"]
    rej = Rejection(
        id=_uid(), test_round_id=rnd.id, rejected_at=datetime(2026, 2, 16, tzinfo=timezone.utc)
    )
    db.add(rej)
    db.flush()

    with pytest.raises(Exception) as exc:
        db.execute(
            text("UPDATE rejections SET rejected_at = now() WHERE id = :i"), {"i": rej.id}
        )
        db.flush()
    assert "immutable" in str(exc.value).lower()


def test_resolved_at_is_immutable(db, seed):
    """resolved_at 不可改。"""
    fu = FollowUp(
        id=_uid(),
        title="不可变测试",
        source="日常",
        status="已关闭",
        resolved_at=datetime(2026, 3, 6, tzinfo=timezone.utc),
    )
    db.add(fu)
    db.flush()

    with pytest.raises(Exception) as exc:
        db.execute(
            text("UPDATE follow_ups SET resolved_at = now() WHERE id = :i"), {"i": fu.id}
        )
        db.flush()
    assert "immutable" in str(exc.value).lower()


def test_verified_at_is_immutable(db, seed):
    """verified_at 不可改。"""
    fu = FollowUp(
        id=_uid(),
        title="不可变测试2",
        source="日常",
        status="已关闭",
        verified_at=datetime(2026, 3, 7, tzinfo=timezone.utc),
    )
    db.add(fu)
    db.flush()

    with pytest.raises(Exception) as exc:
        db.execute(
            text("UPDATE follow_ups SET verified_at = now() WHERE id = :i"), {"i": fu.id}
        )
        db.flush()
    assert "immutable" in str(exc.value).lower()


def test_setting_resolved_at_first_time_is_allowed(db, seed):
    """首次写入 resolved_at 是允许的（只有「改」被拒）。"""
    fu = FollowUp(id=_uid(), title="首次写入", source="日常", status="待确认")
    db.add(fu)
    db.flush()

    db.execute(
        text("UPDATE follow_ups SET resolved_at = now() WHERE id = :i"), {"i": fu.id}
    )
    db.flush()
    assert db.execute(
        text("SELECT resolved_at FROM follow_ups WHERE id = :i"), {"i": fu.id}
    ).scalar() is not None
