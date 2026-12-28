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
import uuid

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
    "pm": "pm123456",
    "dev": "dev123456",
    "dev2": "dev123456",
    "qa": "qa123456",
    "lead": "lead123456",
}

# 账号名带本次运行的随机后缀：users.username 是唯一约束，
# 上一次运行若没清干净（进程被强杀、库被别人共用），同名再插入会直接
# UniqueViolation 报错，后面所有用例跟着挂。
# 带随机后缀后，残留行只是「多出来的旧数据」，不会挡住这一轮。
_RUN = uuid.uuid4().hex[:8]


def _username(role: str) -> str:
    return f"{role}_t18_{_RUN}"


# username → 密码。auth() 按 username 取，不用角色反查
# （dev 与 dev2 角色相同但账号不同，角色反查会张冠李戴）。
_PW_BY_USERNAME: dict[str, str] = {}


@pytest.fixture
def w(engine):
    """造项目 + 接手记录 + 五个账号，返回 (client, ctx)。"""
    factory = make_session_factory(engine)
    session = factory()
    accounts = [
        ("pm", "张敏", "product"),
        ("dev", "李四", "dev"),
        ("dev2", "王五", "dev"),
        ("qa", "王芳", "qa"),
        ("lead", "李总", "admin"),
    ]
    users = []
    for key, name, role in accounts:
        username = _username(key)
        password = PASSWORDS[key]
        _PW_BY_USERNAME[username] = password
        users.append(
            User(
                name=name,
                role=role,
                username=username,
                password_hash=pwd.hash_password(password),
            )
        )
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
    # 本轮造的数据全删掉（不靠外键级联，见 _cleanup_users 的说明）
    _cleanup_users(session, [u.id for u in users], proj.id)
    session.close()


def _cleanup_users(session, user_ids, project_id):
    """删干净本轮造的数据：用户 + 挂在项目上的业务数据。

    为什么不能靠外键级联：users.id 被十几张表引用，多数没有 ondelete=CASCADE，
    而这些表之间还有依赖（follow_ups → projects → users），
    手写顺序容易漏（漏一张就整条删不掉）。

    做法：按「引用 users.id 的所有外键列」自动发现要清的行，
    反复删到不再报外键错误为止。
    关键：最后的 DELETE FROM users 也要兜住，它一旦失败，
    用户就留在库里，下一轮跑同一个文件就会撞 users.username 唯一约束。
    """
    user_ids = list(user_ids)
    # 1) 先按外键清业务数据（表之间也有依赖，删失败就换顺序重来）
    targets = _user_ref_columns(session)
    for _ in range(len(targets) + 2):
        pending = []
        for table, column in targets:
            try:
                session.execute(
                    text(f"DELETE FROM {table} WHERE {column} = ANY(:ids)"),
                    {"ids": user_ids},
                )
                session.commit()
            except Exception:
                session.rollback()
                pending.append((table, column))
        if not pending:
            break
        targets = pending
    else:
        pytest.fail(f"业务数据没清干净：还剩 {targets}")

    # 2) audit_logs / notification_outbox 没有指向 users 的外键
    #    （actor_id 是裸字符串、outbox 只有 payload），按内容删。
    session.execute(
        text(
            """
            DELETE FROM audit_logs
            WHERE (entity = 'follow_up' AND entity_id IN (
                      SELECT id FROM follow_ups WHERE project_id = :p))
               OR (entity = 'test_round' AND entity_id IN (
                      SELECT id FROM test_rounds WHERE project_id = :p))
               OR (entity = 'project' AND entity_id = :p)
               OR (entity = 'rejection' AND entity_id IN (
                      SELECT id FROM rejections WHERE test_round_id IN (
                          SELECT id FROM test_rounds WHERE project_id = :p)))
            """
        ),
        {"p": project_id},
    )
    # outbox 的幂等键 = 事件类型:实体 id:序号，这里按本项目的实体清
    session.execute(
        text(
            """
            DELETE FROM notification_outbox
            WHERE idempotency_key LIKE ANY(ARRAY[
                      'round.rejected:' || :p || ':%',
                      'follow_up.%:' || :p || ':%',
                      'test_round.%:' || :p || ':%'])
            """
        ),
        {"p": project_id},
    )
    session.commit()

    # 3) 最后删用户：这一步必须成功，否则残留用户会让下一轮撞唯一约束
    session.execute(text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": user_ids})
    session.commit()


def _user_ref_columns(session):
    """找出所有「有外键指向 users.id」的表与列。

    follow_ups 有两列都指向 users（assignee_id / verifier_id），
    所以它会出现两次，正好两列都要清。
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
    return [(t, c) for t, c in rows if t != "users"]


def auth(client, user):
    """账号密码登录。密码按 username 取（账号名带随机后缀，不能按角色反查）。"""
    r = client.post(
        "/api/auth/login",
        json={
            "username": user.username,
            "password": _PW_BY_USERNAME[user.username],
        },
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


def test_undo_syncs_requirement_status(w):
    """撤销卡片状态，绑定的需求状态必须跟着回退（卡片就是需求的两张皮）。

    背景：卡片 : 需求 = 1 : 1。卡片关掉时需求转「已完成」（commands.verify_follow_up
    里的 _sync_requirement_status 干的）。撤销把卡片退回「待确认」时，
    需求也得回「进行中」——否则需求说「已完成」而卡片还在改，两边对不上，
    需求统计的处理时长也会按已完成算。
    """
    client, ctx = w
    # 建需求（自动带一张「待处理」的卡，指派给研发）
    auth(client, ctx["pm"])
    r = client.post(
        f"/api/projects/{ctx['project'].id}/requirements",
        json={"title": "撤销要同步的需求", "assignee_id": ctx["dev"].id},
    )
    assert r.status_code == 201, r.text
    req = r.json()
    fid = req["card_id"]

    # 推进到已关闭：卡片「已关闭」，需求「已完成」
    auth(client, ctx["dev"])
    assert client.post(f"/api/commands/start-follow-up/{fid}").status_code == 200
    assert client.post(f"/api/commands/resolve-follow-up/{fid}", json={}).status_code == 200
    auth(client, ctx["qa"])
    vr = client.post(f"/api/commands/verify-follow-up/{fid}", json={"passed": True})
    assert vr.status_code == 200, vr.text

    auth(client, ctx["pm"])
    rows = client.get(f"/api/projects/{ctx['project'].id}/requirements").json()
    row = next(x for x in rows if x["id"] == req["id"])
    assert row["status"] == "已完成", f"verify 后需求应转已完成，实际 {row}"

    # 撤销 → 卡片回「待确认」，需求必须回「进行中」
    r = _undo(client, ctx["qa"], fid, reason="关错了")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "待确认"

    auth(client, ctx["pm"])
    rows = client.get(f"/api/projects/{ctx['project'].id}/requirements").json()
    row = next(x for x in rows if x["id"] == req["id"])
    assert row["status"] == "进行中", f"撤销后需求状态应回退，实际 {row['status']}"
    assert row["card_status"] == "待确认", row


def test_undo_rejects_superseded_follow_up(w):
    """已被纠错作废的工单不能再撤销。

    背景：纠错不覆盖原值，而是新写一行 + 旧行标 superseded_by。
    于是旧行（历史记录）也带着完整的状态审计 ——
    撤销命令若不拦它，就会把状态写回历史行，
    并且连带把**需求**的状态改错（需求该跟当前有效的那张卡走，不是作废行）。

    与 commands.py 里的 reject_superseded 同一把尺：
    已作废的行不再参与推进，也不能被回退。
    """
    client, ctx = w
    fid = _make_fu(client, ctx)
    auth(client, ctx["dev"])
    client.post(f"/api/commands/start-follow-up/{fid}")

    # 管理员纠错：写新行，旧行标作废
    auth(client, ctx["lead"])
    r = client.post(
        f"/api/commands/correct-follow-up/{fid}",
        json={"corrected_fields": {"severity": "P0"}, "reason": "严重度记错了"},
    )
    assert r.status_code == 200, r.text
    live_id = r.json()["follow_up_id"]
    assert live_id != fid

    # 旧行（已作废）不该还能撤销
    r = _undo(client, ctx["lead"], fid, reason="撤销一下")
    assert r.status_code == 400, f"作废工单撤销应被拒，实际 {r.status_code}: {r.text}"
    assert "改过" in r.text or "有效" in r.text, r.text
