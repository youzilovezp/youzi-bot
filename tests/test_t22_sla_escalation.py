"""验收 SLA：待验收轮次超时判定 + 超时自动升级（round.sla_overdue）。

覆盖：
- SLA 时长：默认 24h，`ACCEPTANCE_SLA_HOURS` 可覆盖
- 超时判定：只对「待验收」且 submitted_at 早于 now − SLA 生效（通过/打回不算）
- 自动升级：落 round.sla_overdue 通知进 outbox，同一轮只升级一次（幂等）
- 默认路由：lead + 项目 PM；正文可读（项目名、轮次、SLA 小时数）
- 接口：/api/rounds 与 /api/projects/{id}/rounds 带 is_overdue；
  手动触发端点仅 lead 可调
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    DevAssignment,
    NotificationOutbox,
    Project,
    TestRound,
    User,
)
from pmtool.services import feishu_auth  # noqa: E402
from pmtool.services import notification_text as ntext  # noqa: E402
from pmtool.services import notification_subscriptions as subs_svc  # noqa: E402
from pmtool.services import notify  # noqa: E402
from pmtool.services import sla  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402

NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)


def _dt(*args):
    return datetime(*args, tzinfo=timezone.utc)


@pytest.fixture()
def setup(engine):
    """建好用户/项目/接手记录；每用例自建并在结束时清表。"""
    factory = make_session_factory(engine)
    session = factory()
    tag = uuid.uuid4().hex[:6]
    pm = User(feishu_open_id=f"ou_pm_{tag}", name="张敏", role="pm")
    dev = User(feishu_open_id=f"ou_dev_{tag}", name="李四", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{tag}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{tag}", name="李总", role="lead")
    session.add_all([pm, dev, qa, lead])
    session.flush()

    proj = Project(name="SLA 测试项目", pm_id=pm.id)
    session.add(proj)
    session.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    session.add(asg)
    session.flush()

    attach_tokens(session, [pm, dev, qa, lead])
    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    try:
        yield {
            "client": client, "session": session, "factory": factory,
            "pm": pm, "dev": dev, "qa": qa, "lead": lead,
            "project": proj, "assignment": asg,
        }
    finally:
        # 先关 session 释放未提交事务：否则下面另一个连接的 DELETE 会被行锁挡住
        session.close()
        with engine.begin() as conn:
            from sqlalchemy import text

            for t in (
                "notification_outbox",
                "audit_logs",
                "test_rounds",
                "dev_assignments",
                "projects",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))


def _round(session, asg, project, *, submitted_at, result="待验收", round_no=1):
    r = TestRound(
        project_id=project.id, assignment_id=asg.id, round_no=round_no,
        submitted_at=submitted_at, result=result,
    )
    session.add(r)
    session.flush()
    return r


# ---------------------------------------------------------------------------
# SLA 时长
# ---------------------------------------------------------------------------
def test_sla_hours_default_24(monkeypatch):
    monkeypatch.delenv("ACCEPTANCE_SLA_HOURS", raising=False)
    assert sla.sla_hours() == 24.0


def test_sla_hours_env_override(monkeypatch):
    monkeypatch.setenv("ACCEPTANCE_SLA_HOURS", "0.5")
    assert sla.sla_hours() == 0.5


def test_sla_hours_invalid_env_falls_back(monkeypatch):
    monkeypatch.setenv("ACCEPTANCE_SLA_HOURS", "not-a-number")
    assert sla.sla_hours() == 24.0
    monkeypatch.setenv("ACCEPTANCE_SLA_HOURS", "-3")
    assert sla.sla_hours() == 24.0


# ---------------------------------------------------------------------------
# 超时判定
# ---------------------------------------------------------------------------
def test_overdue_only_counts_pending_beyond_sla(setup, monkeypatch):
    session, asg, proj = setup["session"], setup["assignment"], setup["project"]
    monkeypatch.setenv("ACCEPTANCE_SLA_HOURS", "24")
    old = _round(session, asg, proj, submitted_at=NOW - timedelta(hours=25), round_no=1)
    fresh = _round(session, asg, proj, submitted_at=NOW - timedelta(hours=1), round_no=2)
    passed = _round(
        session, asg, proj, submitted_at=NOW - timedelta(hours=30),
        result="通过", round_no=3,
    )
    assert sla.is_overdue(old, NOW) is True
    assert sla.is_overdue(fresh, NOW) is False
    assert sla.is_overdue(passed, NOW) is False, "终态不算超时"
    got = [r.id for r in sla.overdue_rounds(session, NOW)]
    assert got == [old.id]


# ---------------------------------------------------------------------------
# 自动升级（幂等）
# ---------------------------------------------------------------------------
def test_escalate_creates_outbox_once(setup, monkeypatch):
    session, asg, proj = setup["session"], setup["assignment"], setup["project"]
    monkeypatch.setenv("ACCEPTANCE_SLA_HOURS", "24")
    rnd = _round(session, asg, proj, submitted_at=NOW - timedelta(hours=25))
    session.flush()

    first = sla.escalate_overdue(session, NOW)
    assert first == [rnd.id]
    rows = session.query(NotificationOutbox).filter(
        NotificationOutbox.event_type == sla.SLA_EVENT_TYPE
    ).all()
    assert len(rows) == 1
    assert rows[0].idempotency_key.startswith(f"{sla.SLA_EVENT_TYPE}:{rnd.id}:")
    assert str(rnd.id) in rows[0].payload
    assert "sla_hours" in rows[0].payload

    # 再扫一次：同一轮不重复升级
    second = sla.escalate_overdue(session, NOW)
    assert second == []
    assert session.query(NotificationOutbox).filter(
        NotificationOutbox.event_type == sla.SLA_EVENT_TYPE
    ).count() == 1


def test_escalate_skips_round_within_sla(setup, monkeypatch):
    session, asg, proj = setup["session"], setup["assignment"], setup["project"]
    monkeypatch.setenv("ACCEPTANCE_SLA_HOURS", "24")
    _round(session, asg, proj, submitted_at=NOW - timedelta(hours=2))
    session.flush()
    assert sla.escalate_overdue(session, NOW) == []
    assert session.query(NotificationOutbox).count() == 0


# ---------------------------------------------------------------------------
# 事件目录 / 路由 / 正文
# ---------------------------------------------------------------------------
def test_event_type_registered_and_routed():
    assert "round.sla_overdue" in subs_svc.EVENT_TYPE_BY_KEY
    spec = subs_svc.EVENT_TYPE_BY_KEY["round.sla_overdue"]
    assert spec.label and spec.description
    route = notify.DEFAULT_ROUTES.get("round.sla_overdue")
    assert route is not None
    assert "lead" in route.roles
    assert route.include_pm is True


def test_escalation_notification_body_is_readable(setup):
    session = setup["session"]
    payload = {
        "round_id": "r1", "project_id": setup["project"].id,
        "round_no": 2, "sla_hours": 24,
    }
    body = ntext.render_body("round.sla_overdue", payload, {"project_name": "SLA 测试项目"})
    assert "SLA 测试项目" in body
    assert "第 2 轮" in body
    assert "24" in body
    assert "{" not in body
    assert ntext.render_title("round.sla_overdue") == "验收超时"


def test_recipients_lead_and_pm(setup):
    session = setup["session"]
    payload = {"project_id": setup["project"].id, "round_no": 1}
    users = notify.resolve_recipients(session, "round.sla_overdue", payload)
    names = {u.name for u in users}
    assert "李总" in names, "默认路由包含 lead"
    assert "张敏" in names, "默认路由包含项目 PM"


# ---------------------------------------------------------------------------
# 接口
# ---------------------------------------------------------------------------
def test_rounds_api_exposes_is_overdue(setup, monkeypatch):
    env = setup["session"], setup["assignment"], setup["project"]
    session, asg, proj = env
    monkeypatch.setenv("ACCEPTANCE_SLA_HOURS", "24")
    real_now = datetime.now(timezone.utc)
    old = _round(
        session, asg, proj, submitted_at=real_now - timedelta(hours=25), round_no=1
    )
    fresh = _round(
        session, asg, proj, submitted_at=real_now - timedelta(hours=1), round_no=2
    )
    session.commit()

    c = setup["client"]
    r = c.get("/api/rounds", headers=auth_headers(setup["qa"]))
    assert r.status_code == 200
    by_id = {x["id"]: x for x in r.json()}
    assert by_id[old.id]["is_overdue"] is True
    assert by_id[fresh.id]["is_overdue"] is False

    r2 = c.get(
        f"/api/projects/{proj.id}/rounds", headers=auth_headers(setup["qa"])
    )
    assert r2.status_code == 200
    by_id2 = {x["id"]: x for x in r2.json()}
    assert by_id2[old.id]["is_overdue"] is True
    assert by_id2[fresh.id]["is_overdue"] is False


def test_escalate_endpoint_is_lead_only(setup, monkeypatch):
    session, asg, proj = setup["session"], setup["assignment"], setup["project"]
    monkeypatch.setenv("ACCEPTANCE_SLA_HOURS", "24")
    rnd = _round(
        session, asg, proj,
        submitted_at=datetime.now(timezone.utc) - timedelta(hours=25),
    )
    session.commit()
    c = setup["client"]

    for who in ("dev", "pm", "qa"):
        r = c.post(
            "/api/commands/escalate-overdue",
            headers=auth_headers(setup[who]),
        )
        assert r.status_code == 403, f"{who} 不应能触发升级（{r.status_code}）"

    r = c.post("/api/commands/escalate-overdue", headers=auth_headers(setup["lead"]))
    assert r.status_code == 200
    data = r.json()
    assert data["escalated"] == [rnd.id]
    assert data["count"] == 1
    assert data["sla_hours"] == 24.0

    # 再点一次：幂等
    r2 = c.post("/api/commands/escalate-overdue", headers=auth_headers(setup["lead"]))
    assert r2.json()["count"] == 0


def test_periodic_worker_entrypoint(setup, monkeypatch):
    """定时任务入口 outbox_worker.run_sla_scan 与手动触发同逻辑（幂等）。"""
    from pmtool.services import outbox_worker

    session, asg, proj = setup["session"], setup["assignment"], setup["project"]
    monkeypatch.setenv("ACCEPTANCE_SLA_HOURS", "24")
    rnd = _round(
        session, asg, proj,
        submitted_at=datetime.now(timezone.utc) - timedelta(hours=25),
    )
    session.commit()

    got = outbox_worker.run_sla_scan(setup["factory"])
    assert got == [rnd.id]
    assert outbox_worker.run_sla_scan(setup["factory"]) == []
