"""「开始处理」命令 + 项目列表健康度列的测试。

补两处前端修复带出的后端契约：
1. start_follow_up：待处理 → 处理中（看板第一列的内部命令；
   以前前端把「处理中」映射到 verify(passed=False)，服务端只接受「待确认」，永远 409）；
2. GET /api/projects 的派生健康度列（未关 P0/P1 / 逾期里程碑 / 停留天数 / 最近更新），
   与概览页同一口径。
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_engine, make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    DevAssignment,
    FollowUp,
    Milestone,
    Project,
    User,
)
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402
from pmtool.services import follow_up_start as start_svc  # noqa: E402
from pmtool.services.permissions import PermissionDenied  # noqa: E402
from pmtool.state_machines import IllegalTransition  # noqa: E402

# 测试库名跟 conftest 一致：PMTOOL_TEST_DSN 可覆盖（整条 DSN）。
# 不硬编码库名是必须的——本机常有多个 pytest 进程并行跑，共用一个库会互相清库。
TEST_DSN = os.environ.get(
    "PMTOOL_TEST_DSN",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_test",
)


def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def world(db):
    pm = User(id=_uid(), name="张敏", role="pm")
    dev = User(id=_uid(), name="李四", role="dev")
    other_dev = User(id=_uid(), name="王五", role="dev")
    qa = User(id=_uid(), name="王芳", role="qa")
    lead = User(id=_uid(), name="李总", role="lead")
    db.add_all([pm, dev, other_dev, qa, lead])
    db.flush()
    proj = Project(id=_uid(), name="工单测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    asg = DevAssignment(id=_uid(), project_id=proj.id, dev_id=dev.id, role="主责")
    db.add(asg)
    db.flush()
    return {
        "pm": pm,
        "dev": dev,
        "other_dev": other_dev,
        "qa": qa,
        "lead": lead,
        "project": proj,
        "assignment": asg,
    }


def _make_follow_up(db, world, status="待处理", **kw) -> FollowUp:
    fu = FollowUp(
        id=_uid(),
        title=kw.get("title", "接口返回 500"),
        project_id=world["project"].id,
        severity=kw.get("severity", "P1"),
        responsibility=kw.get("responsibility", "研发"),
        status=status,
        assignee_id=kw.get("assignee_id", world["dev"].id),
        origin_assignment_id=world["assignment"].id,
    )
    db.add(fu)
    db.flush()
    return fu


# ---------------------------------------------------------------------------
# start_follow_up（服务层）
# ---------------------------------------------------------------------------
def test_start_moves_pending_to_in_progress(db, world):
    fu = _make_follow_up(db, world, status="待处理")
    res = start_svc.start_follow_up(db, world["dev"], fu.id)
    db.flush()
    assert res.status == "处理中"
    assert db.get(FollowUp, fu.id).status == "处理中"


def test_start_records_audit_and_event(db, world):
    """状态转移必须留痕：审计一条 + 工单事件一条（与 resolve 一致）。"""
    from pmtool.services import audit as audit_svc

    fu = _make_follow_up(db, world, status="待处理")
    start_svc.start_follow_up(db, world["dev"], fu.id)
    db.flush()
    trail = audit_svc.trail(db, "follow_up", fu.id)
    assert any(r.field == "status" and r.old_value == "待处理" and r.new_value == "处理中" for r in trail)
    assert audit_svc.reopen_count(db, fu.id) == 0  # 开始处理不算「复验不通过」


def test_start_denied_for_unrelated_dev(db, world):
    fu = _make_follow_up(db, world, status="待处理", assignee_id=world["dev"].id)
    with pytest.raises(PermissionDenied):
        start_svc.start_follow_up(db, world["other_dev"], fu.id)


def test_start_allowed_for_qa_and_lead(db, world):
    for actor in ("qa", "lead"):
        fu = _make_follow_up(db, world, status="待处理")
        res = start_svc.start_follow_up(db, world[actor], fu.id)
        db.flush()
        assert res.status == "处理中", f"{actor} 应能开始处理"


def test_start_only_from_pending(db, world):
    """从「待确认」/「已关闭」不能「开始处理」（这不是合法转移）。"""
    for status in ("处理中", "待确认", "已关闭"):
        fu = _make_follow_up(db, world, status=status)
        with pytest.raises(IllegalTransition):
            start_svc.start_follow_up(db, world["dev"], fu.id)


def test_start_missing_follow_up_raises_not_found(db, world):
    from pmtool.services.commands import NotFound

    with pytest.raises(NotFound):
        start_svc.start_follow_up(db, world["dev"], _uid())


def test_start_rejects_superseded_row(db, world):
    """被纠错作废的历史行不能再推进状态（否则状态写到历史行、活跃行不动）。"""
    from pmtool.services.commands import CommandError

    fu = _make_follow_up(db, world, status="待处理")
    fu.superseded_by = _uid()
    db.flush()
    with pytest.raises(CommandError):
        start_svc.start_follow_up(db, world["dev"], fu.id)


# ---------------------------------------------------------------------------
# HTTP 端点
# ---------------------------------------------------------------------------
@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=f"ou_st_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="pm")
    dev = User(feishu_open_id=f"ou_st_dev_{uuid.uuid4().hex[:6]}", name="李四", role="dev")
    qa = User(feishu_open_id=f"ou_st_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_st_lead_{uuid.uuid4().hex[:6]}", name="李总", role="lead")
    session.add_all([pm, dev, qa, lead])
    session.flush()
    proj = Project(name="列表健康度项目", pm_id=pm.id)
    session.add(proj)
    session.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    session.add(asg)
    session.flush()
    fu = FollowUp(
        title="列表用高优工单",
        project_id=proj.id,
        severity="P0",
        responsibility="研发",
        status="待处理",
        assignee_id=dev.id,
        origin_assignment_id=asg.id,
    )
    session.add(fu)
    # 逾期里程碑（计划日期在过去且未完成）+ 一个已完成但过去的（不计逾期）
    session.add(
        Milestone(
            project_id=proj.id,
            name="逾期里程碑",
            planned_at=date.today() - timedelta(days=3),
            status="进行中",
        )
    )
    session.add(
        Milestone(
            project_id=proj.id,
            name="已完成里程碑",
            planned_at=date.today() - timedelta(days=9),
            status="已完成",
        )
    )
    session.add(
        Milestone(
            project_id=proj.id,
            name="未来里程碑",
            planned_at=date.today() + timedelta(days=5),
            status="未开始",
        )
    )
    session.commit()
    attach_tokens(session, [pm, dev, qa, lead])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {"pm": pm, "dev": dev, "qa": qa, "lead": lead, "project": proj, "fu": fu}
    finally:
        with engine.begin() as conn:
            from sqlalchemy import text

            for t in (
                "follow_up_events",
                "follow_ups",
                "rejections",
                "test_rounds",
                "milestones",
                "blockers",
                "progress_entries",
                "requirement_docs",
                "notification_outbox",
                "audit_logs",
                "dev_assignments",
                "projects",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(user) -> dict:
    return auth_headers(user)


def test_api_start_follow_up_success(client):
    c, w = client
    r = c.post(f"/api/commands/start-follow-up/{w['fu'].id}", headers=_h(w["dev"]))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "处理中"
    listed = c.get(f"/api/follow-ups?project_id={w['project'].id}", headers=_h(w["qa"])).json()
    assert listed[0]["status"] == "处理中"


def test_api_start_follow_up_409_on_wrong_status(client):
    c, w = client
    # 先让它变成「处理中」，再来一次「开始处理」：状态机拒绝（409）
    assert c.post(f"/api/commands/start-follow-up/{w['fu'].id}", headers=_h(w["dev"])).status_code == 200
    r = c.post(f"/api/commands/start-follow-up/{w['fu'].id}", headers=_h(w["dev"]))
    assert r.status_code == 409, r.text


def test_api_start_follow_up_403_for_unrelated(client):
    """其他人（不是被指派研发、不是验收人/lead）→ 403。"""
    c, w = client
    # 造一个与项目无关的 dev
    r = c.post(f"/api/commands/start-follow-up/{w['fu'].id}", headers=_h(w["pm"]))
    # pm 也不在「被指派研发 / 验收人 / lead」里
    assert r.status_code == 403, r.text


def test_api_start_follow_up_404_missing(client):
    c, w = client
    r = c.post(f"/api/commands/start-follow-up/{uuid.uuid4()}", headers=_h(w["dev"]))
    assert r.status_code == 404


def test_api_projects_includes_health_columns(client):
    """GET /api/projects 的每行都要带派生健康度（docs/06 §3.1 的列）。"""
    c, w = client
    rows = c.get("/api/projects", headers=_h(w["pm"])).json()
    row = next(r for r in rows if r["id"] == w["project"].id)
    # 基础列
    assert row["name"] == "列表健康度项目"
    assert row["pm_id"] == w["pm"].id
    assert row["pm_name"] == "张敏"
    assert row["stage"]  # 派生阶段
    # 派生健康度：1 条未关 P0/P1、1 个逾期里程碑（已完成与未来的不算）
    assert row["open_high_severity"] == 1
    assert row["overdue_milestones"] == 1
    assert row["stay_days"] is not None
    assert row["last_activity_at"] is not None


def test_api_projects_health_matches_overview(client):
    """列表健康度与概览页必须同一口径（不能列表说 1、概览说 2）。"""
    c, w = client
    listed = next(
        r
        for r in c.get("/api/projects", headers=_h(w["pm"])).json()
        if r["id"] == w["project"].id
    )
    overview = c.get(
        f"/api/projects/{w['project'].id}/overview", headers=_h(w["pm"])
    ).json()
    assert listed["open_high_severity"] == overview["health"]["open_high_severity"]
    assert listed["overdue_milestones"] == overview["health"]["overdue_milestones"]
    assert listed["stay_days"] == overview["health"]["stay_days"]
