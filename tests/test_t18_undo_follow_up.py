"""看板移动可逆：撤销上一次状态变更。

覆盖：
- 撤销能把工单退回上一个状态
- 「上一个状态」来自真实轨迹，不能凭空指定
- 连着撤两次能继续往回退，但不会原地踏步
- 权限：执行者本人可撤，lead 可撤别人的，别人撤不了
- 理由必填
- 审计与时间线留痕
- 撤销不动业绩时间戳（那是 lead 纠错的职责）

走真实账号密码登录（阶段 6 起测试不再用 X-User-Id 旁路）。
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
from pmtool.models import DevAssignment, Project, User  # noqa: E402
from pmtool.services import feishu_auth, passwords as pwd  # noqa: E402

PASSWORDS = {
    "pm_t18": "pm123456",
    "dev_t18": "dev123456",
    "dev2_t18": "dev123456",
    "qa_t18": "qa123456",
    "lead_t18": "lead123456",
}


@pytest.fixture
def w(engine):
    """造项目 + 接手记录 + 五个账号，返回 (client, ctx)。"""
    factory = make_session_factory(engine)
    session = factory()
    users = [
        User(name="张敏", role="pm", username="pm_t18", password_hash=pwd.hash_password(PASSWORDS["pm_t18"])),
        User(name="李四", role="dev", username="dev_t18", password_hash=pwd.hash_password(PASSWORDS["dev_t18"])),
        User(name="王五", role="dev", username="dev2_t18", password_hash=pwd.hash_password(PASSWORDS["dev2_t18"])),
        User(name="王芳", role="qa", username="qa_t18", password_hash=pwd.hash_password(PASSWORDS["qa_t18"])),
        User(name="李总", role="lead", username="lead_t18", password_hash=pwd.hash_password(PASSWORDS["lead_t18"])),
    ]
    session.add_all(users)
    session.flush()
    proj = Project(name="撤销测试项目", pm_id=users[0].id)
    session.add(proj)
    session.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=users[1].id, role="主责")
    session.add(asg)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    ctx = {
        "pm": users[0], "dev": users[1], "dev2": users[2],
        "qa": users[3], "lead": users[4],
        "project": proj, "assignment": asg,
    }
    yield client, ctx
    # audit_logs 没有指向 users 的外键（actor_id 是裸字符串），
    # 删用户时不会级联清，会污染后续用例——先按项目把相关审计删掉。
    session.execute(
        text(
            "DELETE FROM audit_logs WHERE (entity = 'follow_up' AND entity_id IN "
            "(SELECT id FROM follow_ups WHERE project_id = :p)) "
            "OR (entity = 'test_round' AND entity_id IN "
            "(SELECT id FROM test_rounds WHERE project_id = :p)) "
            "OR (entity = 'project' AND entity_id = :p) "
            "OR (entity = 'rejection' AND entity_id IN "
            "(SELECT id FROM rejections WHERE test_round_id IN "
            "(SELECT id FROM test_rounds WHERE project_id = :p)))"
        ),
        {"p": proj.id},
    )
    _cleanup_users(session, [u.id for u in users])
    session.close()


def _cleanup_users(session, user_ids):
    """删干净这些用户及其产生的业务数据。

    users.id 被十几张表引用（多数没有 ondelete CASCADE），
    而且这些表之间也有依赖（follow_ups → projects → users），
    手写顺序容易漏。改成「反复删，删到不报外键错误为止」。
    """
    rows = session.execute(
        text(
            """
            SELECT tc.table_name, kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND ccu.table_name = 'users'
              AND ccu.column_name = 'id'
              AND tc.table_schema = 'public'
            """
        )
    ).all()
    targets = [(t, c) for t, c in rows if t != "users"]
    ids = list(user_ids)
    # 表之间也有依赖（follow_ups → projects），所以删失败就换个顺序重来
    for _ in range(len(targets) + 1):
        pending = []
        for table, column in targets:
            where = f"{column} = ANY(:ids)"
            if table == "follow_ups":
                # 工单的接手人和验收人都引用 users，两个都得算
                where = "(assignee_id = ANY(:ids) OR verifier_id = ANY(:ids))"
            try:
                session.execute(text(f"DELETE FROM {table} WHERE {where}"), {"ids": ids})
                session.commit()
            except Exception:
                session.rollback()
                pending.append((table, column))
        if not pending:
            break
        targets = pending
    session.execute(text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": ids})
    session.commit()


def auth(client, user):
    r = client.post(
        "/api/auth/login",
        json={"username": user.username, "password": PASSWORDS[user.username]},
    )
    assert r.status_code == 200, r.text
    return r


def _make_fu(client, ctx, title="撤销用工单"):
    """研发提交验收 → 验收人打回 → 产出一条待处理工单。"""
    auth(client, ctx["dev"])
    r = client.post(
        "/api/commands/submit-acceptance",
        json={"project_id": ctx["project"].id, "assignment_id": ctx["assignment"].id},
    )
    assert r.status_code == 201, r.text
    round_id = r.json()["round_id"]
    auth(client, ctx["qa"])
    r = client.post(
        f"/api/commands/reject-round?round_id={round_id}",
        json={
            "issues": [{
                "title": title,
                "severity": "P1",
                "responsibility": "研发",
                "assignee_id": ctx["dev"].id,
            }]
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["follow_up_ids"][0]


def _status(client, ctx, fid):
    auth(client, ctx["pm"])
    rows = client.get("/api/follow-ups").json()
    return next(r["status"] for r in rows if r["id"] == fid)


def _undo(client, user, fid, reason="拖错了"):
    auth(client, user)
    return client.post(
        f"/api/commands/undo-follow-up/{fid}",
        json={"reason": reason},
    )


# ---------------------------------------------------------------------------
# 核心行为
# ---------------------------------------------------------------------------
def test_undo_returns_to_previous_status(w):
    """把工单退回上一个状态。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    assert _status(client, ctx, fid) == "待处理"

    auth(client, ctx["dev"])
    r = client.post(f"/api/commands/start-follow-up/{fid}")
    assert r.status_code == 200, r.text
    assert _status(client, ctx, fid) == "处理中"

    r = _undo(client, ctx["dev"], fid)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "待处理"
    assert r.json()["previous_status"] == "处理中"
    assert _status(client, ctx, fid) == "待处理"


def test_undo_works_from_closed_back_to_pending_confirm(w):
    """已关闭也能撤销（回到待确认）。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")
    client.post(f"/api/commands/resolve-follow-up/{fid}", json={})
    auth(client, ctx["qa"])
    client.post(f"/api/commands/verify-follow-up/{fid}", json={"passed": True})
    assert _status(client, ctx, fid) == "已关闭"

    r = _undo(client, ctx["qa"], fid)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "待确认"


def test_undo_reason_is_required(w):
    """理由必填（撤销改的是业绩口径）。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")

    r = client.post(
        f"/api/commands/undo-follow-up/{fid}",
        json={"reason": "   "},
    )
    assert r.status_code in (400, 422), r.text


def test_undo_again_keeps_going_back(w):
    """连着撤两次能继续往回退（不是只能撤一次）。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")
    client.post(f"/api/commands/resolve-follow-up/{fid}", json={})
    assert _status(client, ctx, fid) == "待确认"

    r1 = _undo(client, ctx["dev"], fid)
    assert r1.status_code == 200, r1.text
    assert _status(client, ctx, fid) == "处理中"

    r2 = _undo(client, ctx["dev"], fid)
    assert r2.status_code == 200, r2.text
    assert _status(client, ctx, fid) == "待处理"


def test_undo_does_not_stay_in_place(w):
    """撤销后不能「撤销→撤销」原地踏步。

    撤销操作自己产生的状态审计也要被标记为不可撤销目标，
    否则第二次撤销会退回到撤销前的状态（等于没撤）。
    """
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")
    assert _status(client, ctx, fid) == "处理中"

    _undo(client, ctx["dev"], fid)
    assert _status(client, ctx, fid) == "待处理"

    r = _undo(client, ctx["dev"], fid)
    # 要么没有可撤销的目标（400），要么退到更早的状态；不能原地不动
    if r.status_code == 200:
        assert r.json()["status"] != "待处理"
    else:
        assert r.status_code == 400


# ---------------------------------------------------------------------------
# 权限
# ---------------------------------------------------------------------------
def test_executor_can_undo(w):
    """执行这次移动的人能撤。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")
    r = _undo(client, ctx["dev"], fid)
    assert r.status_code == 200, r.text


def test_other_person_cannot_undo(w):
    """别人不能撤销（不能改别人的验收动作）。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")
    r = _undo(client, ctx["dev2"], fid)
    assert r.status_code == 403, r.text


def test_lead_can_undo_others(w):
    """lead 能撤销别人的（最终裁量权）。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")
    r = _undo(client, ctx["lead"], fid)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "待处理"


def test_list_exposes_undo_info(w):
    """列表要告诉界面能不能撤、能撤到哪。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")

    auth(client, ctx["dev"])
    rows = client.get("/api/follow-ups").json()
    row = next(r for r in rows if r["id"] == fid)
    assert row["can_undo"] is True
    assert row["undo_target_status"] == "待处理"
    assert row["undo_actor_name"] == "李四"

    # 别人看不到可撤销（但能看到目标状态，便于知道有这回事）
    auth(client, ctx["dev2"])
    rows2 = client.get("/api/follow-ups").json()
    row2 = next(r for r in rows2 if r["id"] == fid)
    assert row2["can_undo"] is False
    assert row2["undo_target_status"] == "待处理"


# ---------------------------------------------------------------------------
# 留痕
# ---------------------------------------------------------------------------
def test_undo_writes_event_and_audit(w):
    """撤销要在时间线上看得见，也要留审计。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")
    _undo(client, ctx["dev"], fid, reason="拖错了，不是这个状态")

    auth(client, ctx["dev"])
    evs = client.get(f"/api/follow-ups/{fid}/events").json()
    undo_events = [e for e in evs if e["type"] == "撤销"]
    assert len(undo_events) == 1, evs
    assert "拖错了" in (undo_events[0]["payload"] or "")

    audits = client.get(f"/api/audit?entity=follow_up&entity_id={fid}").json()
    fields = [a["field"] for a in audits]
    assert "undo_of" in fields, fields
    assert "undo_target" in fields, fields


def test_undo_does_not_touch_performance_timestamps(w):
    """撤销只回退状态，不动业绩时间戳（那是 lead 纠错的职责）。"""
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")
    client.post(f"/api/commands/resolve-follow-up/{fid}", json={})
    auth(client, ctx["pm"])
    before = next(
        r for r in client.get("/api/follow-ups").json() if r["id"] == fid
    )["resolved_at"]
    assert before is not None

    _undo(client, ctx["dev"], fid)
    auth(client, ctx["pm"])
    after = next(
        r for r in client.get("/api/follow-ups").json() if r["id"] == fid
    )["resolved_at"]
    assert after == before, "撤销不该动 resolved_at"
