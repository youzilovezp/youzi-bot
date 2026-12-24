"""T4 验收测试：飞书通知（mock 验证）。

覆盖契约：
1. notification_outbox 含幂等键 / 重试 / 限频
2. 事件→接收人映射可配（默认只有指派类事件，见 test_t28）
3. mock 下限频与断网不丢不重
4. open_id 映射失败有降级
5. 凭据全部读环境变量
"""

from __future__ import annotations

import json
import os
import sys
import uuid

import pytest
from sqlalchemy import select

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pmtool.models import (  # noqa: E402
    DevAssignment,
    FollowUp,
    NotificationOutbox,
    Project,
    User,
)
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services import follow_up_create  # noqa: E402
from pmtool.services import notify  # noqa: E402
from pmtool.services.commands_base import enqueue_notice  # noqa: E402


def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def world(db):
    pm = User(feishu_open_id=f"ou_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{uuid.uuid4().hex[:6]}", name="张三", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{uuid.uuid4().hex[:6]}", name="李总", role="admin")
    db.add_all([pm, dev, qa, lead])
    db.flush()

    proj = Project(name="通知测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    db.add(asg)
    db.flush()
    return {"pm": pm, "dev": dev, "qa": qa, "lead": lead, "project": proj, "assignment": asg}


def _assign_to_dev(db, world, assignee=None) -> FollowUp:
    """建一张指派给某人的工单 —— 这是现在唯一会发通知的动作。"""
    res = follow_up_create.create_follow_up(
        db,
        world["pm"],
        title="登录页白屏",
        project_id=world["project"].id,
        assignee_id=(assignee or world["dev"]).id,
    )
    db.flush()
    return db.get(FollowUp, res.follow_up_id)


def _assigned_outbox(db, fu) -> NotificationOutbox:
    return db.execute(
        select(NotificationOutbox).where(
            NotificationOutbox.idempotency_key.like(f"follow_up.assigned:{fu.id}:%")
        )
    ).scalars().one()


# ---------------------------------------------------------------------------
# 1. outbox 幂等键
# ---------------------------------------------------------------------------
def test_outbox_has_unique_idempotency_key(db, world):
    """同一幂等键只能落一条（重复调度不会重复发）。"""
    db.add(NotificationOutbox(
        event_type="dev.assigned", idempotency_key="same-key", payload="{}"
    ))
    db.flush()
    db.add(NotificationOutbox(
        event_type="dev.assigned", idempotency_key="same-key", payload="{}"
    ))
    with pytest.raises(Exception):
        db.flush()


def test_enqueue_generates_distinct_keys_per_entity(db, world):
    """同一实体反复落通知 → 幂等键序号自增，不冲突（老的那条也不被覆盖）。"""
    enqueue_notice(db, "follow_up.assigned", "fu-x", "{}")
    enqueue_notice(db, "follow_up.assigned", "fu-x", "{}")
    db.flush()

    keys = [
        o.idempotency_key
        for o in db.execute(
            select(NotificationOutbox).where(
                NotificationOutbox.event_type == "follow_up.assigned",
                NotificationOutbox.idempotency_key.like("follow_up.assigned:fu-x:%"),
            )
        ).scalars()
    ]
    assert sorted(keys) == [
        "follow_up.assigned:fu-x:0",
        "follow_up.assigned:fu-x:1",
    ]


# ---------------------------------------------------------------------------
# 2. 事件 → 接收人映射可配
# ---------------------------------------------------------------------------
def test_assignment_route_targets_only_the_assignee(db, world):
    fu = _assign_to_dev(db, world)
    out = _assigned_outbox(db, fu)

    recipients = notify.resolve_recipients(
        db, "follow_up.assigned", json.loads(out.payload)
    )
    assert {u.id for u in recipients} == {world["dev"].id}


def test_routes_are_configurable(db, world):
    """调用方可传入自定义映射覆盖默认（显式传 routes 才按角色广播）。"""
    custom = {"round.submitted": notify.EventRoute(roles=("product",))}
    recipients = notify.resolve_recipients(db, "round.submitted", {}, routes=custom)
    assert [u.role for u in recipients] == ["product"]


def test_unknown_event_has_no_recipients(db, world):
    assert notify.resolve_recipients(db, "unknown.event", {}) == []


# ---------------------------------------------------------------------------
# 3. mock 下限频与断网：不丢不重
# ---------------------------------------------------------------------------
def test_dispatch_sends_and_marks_sent(db, world):
    fu = _assign_to_dev(db, world)
    n = notify.MockNotifier()
    report = notify.dispatch_outbox(db, n)
    db.flush()
    assert report.sent >= 1
    assert len(n.sent) >= 1
    out = _assigned_outbox(db, fu)
    assert out.status == "已发"
    assert out.sent_at is not None


def test_dispatch_is_idempotent_no_double_send(db, world):
    """已发的不再发（不重）。"""
    _assign_to_dev(db, world)
    n = notify.MockNotifier()
    notify.dispatch_outbox(db, n)
    db.flush()
    first = len(n.sent)
    report2 = notify.dispatch_outbox(db, n)
    db.flush()
    assert len(n.sent) == first, "第二轮不应重复发送"
    assert report2.sent == 0


def test_network_failure_keeps_pending_for_retry(db, world):
    """断网：不丢，状态保持待发，attempts+1，可重试。"""
    fu = _assign_to_dev(db, world)
    n = notify.MockNotifier()
    n.should_fail = True
    report = notify.dispatch_outbox(db, n)
    db.flush()
    assert report.failed >= 1
    out = _assigned_outbox(db, fu)
    assert out.status == "待发"
    assert out.attempts >= 1
    assert out.last_error is not None


def test_retry_succeeds_after_failure(db, world):
    fu = _assign_to_dev(db, world)
    n = notify.MockNotifier()
    n.should_fail = True
    notify.dispatch_outbox(db, n)
    db.flush()
    n.should_fail = False
    notify.dispatch_outbox(db, n)
    db.flush()
    assert _assigned_outbox(db, fu).status == "已发"


def test_max_attempts_marks_failed_with_fallback_todo(db, world):
    """超过最大重试次数 → 标记失败，并产出系统内待办（不丢）。"""
    fu = _assign_to_dev(db, world)
    n = notify.MockNotifier()
    n.should_fail = True
    for _ in range(notify.MAX_ATTEMPTS):
        report = notify.dispatch_outbox(db, n)
        db.flush()
    assert report.fallback_todos, "应当留下系统内待办"
    assert _assigned_outbox(db, fu).status == "失败"


def test_rate_limiter_blocks_beyond_qps():
    """同一 open_id 一秒内超过 5 条会被限流。"""
    clock = [0.0]
    limiter = notify.RateLimiter(max_per_second=5, clock=lambda: clock[0])
    results = [limiter.allow("ou_same") for _ in range(7)]
    assert results[:5] == [True] * 5
    assert results[5:] == [False, False]
    clock[0] = 1.1
    assert limiter.allow("ou_same") is True


def test_dispatch_defers_when_rate_limited(db, world):
    """被限流的接收人顺延到下一轮（deferred），不是失败。"""
    _assign_to_dev(db, world)
    limiter = notify.RateLimiter(max_per_second=1, clock=lambda: 0.0)
    limiter.allow(world["dev"].feishu_open_id)
    n = notify.MockNotifier()
    report = notify.dispatch_outbox(db, n, limiter=limiter)
    assert report.deferred >= 1


# ---------------------------------------------------------------------------
# 4. open_id 映射失败有降级
# ---------------------------------------------------------------------------
def test_missing_open_id_falls_back_without_crashing(db, world):
    """接收人没有 open_id → 记降级待办，不抛异常。"""
    world["dev"].feishu_open_id = None
    db.flush()
    _assign_to_dev(db, world)

    n = notify.MockNotifier()
    report = notify.dispatch_outbox(db, n)
    db.flush()
    assert report.fallback_todos, "缺 open_id 应当留下降级待办"
    assert n.sent == [], "没有可投递的 open_id，不该假装发成功"


def test_no_recipients_marks_skipped_with_todo(db, world):
    """没有任何可通知对象 → 标记跳过。"""
    for u in db.query(User).filter(User.role == "dev"):
        u.active = False
    db.flush()
    db.add(NotificationOutbox(
        event_type="round.submitted",
        idempotency_key="no-recipients",
        payload="{}",
    ))
    custom = {"round.submitted": notify.EventRoute(roles=("dev",))}
    recipients = notify.resolve_recipients(db, "round.submitted", {}, routes=custom)
    assert recipients == []

    n = notify.MockNotifier()
    report = notify.dispatch_outbox(db, n, routes=custom)
    db.flush()
    assert report.skipped >= 1


# ---------------------------------------------------------------------------
# 5. 凭据读环境变量（不硬编码）
# ---------------------------------------------------------------------------
def test_notifier_credential_from_env(monkeypatch):
    monkeypatch.delenv("FEISHU_APP_ID", raising=False)
    monkeypatch.delenv("FEISHU_APP_SECRET", raising=False)
    with pytest.raises(RuntimeError) as exc:
        notify.FeishuNotifier()
    assert "FEISHU_APP_ID" in str(exc.value)


def test_mock_notifier_selected_by_env(monkeypatch):
    monkeypatch.setenv("FEISHU_MOCK", "1")
    assert isinstance(notify.build_notifier(), notify.MockNotifier)
    monkeypatch.setenv("FEISHU_MOCK", "0")
    monkeypatch.setenv("FEISHU_APP_ID", "cli_x")
    monkeypatch.setenv("FEISHU_APP_SECRET", "sec")
    assert isinstance(notify.build_notifier(), notify.FeishuNotifier)


def test_credentials_never_hardcoded_in_source():
    """源码里不应出现硬编码的飞书密钥。"""
    import pathlib

    src = pathlib.Path(__file__).resolve().parent.parent / "src" / "pmtool"
    for path in src.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "cli_" not in text or "getenv" in text or "environ" in text


def test_reject_round_real_payload_resolves_to_the_assignee(db, world):
    """回归：打回生成的工单落的是真实 payload，resolve 时要能解析出背单的研发。

    之前 payload 只有 round_id / follow_up_count，resolve 需要 project_id 与
    follow_up_ids，于是实际一个收件人都没解析出来；现在改成逐张工单落
    follow_up.assigned，payload 里直接带 assignee_id。
    """
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    res = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", responsibility="研发", assignee_id=world["dev"].id)],
    )
    db.flush()

    out = db.execute(
        select(NotificationOutbox).where(
            NotificationOutbox.idempotency_key.like(
                f"follow_up.assigned:{res.follow_up_ids[0]}:%"
            )
        )
    ).scalars().one()
    payload = json.loads(out.payload)
    assert payload.get("assignee_id") == world["dev"].id
    assert payload.get("project_id") == world["project"].id

    recipients = notify.resolve_recipients(db, "follow_up.assigned", payload)
    assert {u.id for u in recipients} == {world["dev"].id}


def test_notifier_content_is_valid_json_escaped():
    """回归：真实通知器的 content 必须是合法 JSON（标题里的引号不能弄坏 JSON）。"""
    content = notify.FeishuNotifier.build_content('标题含"引号"', '正文 {a: 1}')
    parsed = json.loads(content)
    assert '标题含"引号"' in parsed["text"]


def test_sdk_modules_are_actually_used():
    """回归：飞书登录与通知必须用官方 SDK（不是手写 httpx）。"""
    import pathlib

    src = pathlib.Path(__file__).resolve().parent.parent / "src" / "pmtool"
    auth_src = (src / "services" / "feishu_auth.py").read_text(encoding="utf-8")
    notify_src = (src / "services" / "notify.py").read_text(encoding="utf-8")
    assert "lark_oapi" in auth_src, "登录必须用官方 SDK"
    assert "lark_oapi" in notify_src, "通知必须用官方 SDK"
    assert "self._client.authen.v1.access_token" in auth_src
    assert "self._client.authen.v1.user_info" in auth_src
    assert "self._client.im.v1.message.create" in notify_src
