"""项目列表派生健康度测试（services/project_list）。

为什么补这个：project_summary 是列表页全部派生列的唯一实现
（阶段 / 未关 P0-P1 / 逾期里程碑 / 停留天数 / 最近更新），但此前
**没有任何后端单测引用这个模块**。列表页说「未关 2 个」、点进概览
说「未关 3 个」这种口径漂移，只有这里能挡住。

口径依据：docs/06-ui-reference 3.1（列表列定义）
    - 未关 P0-P1：severity in P0/P1 且未关闭、未被纠错作废（superseded_by 为空）
    - 逾期里程碑：未完成且 planned_at 早于今天
    - 停留天数：距最近一次轮次提交 / 进展更新 / 建项目，谁新算谁
    - 阶段：services.progress.derive_project_stage（派生，不手工维护）
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    DevAssignment,
    FollowUp,
    Milestone,
    ProgressEntry,
    Project,
    TestRound,
    User,
)
from pmtool.services import project_list as pl  # noqa: E402


@pytest.fixture
def ctx(engine):
    """造两个项目：一个有各种信号，一个干净。"""
    factory = make_session_factory(engine)
    session = factory()
    # 用户名带随机后缀：测试库可能被别的进程共用，固定名会撞唯一约束。
    suffix = uuid.uuid4().hex[:8]
    pm = User(
        name="张敏",
        role="product",
        username=f"pm_pl_{suffix}",
        password_hash="x",
    )
    session.add(pm)
    session.flush()

    busy = Project(name="派生口径项目", pm_id=pm.id)
    clean = Project(name="干净项目", pm_id=pm.id)
    # 建项目时间是 server_default=now()，比「1 天前的进展」还新，
    # 会让「最近动静」永远是建项目时刻。显式往前挪，构造出真实时间线。
    created = datetime.now(timezone.utc) - timedelta(days=10)
    busy.created_at = created
    clean.created_at = created
    session.add_all([busy, clean])
    session.flush()

    asg = DevAssignment(project_id=busy.id, dev_id=pm.id, role="主责")
    session.add(asg)
    session.flush()

    # 未关 P0（计入）
    session.add(FollowUp(project_id=busy.id, title="P0 未关", severity="P0", status="待处理"))
    # 未关 P1（计入）
    session.add(FollowUp(project_id=busy.id, title="P1 未关", severity="P1", status="处理中"))
    # 未关 P2（不计入：严重度不够）
    session.add(FollowUp(project_id=busy.id, title="P2 未关", severity="P2", status="处理中"))
    # 已关闭 P0（不计入：已关闭）
    session.add(FollowUp(project_id=busy.id, title="P0 已关", severity="P0", status="已关闭"))
    # 被纠错作废的 P0（不计入：superseded_by 非空）
    session.add(
        FollowUp(
            project_id=busy.id,
            title="P0 已作废",
            severity="P0",
            status="处理中",
            superseded_by="some-new-id",
        )
    )
    # 干净项目里也放一个未关 P0，验证计数按项目隔离
    session.add(FollowUp(project_id=clean.id, title="P0 另一个项目", severity="P0", status="待处理"))

    # 逾期里程碑（计划日期在过去、未完成）
    session.add(
        Milestone(
            project_id=busy.id,
            name="逾期里程碑",
            status="未开始",
            planned_at=date.today() - timedelta(days=3),
        )
    )
    # 未逾期里程碑（未来）
    session.add(
        Milestone(
            project_id=busy.id,
            name="未来里程碑",
            status="未开始",
            planned_at=date.today() + timedelta(days=10),
        )
    )
    # 已完成但计划日期在过去（不计入：已完成）
    session.add(
        Milestone(
            project_id=busy.id,
            name="已完成里程碑",
            status="已完成",
            planned_at=date.today() - timedelta(days=30),
        )
    )

    # 一轮已提交的验收 + 一条进展 → 决定「最近活动」
    session.add(
        TestRound(
            project_id=busy.id,
            assignment_id=asg.id,
            round_no=1,
            submitted_at=datetime.now(timezone.utc) - timedelta(days=5),
            result="待验收",
        )
    )
    session.add(
        ProgressEntry(
            project_id=busy.id,
            body="最近一条进展",
            created_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
    )
    session.commit()
    yield session, busy, clean
    # 清理自己造的数据：最后那句 DELETE FROM users 要有保护，
    # 删不掉就明确失败，不静默留残留（见 tests/test_t18_undo_follow_up.py 的做法）。
    session.rollback()
    session.query(ProgressEntry).filter(ProgressEntry.project_id == busy.id).delete()
    session.query(TestRound).filter(TestRound.project_id == busy.id).delete()
    session.query(Milestone).filter(Milestone.project_id.in_([busy.id, clean.id])).delete()
    session.query(DevAssignment).filter(DevAssignment.project_id == busy.id).delete()
    session.query(FollowUp).filter(FollowUp.project_id.in_([busy.id, clean.id])).delete()
    session.query(Project).filter(Project.id.in_([busy.id, clean.id])).delete()
    deleted = session.query(User).filter(User.id == pm.id).delete()
    session.commit()
    assert deleted == 1, f"自造用户没删干净：deleted={deleted}"
    session.close()


def test_未关高严重度只数P0P1且未关闭未作废(ctx):
    session, busy, _ = ctx
    row = pl.project_summary(session, busy)
    # P0 未关 + P1 未关 = 2；P2 / 已关闭 / 已作废都不计
    assert row["open_high_severity"] == 2


def test_未关高严重度按项目隔离(ctx):
    session, _, clean = ctx
    row = pl.project_summary(session, clean)
    assert row["open_high_severity"] == 1


def test_逾期里程碑只数未完成且过期(ctx):
    session, busy, _ = ctx
    row = pl.project_summary(session, busy)
    # 只有「逾期里程碑」计入；未来的、已完成的都不计
    assert row["overdue_milestones"] == 1


def test_停留天数取最近一次动静(ctx):
    session, busy, _ = ctx
    row = pl.project_summary(session, busy)
    # 最近动静 = 进展更新（1 天前），比轮次提交（5 天前）新
    assert row["stay_days"] == 1
    assert row["last_activity_at"] is not None


def test_列表行包含全部派生列(ctx):
    session, busy, _ = ctx
    row = pl.project_summary(session, busy)
    for key in (
        "id",
        "name",
        "pm_id",
        "pm_name",
        "board_status",
        "open_high_severity",
        "overdue_milestones",
        "stay_days",
        "last_activity_at",
    ):
        assert key in row, f"缺列 {key}"
    assert row["pm_name"] == "张敏"
    assert row["board_status"], "看板状态不该为空"
    assert "stage" not in row, "「当前阶段」已移除（不闭环字段不留）"


def test_无信号项目停留天数与计数(ctx):
    session, _, clean = ctx
    row = pl.project_summary(session, clean)
    assert row["overdue_milestones"] == 0
    # 干净项目只有建项目这一个动静时间点
    assert row["stay_days"] is not None and row["stay_days"] >= 0
    assert row["last_activity_at"] is not None


def test_列表接口与概览接口口径一致(ctx):
    """列表说「未关 N 个」，概览也要说「未关 N 个」。

    这是列表页与概览页最容易漂的地方（两处各自现算），所以直接对比。
    """
    from fastapi.testclient import TestClient

    session, busy, _ = ctx
    app = create_app()
    client = TestClient(app)
    resp = client.post("/api/auth/login", json={"username": "admin", "password": "admin"})
    if resp.status_code != 200:
        pytest.skip("该测试库没有 admin 账号，跳过接口层对比")

    listed = client.get("/api/projects").json()
    row = next((p for p in listed if p["id"] == busy.id), None)
    assert row is not None

    ov = client.get(f"/api/projects/{busy.id}/overview").json()
    # 概览与列表都用同一套派生口径，未关高严重度必须一致
    assert ov["health"]["open_high_severity"] == row["open_high_severity"]
    assert ov["health"]["overdue_milestones"] == row["overdue_milestones"]
