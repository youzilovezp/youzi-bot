"""T4 验收测试：飞书通知（mock 验证）。

覆盖契约：
1. notification_outbox 含幂等键 / 重试 / 限频
2. 事件→接收人映射可配
3. mock 下限频与断网不丢不重
4. open_id 映射失败有降级
5. 凭据全部读环境变量
"""

from __future__ import annotations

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
    TestRound,
    User,
)
from pmtool.services import commands as cmd  # noqa: E402
from pmtool.services import notify  # noqa: E402


def _uid() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def world(db):
    pm = User(feishu_open_id=f"ou_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="pm")
    dev = User(feishu_open_id=f"ou_dev_{uuid.uuid4().hex[:6]}", name="张三", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{uuid.uuid4().hex[:6]}", name="李总", role="lead")
    db.add_all([pm, dev, qa, lead])
    db.flush()

    proj = Project(name="通知测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    db.add(asg)
    db.flush()
    return {"pm": pm, "dev": dev, "qa": qa, "lead": lead, "project": proj, "assignment": asg}


# ---------------------------------------------------------------------------
# 1. outbox 幂等键
# ---------------------------------------------------------------------------
def test_outbox_has_unique_idempotency_key(db, world):
    """同一幂等键只能落一条（重复调度不会重复发）。"""
    db.add(NotificationOutbox(
        event_type="round.submitted", idempotency_key="same-key", payload="{}"
    ))
    db.flush()
    db.add(NotificationOutbox(
        event_type="round.submitted", idempotency_key="same-key", payload="{}"
    ))
    with pytest.raises(Exception):
        db.flush()


def test_commands_generate_distinct_keys_for_repeated_events(db, world):
    """同一工单反复复验 → 幂等键序号自增，不冲突。"""
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    fid = rej.follow_up_ids[0]

    cmd.resolve_follow_up(db, world["dev"], fid)
    cmd.verify_follow_up(db, world["qa"], fid, passed=False)
    db.flush()
    cmd.resolve_follow_up(db, world["dev"], fid)
    cmd.verify_follow_up(db, world["qa"], fid, passed=True)
    db.flush()

    outs = db.execute(
        select(NotificationOutbox).where(
            NotificationOutbox.event_type.in_(["follow_up.verified", "follow_up.closed"])
        )
    ).scalars().all()
    keys = [o.idempotency_key for o in outs]
    # 复验不通过 → follow_up.verified；复验通过 → follow_up.closed（分开的事件类型）
    assert len(outs) == 2
    assert len(keys) == len(set(keys)), "幂等键不能冲突"
    assert {o.event_type for o in outs} == {"follow_up.verified", "follow_up.closed"}


# ---------------------------------------------------------------------------
# 2. 事件 → 接收人映射可配
# ---------------------------------------------------------------------------
def test_default_route_maps_round_submitted_to_qa_and_lead(db, world):
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    out = db.execute(
        select(NotificationOutbox).where(NotificationOutbox.event_type == "round.submitted")
    ).scalars().one()

    recipients = notify.resolve_recipients(db, "round.submitted", {"round_id": rnd.round_id})
    roles = {u.role for u in recipients}
    assert "qa" in roles and "lead" in roles


def test_reject_route_notifies_issue_assignee_and_pm(db, world):
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    rej = cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", assignee_id=world["dev"].id)],
    )
    db.flush()
    payload = {
        "round_id": rnd.round_id,
        "project_id": world["project"].id,
        "follow_up_ids": rej.follow_up_ids,
    }
    recipients = notify.resolve_recipients(db, "round.rejected", payload)
    ids = {u.id for u in recipients}
    assert world["dev"].id in ids  # 责任研发
    assert world["pm"].id in ids   # 项目 PM


def test_routes_are_configurable(db, world):
    """调用方可传入自定义映射覆盖默认。"""
    custom = {"round.submitted": notify.EventRoute(roles=("pm",))}
    recipients = notify.resolve_recipients(
        db, "round.submitted", {}, routes=custom
    )
    assert [u.role for u in recipients] == ["pm"]


def test_unknown_event_has_no_recipients(db, world):
    assert notify.resolve_recipients(db, "unknown.event", {}) == []


# ---------------------------------------------------------------------------
# 3. mock 下限频与断网：不丢不重
# ---------------------------------------------------------------------------
def test_dispatch_sends_and_marks_sent(db, world):
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    n = notify.MockNotifier()
    report = notify.dispatch_outbox(db, n)
    db.flush()
    assert report.sent >= 1
    assert len(n.sent) >= 1
    out = db.execute(
        select(NotificationOutbox).where(NotificationOutbox.event_type == "round.submitted")
    ).scalars().one()
    assert out.status == "已发"
    assert out.sent_at is not None


def test_dispatch_is_idempotent_no_double_send(db, world):
    """已发的不再发（不重）。"""
    cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    n = notify.MockNotifier()
    notify.dispatch_outbox(db, n)
    db.flush()
    first = len(n.sent)
    report2 = notify.dispatch_outbox(db, n)
    db.flush()
    assert len(n.sent) == first, "第二轮不应重复发送"
    assert report2.sent == 0


def test_network_failure_keeps_pending_for_retry(db, world):
    """断网：不丢——状态保持待发，attempts+1，可重试。"""
    cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    n = notify.MockNotifier()
    n.should_fail = True
    report = notify.dispatch_outbox(db, n)
    db.flush()
    assert report.failed >= 1
    out = db.execute(
        select(NotificationOutbox).where(NotificationOutbox.event_type == "round.submitted")
    ).scalars().one()
    assert out.status == "待发"
    assert out.attempts >= 1
    assert out.last_error is not None


def test_retry_succeeds_after_failure(db, world):
    cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    n = notify.MockNotifier()
    n.should_fail = True
    notify.dispatch_outbox(db, n)
    db.flush()
    n.should_fail = False
    notify.dispatch_outbox(db, n)
    db.flush()
    out = db.execute(
        select(NotificationOutbox).where(NotificationOutbox.event_type == "round.submitted")
    ).scalars().one()
    assert out.status == "已发"


def test_max_attempts_marks_failed_with_fallback_todo(db, world):
    """超过最大重试次数 → 标记失败，并产出系统内待办（不丢）。"""
    cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    n = notify.MockNotifier()
    n.should_fail = True
    for _ in range(notify.MAX_ATTEMPTS):
        report = notify.dispatch_outbox(db, n)
        db.flush()
    assert report.fallback_todos, "应当留下系统内待办"
    out = db.execute(
        select(NotificationOutbox).where(NotificationOutbox.event_type == "round.submitted")
    ).scalars().one()
    assert out.status == "失败"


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
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    # 把 qa 的 open_id 设为唯一接收人，并先打满窗口
    limiter = notify.RateLimiter(max_per_second=1, clock=lambda: 0.0)
    limiter.allow(world["qa"].feishu_open_id)
    n = notify.MockNotifier()
    report = notify.dispatch_outbox(db, n, limiter=limiter)
    assert report.deferred >= 1


# ---------------------------------------------------------------------------
# 4. open_id 映射失败有降级
# ---------------------------------------------------------------------------
def test_missing_open_id_falls_back_without_crashing(db, world):
    """接收人没有 open_id → 记降级待办，不抛异常，不影响其他人。"""
    world["qa"].feishu_open_id = None
    db.flush()
    cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()

    n = notify.MockNotifier()
    report = notify.dispatch_outbox(db, n)
    db.flush()
    assert report.fallback_todos, "缺 open_id 应当留下降级待办"
    # lead 仍能收到
    assert any(ou == world["lead"].feishu_open_id for ou, _, _ in n.sent)


def test_no_recipients_marks_skipped_with_todo(db, world):
    """没有任何可通知对象 → 标记跳过 + 系统内待办。"""
    # 造一条只通知 dev 角色的事件，但把所有 dev 停用
    for u in db.query(User).filter(User.role == "dev"):
        u.active = False
    db.flush()
    db.add(NotificationOutbox(
        event_type="round.submitted",
        idempotency_key="no-recipients",
        payload="{}",
    ))
    # 让角色全是 dev 的自定义路由生效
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


def test_reject_round_real_payload_resolves_dev_and_pm(db, world):
    """回归：命令层写入的真实 payload 必须能被 resolve_recipients 解析出责任研发与 PM。

    审计员指出：reject_round 原先的 payload 只有 round_id/rejection_id/follow_up_count，
    而 resolve_recipients 需要 project_id 与 follow_up_ids → 实际只通知到 lead。
    """
    rnd = cmd.submit_acceptance(db, world["dev"], world["project"].id, world["assignment"].id)
    db.flush()
    cmd.reject_round(
        db, world["qa"], rnd.round_id,
        [cmd.IssueInput(title="问题", responsibility="研发", assignee_id=world["dev"].id)],
    )
    db.flush()

    out = db.execute(
        select(NotificationOutbox).where(NotificationOutbox.event_type == "round.rejected")
    ).scalars().one()
    import json as _json

    payload = _json.loads(out.payload)
    assert payload.get("project_id"), payload
    assert payload.get("follow_up_ids"), payload

    recipients = notify.resolve_recipients(db, "round.rejected", payload)
    ids = {u.id for u in recipients}
    assert world["dev"].id in ids, f"责任研发未通知: {ids}"
    assert world["pm"].id in ids, f"项目 PM 未通知: {ids}"


def test_notifier_content_is_valid_json_escaped():
    """回归：真实通知器的 content 必须是合法 JSON（标题里的引号不能弄坏 JSON）。"""
    content = notify.FeishuNotifier.build_content('标题含"引号"', '正文 {a: 1}')
    import json as _json

    parsed = _json.loads(content)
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
