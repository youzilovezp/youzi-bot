"""T28 通知只在「指派」时发：其余流程事件一条都不发。

产品口径（2026-12 用户拍板）：
- 通知只有两类业务事件 —— 项目指派研发（dev.assigned）、工单指派负责人
  （follow_up.assigned）；收件人就是被指派的那个人，不广播给角色。
- 提交验收 / 打回 / 通过 / 关闭 / 复验 / 阻塞 / 超时 这些状态变化都不发。
- 订阅矩阵（人 × 事件 × 三态）与它的表、接口一起删掉；发送记录（outbox）
  与重试接口留下，用于排查私聊没发出去。
"""

from __future__ import annotations

import json
import os
import sys
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    DevAssignment,
    FollowUp,
    NotificationOutbox,
    Project,
    User,
)
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from pmtool.services import follow_up_create  # noqa: E402
from pmtool.services import ledger  # noqa: E402
from pmtool.services import notification_events as events_svc  # noqa: E402
from pmtool.services import notify  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


@pytest.fixture()
def world(db):
    tag = uuid.uuid4().hex[:6]
    pm = User(feishu_open_id=f"ou_pm_{tag}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{tag}", name="张三", role="dev")
    dev2 = User(feishu_open_id=f"ou_dev2_{tag}", name="李四", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{tag}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{tag}", name="李总", role="admin")
    db.add_all([pm, dev, dev2, qa, lead])
    db.flush()

    proj = Project(name="通知范围测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    db.add(asg)
    db.flush()
    return {
        "pm": pm, "dev": dev, "dev2": dev2, "qa": qa, "lead": lead,
        "project": proj, "assignment": asg,
    }


def _events_for(db, entity_id: str) -> list[NotificationOutbox]:
    return (
        db.execute(
            select(NotificationOutbox).where(
                NotificationOutbox.idempotency_key.like(f"%:{entity_id}:%")
            )
        )
        .scalars()
        .all()
    )


def _new_follow_up(db, world, *, assignee_id, actor):
    res = follow_up_create.create_follow_up(
        db,
        actor,
        project_id=world["project"].id,
        title="登录页白屏",
        source="日常",
        severity="P1",
        assignee_id=assignee_id,
    )
    db.flush()
    return db.get(FollowUp, res.follow_up_id)


# ---------------------------------------------------------------------------
# 路由表：只剩指派两类 + 系统告警
# ---------------------------------------------------------------------------
def test_only_assignment_events_are_routed():
    keys = set(notify.DEFAULT_ROUTES)
    assert keys == {"dev.assigned", "follow_up.assigned", events_svc.ALERT_EVENT_TYPE}


@pytest.mark.parametrize(
    "event_type",
    [
        "round.submitted",
        "round.rejected",
        "round.passed",
        "round.sla_overdue",
        "follow_up.resolved",
        "follow_up.verified",
        "follow_up.closed",
        "blocker.added",
        "blocker.cleared",
    ],
)
def test_process_events_reach_nobody(db, world, event_type):
    """提交验收/打回/通过/超时/关闭/阻塞这些事件：路由表里没有，谁都不发。"""
    payload = {
        "project_id": world["project"].id,
        "round_id": "r1",
        "follow_up_id": "f1",
        "blocker_id": "b1",
        "owner_id": world["dev"].id,
    }
    assert notify.resolve_recipients(db, event_type, payload) == []


# ---------------------------------------------------------------------------
# 工单指派：指派给别人才通知，收件人只有他本人
# ---------------------------------------------------------------------------
def test_assign_follow_up_to_other_enqueues_notice(db, world):
    fu = _new_follow_up(db, world, assignee_id=world["dev"].id, actor=world["pm"])

    outs = _events_for(db, fu.id)
    assert len(outs) == 1, "工单指派给别人要落一条通知"
    assert outs[0].event_type == "follow_up.assigned"
    payload = json.loads(outs[0].payload)
    assert payload["assignee_id"] == world["dev"].id
    assert payload["project_id"] == world["project"].id


def test_assign_follow_up_to_self_stays_silent(db, world):
    """自己给自己建的单子不发通知（否则一建单就被自己吵一次）。"""
    fu = _new_follow_up(db, world, assignee_id=world["dev"].id, actor=world["dev"])
    assert _events_for(db, fu.id) == []


def test_assign_follow_up_recipient_is_only_the_assignee(db, world):
    """收件人只有被指派的本人，不是 PM / QA / 全员。"""
    fu = _new_follow_up(db, world, assignee_id=world["dev"].id, actor=world["pm"])
    payload = json.loads(_events_for(db, fu.id)[0].payload)

    recipients = notify.resolve_recipients(db, "follow_up.assigned", payload)
    assert {u.id for u in recipients} == {world["dev"].id}


def test_follow_up_assigned_body_is_readable(db, world):
    fu = _new_follow_up(db, world, assignee_id=world["dev"].id, actor=world["pm"])
    payload = _events_for(db, fu.id)[0].payload
    ctx = notify._render_context(db, json.loads(payload), "follow_up.assigned")

    title = notify.notification_text.render_title("follow_up.assigned")
    body = notify.notification_text.render_body("follow_up.assigned", payload, ctx)
    assert "工单" in title and "指派" in title, f"标题要说清是指派：{title}"
    assert "{" not in body, f"正文不该是 JSON：{body}"
    assert world["project"].name in body
    assert "登录页白屏" in body


# ---------------------------------------------------------------------------
# 流程事件一条通知都不落
# ---------------------------------------------------------------------------
def test_submit_and_reject_round_only_notify_new_assignees(db, world):
    """提交验收不落通知；打回生成的工单指派给研发 → 每张工单各一条指派通知。"""
    round_id = cmd.submit_acceptance(
        db, world["dev"], world["project"].id, world["assignment"].id
    ).round_id
    db.flush()
    assert _events_for(db, round_id) == [], "提交验收不该发通知"

    res = cmd.reject_round(
        db,
        world["qa"],
        round_id,
        [cmd.IssueInput(title="列表分页错乱", severity="P2", responsibility="研发")],
    )
    db.flush()
    assert _events_for(db, res.rejection_id) == [], "打回本身不该发通知"

    out_types = {o.event_type for o in db.execute(select(NotificationOutbox)).scalars()}
    assert out_types <= {"dev.assigned", "follow_up.assigned", events_svc.ALERT_EVENT_TYPE}

    assigned = [
        o for o in db.execute(select(NotificationOutbox)).scalars()
        if o.event_type == "follow_up.assigned"
        and json.loads(o.payload).get("follow_up_id") in res.follow_up_ids
    ]
    assert len(assigned) == len(res.follow_up_ids), "打回生成的工单要通知背单的研发"


def test_blocker_changes_are_silent(db, world):
    blk = ledger.add_blocker(
        db, world["pm"], world["project"].id, "等待第三方接口",
        level="高", owner_id=world["dev"].id,
    )
    db.flush()
    assert _events_for(db, blk.id) == [], "新增阻塞不发通知"

    ledger.clear_blocker(db, world["pm"], blk.id)
    db.flush()
    assert _events_for(db, blk.id) == [], "解除阻塞不发通知"


# ---------------------------------------------------------------------------
# 订阅矩阵的接口已经拆掉；发送记录留着
# ---------------------------------------------------------------------------
@pytest.fixture()
def api_client(engine):
    """真实提交的独立会话（db 夹具在事务里，别的连接看不到）。"""
    factory = make_session_factory(engine)
    session = factory()
    tag = uuid.uuid4().hex[:6]
    lead = User(feishu_open_id=f"ou_lead_{tag}", name="李总", role="admin")
    session.add(lead)
    session.flush()
    session.commit()
    attach_tokens(session, [lead])
    try:
        app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
        yield TestClient(app), lead
    finally:
        session.close()
        with engine.begin() as conn:
            from sqlalchemy import text

            conn.execute(
                text("DELETE FROM users WHERE feishu_open_id = :o"),
                {"o": lead.feishu_open_id},
            )


def test_subscription_endpoints_are_gone(api_client):
    client, lead = api_client
    headers = auth_headers(lead)
    assert client.get("/api/notification/event-types", headers=headers).status_code == 404
    assert client.get("/api/notification/subscriptions", headers=headers).status_code == 404
    r = client.put(
        "/api/notification/subscriptions",
        headers=headers,
        json={"event_type": "dev.assigned", "mode": "按角色发"},
    )
    assert r.status_code == 404, "订阅接口应该已经删掉"


def test_outbox_list_and_retry_still_work(api_client):
    """发送记录还在：排查「私聊怎么没发出去」靠它。"""
    client, lead = api_client
    r = client.get("/api/notification/outbox", headers=auth_headers(lead))
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_unknown_event_reaches_nobody(db, world):
    """路由表里没有的事件（旧的 12 个）没人收：不再有按角色广播的兜底。"""
    assert (
        notify.resolve_recipients(db, "round.submitted", {"project_id": world["project"].id})
        == []
    )
