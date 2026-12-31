"""T19 通知增强：可读正文 / 投递失败告警 lead / 指派事件。

对应审查发现的缺口：
1. 消息正文是截断的 JSON，收件人看不懂 → notification_text 渲染层
2. T4 验收标准写「降级要告警 lead」，代码里没有 → notify.enqueue_alert
3. 指派研发 / 指派工单负责人 → 通知被指派的本人（2026-12 口径：通知只在
   指派时发，别的状态变化不再发；见 test_t28_assignment_notify.py）

这些测试抓的是**用户真能看见的问题**：通知内容读不懂、通知丢了没人知道。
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
    NotificationOutbox,
    Project,
    User,
)
from pmtool.services import ledger  # noqa: E402
from pmtool.services import notification_events as events_svc  # noqa: E402
from pmtool.services import notification_text  # noqa: E402
from pmtool.services import notify  # noqa: E402


@pytest.fixture()
def world(db):
    pm = User(feishu_open_id=f"ou_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{uuid.uuid4().hex[:6]}", name="张三", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{uuid.uuid4().hex[:6]}", name="李总", role="admin")
    db.add_all([pm, dev, qa, lead])
    db.flush()

    proj = Project(name="增强测试项目", pm_id=pm.id)
    db.add(proj)
    db.flush()
    return {"pm": pm, "dev": dev, "qa": qa, "lead": lead, "project": proj}


def _outbox(db, event_type: str) -> list[NotificationOutbox]:
    return (
        db.execute(
            select(NotificationOutbox).where(
                NotificationOutbox.event_type == event_type
            )
        )
        .scalars()
        .all()
    )


def _mine(db, event_type: str, entity_id: str) -> list[NotificationOutbox]:
    """只取本用例产生的那条通知。

    幂等键格式是 `{event_type}:{entity_id}:{序号}`，
    按 entity_id 过滤才不会把别的用例留下的记录算进来
    （其它用例也会调 assign_dev / add_blocker 并提交）。
    """
    prefix = f"{event_type}:{entity_id}:"
    return [o for o in _outbox(db, event_type) if o.idempotency_key.startswith(prefix)]


def _isolate_pending(db, keep_id: str) -> None:
    """把别的用例留下的待发记录标成已发，只留本用例这一条待发。

    为什么需要：dispatch_outbox 每轮最多取 100 条（按创建时间排序），
    全量跑时别的用例在库里攒了几百条待发记录，
    本用例的记录排在后面就永远轮不到 —— 那是测试隔离问题，不是产品缺陷
    （生产里 outbox worker 每 30 秒跑一轮，排队的记录下一轮就发出去）。
    """
    for o in (
        db.execute(
            select(NotificationOutbox).where(NotificationOutbox.status == "待发")
        )
        .scalars()
        .all()
    ):
        if o.id != keep_id:
            o.status = "已发"
    db.flush()


# ---------------------------------------------------------------------------
# 1. 消息正文渲染层
# ---------------------------------------------------------------------------
def test_title_is_chinese_not_event_key():
    """标题要是中文标签，不是 dev.assigned 这种 key。"""
    assert notification_text.render_title("dev.assigned") == "指派了项目负责人"
    assert notification_text.render_title("follow_up.assigned") == "指派了工单负责人"
    assert notification_text.render_title("system.notify_failed") == "通知没发出去"


def test_body_is_readable_text_not_raw_json(db, world):
    """正文是人话，不是截断的 JSON。"""
    body = notification_text.render_body(
        "dev.assigned",
        json.dumps({"project_id": world["project"].id, "role": "主责"}),
        {"project_name": "增强测试项目"},
    )
    assert "{" not in body, f"正文里不该有 JSON：{body}"
    assert "主责" in body
    assert "增强测试项目" in body


def test_body_includes_project_and_title():
    """工单指派通知要带上项目名与工单标题（收件人得知道是哪件事）。"""
    ctx = {"project_name": "支付重构", "follow_up_title": "登录页白屏"}
    body = notification_text.render_body("follow_up.assigned", "{}", ctx)
    assert "支付重构" in body
    assert "登录页白屏" in body


def test_body_handles_broken_payload_without_raising():
    """payload 坏了不能拖垮通知发送。"""
    body = notification_text.render_body("dev.assigned", "{不是 JSON")
    assert body  # 有兜底文案
    body2 = notification_text.render_body("完全未知的事件", "{}")
    assert "完全未知的事件" in body2


def test_render_context_resolves_project_from_follow_up(db, world):
    """follow_up.* 的 payload 只有 follow_up_id，渲染上下文要顺着工单补项目名。

    否则发送记录里会写「项目：未知项目」/ 裸 UUID。
    """
    from pmtool.models import FollowUp

    fu = FollowUp(
        title="登录页白屏",
        project_id=world["project"].id,
        severity="P0",
        status="处理中",
    )
    db.add(fu)
    db.flush()

    ctx = notify._render_context(db, {"follow_up_id": fu.id}, "follow_up.assigned")
    assert ctx["follow_up_title"] == "登录页白屏"
    assert ctx["project_name"] == world["project"].name
    body = notification_text.render_body(
        "follow_up.assigned", {"follow_up_id": fu.id}, ctx
    )
    assert "增强测试项目" in body
    assert "登录页白屏" in body


def test_dispatch_sends_readable_body(db, world):
    """dispatch 真正发出去的应该是渲染后的文案（不是原始 payload）。

    断言要按内容找，不能取「第一条」：其它用例可能在库里留下待发记录，
    同一轮 dispatch 会把它们一起发掉。
    """
    out = NotificationOutbox(
        event_type="dev.assigned",
        idempotency_key="readable-body-1",
        payload=json.dumps(
            {"project_id": world["project"].id, "dev_id": world["dev"].id, "role": "主责"}
        ),
    )
    db.add(out)
    db.flush()
    _isolate_pending(db, out.id)

    n = notify.MockNotifier()
    notify.dispatch_outbox(db, n)
    db.flush()

    sent = [(t, b) for _o, t, b in n.sent if t == "指派了项目负责人"]
    assert sent, f"应当发出可读正文，实际发了：{[t for _o, t, _b in n.sent]}"
    body = sent[0][1]
    assert "{" not in body, f"正文不该是原始 JSON：{body}"
    assert world["project"].name in body, "正文要写项目名"


# ---------------------------------------------------------------------------
# 2. 告警 lead
# ---------------------------------------------------------------------------
def _alerts_for(db, failed_outbox_id: str) -> list[NotificationOutbox]:
    """只取「针对这一条失败记录」的告警。

    不能数全部告警：库里可能还有别的用例留下的失败记录，
    那些告警与本用例无关。
    """
    return [
        o
        for o in _outbox(db, events_svc.ALERT_EVENT_TYPE)
        if json.loads(o.payload).get("failed_outbox_id") == failed_outbox_id
    ]


def test_failed_delivery_creates_alert_for_lead(db, world):
    """投递失败 → 落一条给 lead 的告警通知。"""
    out = NotificationOutbox(
        event_type="dev.assigned",
        idempotency_key="alert-case-1",
        payload=json.dumps(
            {"project_id": world["project"].id, "dev_id": world["dev"].id}
        ),
    )
    db.add(out)
    db.flush()
    _isolate_pending(db, out.id)

    n = notify.MockNotifier()
    n.should_fail = True
    notify.dispatch_outbox(db, n)
    db.flush()

    alerts = _alerts_for(db, out.id)
    assert len(alerts) == 1, "投递失败必须留一条告警"
    payload = json.loads(alerts[0].payload)
    assert payload["reason"], "告警要写清失败原因"
    assert payload["failed_event_type"] == "dev.assigned"


def test_alert_is_not_duplicated_on_retry(db, world):
    """同一条通知反复失败只告警一次（不刷屏）。"""
    out = NotificationOutbox(
        event_type="dev.assigned",
        idempotency_key="alert-case-2",
        payload=json.dumps({"dev_id": world["dev"].id}),
    )
    db.add(out)
    db.flush()
    _isolate_pending(db, out.id)

    n = notify.MockNotifier()
    n.should_fail = True
    for _ in range(3):
        notify.dispatch_outbox(db, n)
        db.flush()

    alerts = _alerts_for(db, out.id)
    assert len(alerts) == 1, f"重复失败只告警一次，实际 {len(alerts)} 条"


def test_alert_failure_does_not_trigger_new_alert(db, world):
    """告警自己失败不再产生新告警（不能自我放大）。"""
    out = NotificationOutbox(
        event_type=events_svc.ALERT_EVENT_TYPE,
        idempotency_key="alert-case-3",
        payload=json.dumps({"reason": "x"}),
    )
    db.add(out)
    db.flush()

    n = notify.MockNotifier()
    n.should_fail = True
    notify.dispatch_outbox(db, n)
    db.flush()

    alerts = _alerts_for(db, out.id)
    assert len(alerts) == 0, "告警失败不能再造告警"


def test_alert_route_targets_lead(db, world):
    """告警的默认接收人是 lead。"""
    recipients = notify.resolve_recipients(db, events_svc.ALERT_EVENT_TYPE, {})
    ids = {u.id for u in recipients}
    assert world["lead"].id in ids
    assert world["dev"].id not in ids


# ---------------------------------------------------------------------------
# 3. 指派研发事件
# ---------------------------------------------------------------------------
def test_assign_dev_enqueues_notification(db, world):
    """指派研发要通知被指派的本人。"""
    res = ledger.assign_dev(db, world["lead"], world["project"].id, world["dev"].id)
    db.flush()

    outs = _mine(db, "dev.assigned", res.id)
    assert len(outs) == 1, "指派研发必须落一条通知"
    payload = json.loads(outs[0].payload)
    assert payload["dev_id"] == world["dev"].id
    assert payload["project_id"] == world["project"].id


def test_dev_assigned_recipient_is_the_assigned_dev(db, world):
    """只有被指派的那个研发收到（不是全员广播）。"""
    res = ledger.assign_dev(db, world["lead"], world["project"].id, world["dev"].id)
    db.flush()

    payload = json.loads(_mine(db, "dev.assigned", res.id)[0].payload)
    recipients = notify.resolve_recipients(db, "dev.assigned", payload)
    ids = {u.id for u in recipients}
    assert ids == {world["dev"].id}


def test_dev_assigned_body_readable(db, world):
    """指派通知的正文要写清项目与角色。"""
    res = ledger.assign_dev(db, world["lead"], world["project"].id, world["dev"].id)
    db.flush()
    _isolate_pending(db, _mine(db, "dev.assigned", res.id)[0].id)

    n = notify.MockNotifier()
    notify.dispatch_outbox(db, n)
    db.flush()

    mine = [(t, b) for _o, t, b in n.sent if "指派了项目负责人" == t]
    assert mine, f"应当发出指派通知，实际标题：{[t for _o, t, _b in n.sent]}"
    _title, body = mine[0]
    assert "主责" in body
    assert "{" not in body
    assert world["project"].name in body, "正文要写项目名"


# ---------------------------------------------------------------------------
# 5. 事件类型目录
# ---------------------------------------------------------------------------
def test_event_catalog_is_assignment_only():
    """事件目录只剩指派两类（2026-12 口径：别的状态变化不发通知）。"""
    keys = {e.key for e in events_svc.EVENT_TYPES}
    assert keys == {"dev.assigned", "follow_up.assigned"}


def test_event_types_have_labels_and_recipient_hints():
    """每个事件都要有中文名、说明与「通知谁」。"""
    for e in events_svc.EVENT_TYPES:
        assert e.label, f"{e.key} 缺中文名"
        assert e.description, f"{e.key} 缺说明"
        assert e.recipient_hint, f"{e.key} 缺 recipient_hint"


# ---------------------------------------------------------------------------
# 6. 失败原因要能照着做（不是只丢个错误码）
# ---------------------------------------------------------------------------
def test_bot_capability_error_is_actionable():
    """230006 要说清「去控制台开机器人能力」，不是只丢个数字。"""
    msg = notify._explain_code(230006)
    assert "230006" in msg
    assert "机器人能力" in msg, f"要指出去哪一步：{msg}"


def test_unknown_error_code_still_has_hint():
    """没收录的错误码也要给个去处，不能只有「None」。"""
    msg = notify._explain_code(99999999)
    assert "99999999" in msg
    assert "文档" in msg


def test_bot_capability_error_code_is_actionable():
    """11205 也要说清去哪一步（bot/v3/info 会先报它）。"""
    msg = notify._explain_code(11205)
    assert "11205" in msg
    assert "机器人能力" in msg


def test_health_reports_missing_credentials(monkeypatch):
    """没配凭据要说清楚缺什么，而不是抛异常。"""
    monkeypatch.delenv("FEISHU_APP_ID", raising=False)
    monkeypatch.delenv("FEISHU_APP_SECRET", raising=False)
    health = notify.check_health()
    assert health.token_ok is False
    assert health.message_ready is False
    assert any("FEISHU_APP_ID" in p for p in health.problems), health.problems


def test_probe_send_in_mock_mode_does_not_hit_network(monkeypatch):
    """mock 模式下自检不该真发（也要说清「没真发」）。"""
    monkeypatch.setenv("FEISHU_MOCK", "1")
    probe = notify.probe_send("ou_x", "标题", "正文")
    assert probe.ok is True
    assert probe.message_id == "mock"
    assert "mock" in probe.reason


def test_extract_code_from_error_message():
    """从异常消息里抠出错误码（界面要靠它给建议）。"""
    assert notify._extract_code("发送失败: 230013 — 目标用户不在可用范围") == 230013
    assert notify._extract_code("发送失败: 99992351 — open_id 无效") == 99992351
    assert notify._extract_code("没有数字") is None


def test_availability_error_hint_names_the_fix():
    """230013 的说明要指向「可用范围」，这是最常踩的一步。"""
    msg = notify._explain_code(230013)
    assert "可用范围" in msg
    assert "发布" in msg


def test_availability_hint_warns_bot_is_false_negative():
    """给机器人自己发一定报 230013 —— 说明里要写明这是假阴性。"""
    msg = notify._explain_code(230013)
    assert "机器人" in msg
    assert "假阴性" in msg


def test_oauth_probe_without_app_id(monkeypatch):
    """没配 app_id 就说清楚缺什么，不要抛异常。"""
    monkeypatch.delenv("FEISHU_APP_ID", raising=False)
    probe = notify.check_oauth("http://127.0.0.1:18000/api/auth/feishu/callback")
    assert probe.ready is False
    assert "FEISHU_APP_ID" in probe.reason


def test_dispatch_records_feishu_message_id(db, world):
    """发成功后要记下飞书的 message_id（出问题能拿它去飞书后台查）。"""
    out = NotificationOutbox(
        event_type="dev.assigned",
        idempotency_key="record-message-id-1",
        payload=json.dumps(
            {"project_id": world["project"].id, "dev_id": world["dev"].id}
        ),
    )
    db.add(out)
    db.flush()
    _isolate_pending(db, out.id)

    n = notify.MockNotifier()
    notify.dispatch_outbox(db, n)
    db.flush()

    db.refresh(out)
    assert out.status == "已发"
    assert out.feishu_message_id, "发成功了却没记 message_id"
    assert "mock-msg-" in out.feishu_message_id


def test_assignment_events_say_who_gets_notified():
    """指派类事件要写清通知谁（发送记录页要显示）。"""
    for key in ("dev.assigned", "follow_up.assigned"):
        spec = events_svc.EVENT_TYPE_BY_KEY[key]
        assert spec.recipient_hint, f"{key} 缺 recipient_hint"


# ---------------------------------------------------------------------------
# 7. 失败原因的短版：表格那一列只有两百来像素，长版塞不下
# ---------------------------------------------------------------------------
def test_short_error_hint_compresses_feishu_code():
    """存库的是长版，表格里显示的应该是「错误码 · 一句话」。"""
    raw = "发送失败: 99992351 — 这个人的飞书账号填错了或没填（去「人员」页查他的飞书账号）"
    short = notify.short_error_hint(raw)
    assert "99992351" in short
    assert "飞书账号填错了" in short
    assert len(short) < len(raw), f"短版没变短：{short}"
    # 长版里的排查步骤不该出现在短版里
    assert "人员" not in short, f"短版塞了长版的步骤：{short}"


def test_short_error_hint_keeps_non_feishu_message():
    """不是飞书错误码的失败原因（自己拼的文案）原样给出，别丢信息。"""
    raw = "用户 张三 缺 feishu_open_id"
    assert notify.short_error_hint(raw) == raw


def test_short_error_hint_handles_empty():
    """没有失败原因时给空串（前端显示「—」）。"""
    assert notify.short_error_hint(None) == ""
    assert notify.short_error_hint("") == ""


def test_short_hint_covers_every_known_code():
    """每个收录的错误码都要有短版，否则表格里会退回长版又被裁。"""
    for code in notify._ERROR_HINTS:
        assert code in notify._ERROR_HINTS_SHORT, f"{code} 没有短版"


def test_short_error_hint_keeps_message_with_digits():
    """非飞书的失败原因里可能带数字（用户 id、端口号）—— 不能误当错误码，
    否则真正的失败原因（异常原文）会被丢掉。"""
    raw = "KeyError: 12345678 这个人不在飞书通讯录里"
    out = notify.short_error_hint(raw)
    assert out == raw, f"非飞书错误被改写了：{out}"
    assert "通讯录" in out, f"原始原因丢了：{out}"


def test_short_error_hint_without_feishu_marker_keeps_text():
    """缺接收人、缺 open_id 这类是后端自己拼的文案，原样给出。"""
    raw = "没有可用接收人（open_id 映射缺失或在职人员为空）"
    assert notify.short_error_hint(raw) == raw


def test_successful_send_clears_stale_last_error(db, world):
    """发成功了就别再挂着上次的失败原因。

    实测踩到的场景：飞书账号填错，所有通知都发不出去（last_error 记着
    「账号填错了」）；后来账号修好，重试成功，记录变成「已发」——
    但 last_error 还挂着，页面上就成了「状态=已发，失败原因却写着发不出去」。
    """
    out = NotificationOutbox(
        event_type="dev.assigned",
        idempotency_key="stale-error-1",
        payload=json.dumps(
            {"project_id": world["project"].id, "dev_id": world["dev"].id}
        ),
        last_error="发送失败: 99992351 — 这个人的飞书账号填错了或没填",
    )
    db.add(out)
    db.flush()
    _isolate_pending(db, out.id)

    n = notify.MockNotifier()
    notify.dispatch_outbox(db, n)
    db.flush()

    db.refresh(out)
    assert out.status == "已发"
    assert out.last_error is None, f"发成功了却还挂着失败原因：{out.last_error}"


def test_failed_send_keeps_last_error(db, world):
    """反过来：这次没发出去，失败原因必须留着（那是有效信息）。"""
    out = NotificationOutbox(
        event_type="dev.assigned",
        idempotency_key="keep-error-1",
        payload=json.dumps(
            {"project_id": world["project"].id, "dev_id": world["dev"].id}
        ),
    )
    db.add(out)
    db.flush()
    _isolate_pending(db, out.id)

    class Boom:
        def send_to_user(self, open_id, title, body):
            raise RuntimeError("发送失败: 230013 — 用户不在可用范围")

    notify.dispatch_outbox(db, Boom())
    db.flush()

    db.refresh(out)
    assert out.last_error, "没发出去却没有失败原因"
    assert "230013" in out.last_error
