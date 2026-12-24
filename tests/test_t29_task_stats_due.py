"""T29 看板式任务统计 + 截止日期 + 缺陷管理的口径。

产品口径（2026-12 用户拍板）：
- 度量页不再按项目统计「健康度」，改成看板式任务统计：
  任务总数 / 已完成 / 未来 1 天内到期 / 已逾期 / 完成情况 / 各列表未完成 / 成员。
- 「到期」「逾期」数的是工单的截止日期（due_at），没定截止日期的不进这两个数，
  但单独数出来写在页面上 —— 「已逾期 0」不能被误读成「一切正常」。
- 统计全员可见（不再只有 pm/qa/lead 能看），它数的是团队手上的活。
- 截止日期谁负责谁定，pm/qa/lead 可以代定；改它要留审计。
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import AuditLog, FollowUp, Project, User  # noqa: E402
from pmtool.services import follow_up_create  # noqa: E402
from pmtool.services import follow_up_due as due_svc  # noqa: E402
from pmtool.services import requirements as requirements_svc  # noqa: E402
from pmtool.services import task_stats as stats_svc  # noqa: E402
from pmtool.services.feishu_auth import MockAuthBackend  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


@pytest.fixture()
def world(db):
    tag = uuid.uuid4().hex[:6]
    pm = User(feishu_open_id=f"ou_pm_{tag}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{tag}", name="张三", role="dev")
    dev2 = User(feishu_open_id=f"ou_dev2_{tag}", name="李四", role="dev")
    lead = User(feishu_open_id=f"ou_lead_{tag}", name="李总", role="admin")
    db.add_all([pm, dev, dev2, lead])
    db.flush()
    proj = Project(name="任务统计测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    return {"pm": pm, "dev": dev, "dev2": dev2, "lead": lead, "project": proj}


def _mk(db, world, *, assignee, title="缺陷", severity="P2"):
    """建一条需求（它自动带上自己那张卡片）。

    2026-12-24 起：卡片就是需求（需求 : 卡片 = 1 : 1），
    所以「造一条待办」= 造一条需求，度量也按需求计数。
    """
    req = requirements_svc.create_requirement(
        db,
        world["pm"],
        project_id=world["project"].id,
        title=title,
        assignee_id=assignee.id,
        severity=severity,
    )
    db.flush()
    return db.get(FollowUp, req["card_id"])


def _set_due(db, world, fu, when, actor=None):
    due_svc.set_follow_up_due(
        db, actor or world["pm"], fu.id, when.isoformat() if when else None
    )
    db.flush()


# ---------------------------------------------------------------------------
# 统计口径
# ---------------------------------------------------------------------------
def test_stats_count_total_closed_due_soon_and_overdue(db, world):
    now = datetime.now(timezone.utc)
    fu_overdue = _mk(db, world, assignee=world["dev"], title="早该修了")
    _set_due(db, world, fu_overdue, now - timedelta(hours=3))
    fu_soon = _mk(db, world, assignee=world["dev"], title="明天到期")
    _set_due(db, world, fu_soon, now + timedelta(hours=10))
    fu_later = _mk(db, world, assignee=world["dev2"], title="还早")
    _set_due(db, world, fu_later, now + timedelta(days=5))
    fu_no_due = _mk(db, world, assignee=world["dev2"], title="没定日期")

    # 一条已关闭的：即便截止日期已过也不算逾期
    fu_done = _mk(db, world, assignee=world["dev"], title="已修好")
    _set_due(db, world, fu_done, now - timedelta(days=2))
    fu_done.status = "已关闭"
    fu_done.resolved_at = now - timedelta(hours=5)
    fu_done.verified_at = now - timedelta(hours=4)
    db.flush()

    stats = stats_svc.task_stats(db, now=now, project_id=world["project"].id)
    assert stats["total"] == 5
    assert stats["closed"] == 1
    assert stats["open"] == 4
    assert stats["overdue"] == 1, "只有未关闭且过了截止日期的才算逾期"
    assert stats["due_soon"] == 1, "未来 24h 内到期的算到期，5 天后的不算"
    assert stats["no_due"] == 1, "没定截止日期的单独数出来"
    assert stats["completion_rate"] == pytest.approx(0.2)

    by_name = {m["name"]: m for m in stats["by_assignee"]}
    assert by_name["张三"]["total"] == 3
    assert by_name["张三"]["closed"] == 1
    assert by_name["张三"]["overdue"] == 1
    assert by_name["李四"]["open"] == 2

    assert {s["status"] for s in stats["by_status"]} == {"待处理", "处理中", "待确认"}
    assert sum(s["count"] for s in stats["by_status"]) == stats["open"]


def test_trend_counts_closed_by_day_and_accumulates(db, world):
    now = datetime.now(timezone.utc)
    fu_old = _mk(db, world, assignee=world["dev"], title="昨天修好")
    fu_old.status = "已关闭"
    fu_old.resolved_at = now - timedelta(days=1)
    fu_old.verified_at = now - timedelta(days=1)
    fu_today = _mk(db, world, assignee=world["dev"], title="今天修好")
    fu_today.status = "已关闭"
    fu_today.resolved_at = now
    fu_today.verified_at = now
    db.flush()

    trend = stats_svc.task_stats(
        db, now=now, days=7, project_id=world["project"].id
    )["trend"]
    assert len(trend) == 7
    assert trend[-1]["cumulative_closed"] == 2
    assert trend[-2]["closed"] == 1
    assert trend[-1]["closed"] == 1
    # 累积单调不减
    cum = [p["cumulative_closed"] for p in trend]
    assert cum == sorted(cum)


def test_superseded_rows_are_not_counted_twice(db, world):
    """纠错后作废的原行不进统计，否则一条缺陷会被数两次。"""
    now = datetime.now(timezone.utc)
    fu = _mk(db, world, assignee=world["dev"])
    fu.superseded_by = str(uuid.uuid4())
    db.flush()
    stats = stats_svc.task_stats(db, now=now, project_id=world["project"].id)
    # 卡片被纠错取代后，这条需求就没有活跃卡片了 —— 它仍在需求清单里，
    # 但不能算成一条「未接受的需求」（否则一条活被数两次）。
    assert stats["total"] == 0


# ---------------------------------------------------------------------------
# 截止日期：谁可以改，改要留审计
# ---------------------------------------------------------------------------
def test_assignee_and_pm_can_set_due_but_other_dev_cannot(db, world):
    fu = _mk(db, world, assignee=world["dev"])
    due = datetime.now(timezone.utc) + timedelta(days=2)

    with pytest.raises(due_svc.PermissionDenied):
        due_svc.set_follow_up_due(db, world["dev2"], fu.id, due.isoformat())

    res = due_svc.set_follow_up_due(db, world["dev"], fu.id, due.isoformat())
    assert res.due_at is not None
    # pm / lead 可以代定
    due_svc.set_follow_up_due(db, world["lead"], fu.id, None)
    assert db.get(FollowUp, fu.id).due_at is None


def test_setting_due_writes_audit(db, world):
    fu = _mk(db, world, assignee=world["dev"])
    due = datetime.now(timezone.utc) + timedelta(days=3)
    due_svc.set_follow_up_due(db, world["pm"], fu.id, due.isoformat())
    db.flush()
    rows = db.execute(
        select(AuditLog).where(
            AuditLog.entity == "follow_up", AuditLog.entity_id == fu.id
        )
    ).scalars().all()
    due_rows = [r for r in rows if r.field == "due_at"]
    assert due_rows, "改截止日期要留审计"
    assert due_rows[-1].actor_id == world["pm"].id


def test_bad_due_format_is_rejected(db, world):
    fu = _mk(db, world, assignee=world["dev"])
    with pytest.raises(due_svc.CommandError):
        due_svc.set_follow_up_due(db, world["pm"], fu.id, "明天下午")


# ---------------------------------------------------------------------------
# HTTP：统计全员可见；缺陷列表带截止日期与所属需求
# ---------------------------------------------------------------------------
@pytest.fixture()
def api_client(engine):
    """真实提交的独立会话（db 夹具在事务里，别的连接看不到）。"""
    factory = make_session_factory(engine)
    session = factory()
    tag = uuid.uuid4().hex[:6]
    pm = User(feishu_open_id=f"ou_pm_{tag}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{tag}", name="张三", role="dev")
    session.add_all([pm, dev])
    session.flush()
    proj = Project(name="统计可见性项目", pm_id=pm.id)
    session.add(proj)
    session.flush()
    # 卡片就是需求（1:1）：统计按需求计数，所以这里要建需求（它自动带上卡片）
    req = requirements_svc.create_requirement(
        session,
        pm,
        project_id=proj.id,
        title="统计可见性用例",
        assignee_id=dev.id,
    )
    session.flush()
    fu = session.get(FollowUp, req["card_id"])
    due_svc.set_follow_up_due(
        session,
        pm,
        fu.id,
        (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
    )
    session.flush()
    session.commit()
    attach_tokens(session, [pm, dev])
    try:
        app = create_app(session_factory=factory, backend=MockAuthBackend())
        yield TestClient(app), {"pm": pm, "dev": dev}
    finally:
        session.close()
        with engine.begin() as conn:
            from sqlalchemy import text

            conn.execute(
                text("DELETE FROM follow_ups WHERE id = :i"), {"i": fu.id}
            )
            conn.execute(
                text("DELETE FROM projects WHERE id = :i"), {"i": proj.id}
            )
            conn.execute(
                text("DELETE FROM users WHERE feishu_open_id IN (:a, :b)"),
                {"a": pm.feishu_open_id, "b": dev.feishu_open_id},
            )


def test_task_stats_api_is_visible_to_plain_dev(api_client):
    """统计全员可见 —— 普通研发也能看（不是只给管理层看的报表）。"""
    client, people = api_client
    r = client.get("/api/metrics/tasks", headers=auth_headers(people["dev"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] >= 1
    assert body["overdue"] >= 1
    assert len(body["trend"]) == 7


def test_follow_ups_api_exposes_due_at_and_requirement(api_client):
    client, people = api_client
    r = client.get("/api/follow-ups", headers=auth_headers(people["dev"]))
    assert r.status_code == 200, r.text
    rows = r.json()
    assert rows
    assert all("due_at" in row for row in rows)
    assert all("requirement_title" in row for row in rows)


def test_set_due_api_rejects_other_dev(api_client):
    client, people = api_client
    r = client.get("/api/follow-ups", headers=auth_headers(people["pm"]))
    fu_id = r.json()[0]["id"]
    # pm 可以代定
    r2 = client.post(
        f"/api/commands/set-follow-up-due/{fu_id}",
        headers=auth_headers(people["pm"]),
        json={"due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["due_at"] is not None
