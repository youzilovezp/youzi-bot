"""T14 通知订阅与发送记录测试。

对应阶段 3。订阅粒度是「人 × 事件类型」。

之前的实现只有 services/notify.py 里的 DEFAULT_ROUTES 常量（硬编码），
用户改不了、也看不见自己会被通知什么；outbox 有模型有 worker，但没有任何
接口能查发送记录与失败原因。
"""

from __future__ import annotations

import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import User  # noqa: E402
from pmtool.services import feishu_auth, notify, passwords as pwd  # noqa: E402
from pmtool.services import notification_subscriptions as subs_svc  # noqa: E402

PASSWORDS = {"qa_t14": "qa123456", "dev_t14": "dev123456", "lead_t14": "lead123456"}


@pytest.fixture
def w(engine):
    factory = make_session_factory(engine)
    session = factory()
    qa = User(name="王芳", role="qa", username="qa_t14", password_hash=pwd.hash_password("qa123456"))
    dev = User(name="李四", role="dev", username="dev_t14", password_hash=pwd.hash_password("dev123456"))
    lead = User(name="李总", role="lead", username="lead_t14", password_hash=pwd.hash_password("lead123456"))
    session.add_all([qa, dev, lead])
    session.commit()
    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    yield client, factory, {"qa": qa, "dev": dev, "lead": lead}
    # 清理 outbox（本模块造的记录会污染下一个用例的状态过滤断言）
    session.execute(text("DELETE FROM notification_outbox WHERE idempotency_key LIKE 't14:%'"))
    for u in (qa, dev, lead):
        session.execute(text("DELETE FROM notification_subscriptions WHERE user_id = :i"), {"i": u.id})
        session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": u.id})
        session.execute(text("DELETE FROM users WHERE id = :i"), {"i": u.id})
    session.commit()
    session.close()


def auth(client, user):
    r = client.post(
        "/api/auth/login",
        json={"username": user.username, "password": PASSWORDS[user.username]},
    )
    assert r.status_code == 200, r.text
    return r


# ---------------------------------------------------------------------------
# 事件类型清单
# ---------------------------------------------------------------------------
def test_event_types_listed_with_labels(w):
    client, _f, ctx = w
    auth(client, ctx["dev"])
    r = client.get("/api/notification/event-types")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) >= 5
    keys = {x["key"] for x in rows}
    assert "round.submitted" in keys
    assert "round.rejected" in keys
    # 每个事件都要有中文名与说明（界面要显示）
    assert all(x["label"] and x["description"] for x in rows)
    # 未订阅时 my_state 为 None（走默认角色路由）
    assert all(x["my_state"] is None for x in rows)


# ---------------------------------------------------------------------------
# 订阅 / 退订
# ---------------------------------------------------------------------------
def test_subscribe_and_query(w):
    client, _f, ctx = w
    auth(client, ctx["dev"])
    r = client.post(
        "/api/notification/subscriptions",
        json={"items": [{"event_type": "round.passed", "subscribed": True}]},
    )
    assert r.status_code == 200, r.text
    assert r.json()[0]["subscribed"] is True

    subs = client.get("/api/notification/subscriptions").json()
    got = {x["event_type"]: x["subscribed"] for x in subs}
    assert got["round.passed"] is True
    assert got["round.submitted"] is False  # 没订阅过


def test_unsubscribe_is_recorded(w):
    """退订也要落一行：否则「我不要这个通知」的意图无处存放。"""
    client, _f, ctx = w
    auth(client, ctx["dev"])
    client.post(
        "/api/notification/subscriptions",
        json={"items": [{"event_type": "round.submitted", "subscribed": False}]},
    )
    subs = client.get("/api/notification/subscriptions").json()
    got = {x["event_type"]: x for x in subs}
    assert got["round.submitted"]["subscribed"] is False
    assert got["round.submitted"]["state"] == "unsubscribed"


def test_reset_returns_to_default(w):
    """恢复默认：订阅 / 退订之后要能回到「按角色发」。

    之前只能订阅 / 退订，**退订之后回不去默认** —— 用户的意图是
    「按角色发就好」，但没这个出口，只能退订了事，结果该收的收不到。
    """
    client, factory, ctx = w
    auth(client, ctx["dev"])
    # 先退订
    client.post(
        "/api/notification/subscriptions",
        json={"items": [{"event_type": "round.passed", "subscribed": False}]},
    )
    subs = client.get("/api/notification/subscriptions").json()
    got = {x["event_type"]: x for x in subs}
    assert got["round.passed"]["state"] == "unsubscribed"

    # 再恢复默认
    r = client.post(
        "/api/notification/subscriptions/reset",
        json={"event_type": "round.passed"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["subscribed"] is None

    subs = client.get("/api/notification/subscriptions").json()
    got = {x["event_type"]: x for x in subs}
    assert got["round.passed"]["state"] is None, "没有订阅行 = 走默认路由"


def test_reset_removes_the_row(w):
    """恢复默认是把订阅行删掉，不是写一行「默认」。

    默认路由是读时判定的；留一行会让「默认」变成第三种显式状态。
    """
    client, factory, ctx = w
    auth(client, ctx["dev"])
    client.post(
        "/api/notification/subscriptions",
        json={"items": [{"event_type": "round.passed", "subscribed": True}]},
    )
    client.post(
        "/api/notification/subscriptions/reset",
        json={"event_type": "round.passed"},
    )
    session = factory()
    n = session.query(subs_svc.NotificationSubscription).filter(
        subs_svc.NotificationSubscription.user_id == ctx["dev"].id
    ).count()
    session.close()
    assert n == 0, "恢复默认后不该留下订阅行"


def test_reset_unknown_event_type_is_400(w):
    client, _f, ctx = w
    auth(client, ctx["dev"])
    r = client.post(
        "/api/notification/subscriptions/reset",
        json={"event_type": "no.such.event"},
    )
    assert r.status_code == 400


def test_resubscribe_reactivates_same_row(w):
    """退订后再订阅应复活同一行，不留重复。"""
    client, factory, ctx = w
    auth(client, ctx["dev"])
    client.post(
        "/api/notification/subscriptions",
        json={"items": [{"event_type": "round.submitted", "subscribed": False}]},
    )
    client.post(
        "/api/notification/subscriptions",
        json={"items": [{"event_type": "round.submitted", "subscribed": True}]},
    )
    session = factory()
    n = session.query(subs_svc.NotificationSubscription).filter(
        subs_svc.NotificationSubscription.user_id == ctx["dev"].id
    ).count()
    session.close()
    assert n == 1, "同一人同一事件只应有一行"


def test_bulk_set(w):
    client, _f, ctx = w
    auth(client, ctx["qa"])
    r = client.post(
        "/api/notification/subscriptions",
        json={
            "items": [
                {"event_type": "round.submitted", "subscribed": True},
                {"event_type": "round.rejected", "subscribed": True},
            ]
        },
    )
    assert r.status_code == 200
    assert len(r.json()) == 2
    subs = client.get("/api/notification/subscriptions").json()
    got = {x["event_type"]: x["subscribed"] for x in subs}
    assert got["round.submitted"] and got["round.rejected"]


def test_unknown_event_type_rejected(w):
    client, _f, ctx = w
    auth(client, ctx["dev"])
    r = client.post(
        "/api/notification/subscriptions",
        json={"items": [{"event_type": "no.such.event", "subscribed": True}]},
    )
    assert r.status_code == 400
    assert "未知的事件类型" in r.json()["detail"]


def test_subscriptions_require_login(w):
    client, _f, _ctx = w
    assert client.get("/api/notification/subscriptions").status_code == 401
    assert client.get("/api/notification/event-types").status_code == 401
    assert client.get("/api/notification/outbox").status_code == 401


# ---------------------------------------------------------------------------
# 订阅影响接收人解析
# ---------------------------------------------------------------------------
def test_explicit_subscribe_adds_recipient(w):
    """研发显式订阅 round.passed 后，即使默认路由不含研发也要收到。"""
    client, factory, ctx = w
    session = factory()
    before = notify.resolve_recipients(session, "round.passed", {})
    assert ctx["dev"].id not in {u.id for u in before}, "默认路由不含研发"

    subs_svc.set_subscription(session, ctx["dev"], "round.passed", True)
    session.commit()
    after = notify.resolve_recipients(session, "round.passed", {})
    assert ctx["dev"].id in {u.id for u in after}, "显式订阅后应收到"
    session.close()


def test_explicit_unsubscribe_removes_recipient(w):
    """显式退订优先于默认路由。"""
    client, factory, ctx = w
    session = factory()
    # 默认 round.submitted 路由含 qa
    before = {u.id for u in notify.resolve_recipients(session, "round.submitted", {})}
    assert ctx["qa"].id in before

    subs_svc.set_subscription(session, ctx["qa"], "round.submitted", False)
    session.commit()
    after = {u.id for u in notify.resolve_recipients(session, "round.submitted", {})}
    assert ctx["qa"].id not in after, "退订后不应再收到"
    session.close()


def test_no_record_falls_back_to_default_route(w):
    """没记录的人按默认路由走（不是一律不收）。"""
    client, factory, ctx = w
    session = factory()
    got = {u.id for u in notify.resolve_recipients(session, "round.submitted", {})}
    assert ctx["qa"].id in got
    assert ctx["lead"].id in got
    session.close()


# ---------------------------------------------------------------------------
# 发送记录（outbox）
# ---------------------------------------------------------------------------
def test_outbox_lists_records_with_status(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    # 造一条失败记录
    session = client.app.state.session_factory() if hasattr(client.app.state, "session_factory") else None
    r = client.get("/api/notification/outbox")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_outbox_shows_failure_reason(w):
    """发送记录要能看到失败原因。"""
    client, factory, ctx = w
    session = factory()
    from pmtool.models import NotificationOutbox

    out = NotificationOutbox(
        event_type="round.rejected",
        idempotency_key="t14:failed:0",
        payload='{"project_id":"x"}',
        status="失败",
        attempts=5,
        last_error="发送失败: code=999 msg=bot not in chat",
    )
    session.add(out)
    session.commit()
    out_id = out.id
    session.close()

    auth(client, ctx["lead"])
    rows = client.get("/api/notification/outbox").json()
    mine = next((r for r in rows if r["id"] == out_id), None)
    assert mine is not None, "发送记录要列出来"
    assert mine["status"] == "失败"
    assert mine["attempts"] == 5
    assert "bot not in chat" in mine["last_error"], "失败原因可见"


def test_outbox_filter_by_status(w):
    client, factory, ctx = w
    session = factory()
    from pmtool.models import NotificationOutbox

    session.add(
        NotificationOutbox(
            event_type="round.submitted",
            idempotency_key="t14:pending:0",
            payload="{}",
            status="待发",
        )
    )
    session.add(
        NotificationOutbox(
            event_type="round.passed",
            idempotency_key="t14:failed:1",
            payload="{}",
            status="失败",
            last_error="断网",
        )
    )
    session.commit()
    session.close()

    auth(client, ctx["lead"])
    failed = client.get("/api/notification/outbox?status=失败").json()
    assert len(failed) == 1
    assert failed[0]["status"] == "失败"
    pending = client.get("/api/notification/outbox?status=待发").json()
    assert len(pending) == 1


def test_retry_failed_outbox(w):
    """重试：状态回到「待发」，尝试次数清零，幂等键不变。"""
    client, factory, ctx = w
    session = factory()
    from pmtool.models import NotificationOutbox

    out = NotificationOutbox(
        event_type="round.rejected",
        idempotency_key="t14:retry:0",
        payload="{}",
        status="失败",
        attempts=5,
        last_error="断网",
    )
    session.add(out)
    session.commit()
    out_id = out.id
    key = out.idempotency_key
    session.close()

    auth(client, ctx["lead"])
    r = client.post(f"/api/notification/outbox/{out_id}/retry")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "待发"

    session = factory()
    row = session.get(NotificationOutbox, out_id)
    assert row.attempts == 0
    assert row.last_error is None
    assert row.idempotency_key == key, "幂等键不变（避免重复发送）"
    session.close()


def test_retry_unknown_outbox_404(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    assert client.post("/api/notification/outbox/no-such-id/retry").status_code == 404


def test_retry_sent_outbox_rejected(w):
    client, factory, ctx = w
    session = factory()
    from pmtool.models import NotificationOutbox

    out = NotificationOutbox(
        event_type="round.passed",
        idempotency_key="t14:sent:0",
        payload="{}",
        status="已发",
    )
    session.add(out)
    session.commit()
    out_id = out.id
    session.close()

    auth(client, ctx["lead"])
    r = client.post(f"/api/notification/outbox/{out_id}/retry")
    assert r.status_code == 400
    assert "已经发过" in r.json()["detail"]
