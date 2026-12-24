"""T30 看板筛选（空间 / 项目 / 负责人）与「我的通知记录」。

用户口径（2026-12-24）：
- 看板顶部的「全部项目」范围下拉挪进筛选条，过滤只支持【空间】【项目】【负责人】；
  空间/项目的选项来自「我所属的空间」，所以普通成员也得能拿到这份列表
  （GET /api/spaces/mine），而空间管理页仍然是管理员专属。
- /notifications 是**每个人自己的通知记录**：收到的（收件人是我）+ 发出的（actor 是我），
  不相干的人的流水不混进来（GET /api/notification/outbox?mine=1）。
"""

from __future__ import annotations

import json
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
from pmtool.models import (  # noqa: E402
    FollowUp,
    NotificationOutbox,
    Project,
    Space,
    SpaceMember,
    User,
)
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


def _u(tag: str) -> str:
    return f"{tag}_{uuid.uuid4().hex[:8]}"


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    admin = User(feishu_open_id=_u("ou_admin"), name="管理员", role="admin", username=_u("t30"))
    dev = User(feishu_open_id=_u("ou_dev"), name="李四", role="dev", username=_u("t30"))
    other = User(feishu_open_id=_u("ou_qa"), name="王芳", role="qa", username=_u("t30"))
    session.add_all([admin, dev, other])
    session.flush()

    # 两个空间：dev 只在第一个里；other 只在第二个里
    mine = Space(name=_u("我的空间"), created_by=admin.id)
    theirs = Space(name=_u("别人的空间"), created_by=admin.id)
    session.add_all([mine, theirs])
    session.flush()
    session.add_all(
        [
            SpaceMember(space_id=mine.id, user_id=admin.id),
            SpaceMember(space_id=mine.id, user_id=dev.id),
            SpaceMember(space_id=theirs.id, user_id=admin.id),
            SpaceMember(space_id=theirs.id, user_id=other.id),
        ]
    )
    p1 = Project(name=_u("空间一里的看板A"), pm_id=admin.id, space_id=mine.id)
    p2 = Project(name=_u("空间一里的看板B"), pm_id=admin.id, space_id=mine.id)
    p3 = Project(name=_u("空间二里的看板"), pm_id=admin.id, space_id=theirs.id)
    session.add_all([p1, p2, p3])
    session.flush()

    # 两条指派通知：一条给 dev、一条给 other
    session.add_all(
        [
            NotificationOutbox(
                event_type="follow_up.assigned",
                idempotency_key=_u("k"),
                payload=json.dumps(
                    {
                        "follow_up_id": _u("fu"),
                        "project_id": p1.id,
                        "assignee_id": dev.id,
                    }
                ),
            ),
            NotificationOutbox(
                event_type="follow_up.assigned",
                idempotency_key=_u("k"),
                payload=json.dumps(
                    {
                        "follow_up_id": _u("fu"),
                        "project_id": p3.id,
                        "assignee_id": other.id,
                    }
                ),
            ),
        ]
    )
    session.commit()
    attach_tokens(session, [admin, dev, other])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {
            "admin": admin,
            "dev": dev,
            "other": other,
            "mine": mine,
            "theirs": theirs,
            "p1": p1,
            "p2": p2,
            "p3": p3,
        }
    finally:
        with engine.begin() as conn:
            for t in (
                "notification_outbox",
                "audit_logs",
                "follow_up_events",
                "follow_ups",
                "space_members",
                "projects",
                "spaces",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(user) -> dict:
    return auth_headers(user)


# ---------------------------------------------------------------------------
# GET /api/spaces/mine：普通成员也能拿到「我所属的空间」
# ---------------------------------------------------------------------------
def test_my_spaces_lists_only_my_spaces_for_plain_member(client):
    c, w = client
    r = c.get("/api/spaces/mine", headers=_h(w["dev"]))
    assert r.status_code == 200, r.text
    rows = r.json()
    assert [s["id"] for s in rows] == [w["mine"].id], "只能看到自己所属的空间"
    # 空间里的看板按创建顺序给出来（看板页的项目默认值取第一个）
    assert {p["id"] for p in rows[0]["projects"]} == {w["p1"].id, w["p2"].id}
    assert set(rows[0]["projects"][0]) == {"id", "name"}


def test_my_spaces_does_not_open_the_admin_space_page(client):
    """放松的是「我在哪些空间里」，不是空间管理页 —— 管理接口仍然 403。"""
    c, w = client
    assert c.get("/api/spaces", headers=_h(w["dev"])).status_code == 403
    assert c.get("/api/spaces", headers=_h(w["admin"])).status_code == 200


def test_my_spaces_requires_login(client):
    c, _ = client
    assert c.get("/api/spaces/mine").status_code == 401


def test_my_spaces_includes_pm_who_owns_project_but_not_space_member(engine, client):
    """老数据里项目 PM 常常不在 space_members 里（只有创建者在），
    他负责了某个空间的项目，看板页的空间下拉就不能是空的。
    """
    c, w = client
    factory = make_session_factory(engine)
    with factory() as s:
        pm = User(feishu_open_id=_u("ou_pm2"), name="孙七", role="product", username=_u("t30pm"))
        s.add(pm)
        s.flush()
        p = Project(name=_u("PM自己看的看板"), pm_id=pm.id, space_id=w["theirs"].id)
        s.add(p)
        s.commit()
        attach_tokens(s, [pm])

    r = c.get("/api/spaces/mine", headers=_h(pm))
    assert r.status_code == 200
    rows = r.json()
    assert [x["id"] for x in rows] == [w["theirs"].id], "PM 负责了项目，就该看到这个空间"


# ---------------------------------------------------------------------------
# GET /api/follow-ups?space_id=：看板「本空间全部项目」的范围语义
# ---------------------------------------------------------------------------
def test_follow_ups_space_id_stays_inside_the_space(client, engine):
    """页头写「空间 A / 本空间全部项目」，数据就必须只在空间 A 里。

    以前这里请求带的是空参数（等于全部工单），空间筛选形同虚设。
    """
    c, w = client
    factory = make_session_factory(engine)
    with factory() as s:
        s.add_all(
            [
                FollowUp(title=_u("空间一的工单"), project_id=w["p1"].id),
                FollowUp(title=_u("空间二的工单"), project_id=w["p3"].id),
            ]
        )
        s.commit()

    rows = c.get(f"/api/follow-ups?space_id={w['mine'].id}", headers=_h(w["dev"])).json()
    titles = [r["title"] for r in rows]
    assert len(titles) == 1 and titles[0].startswith("空间一的工单"), titles

    everything = c.get("/api/follow-ups", headers=_h(w["dev"])).json()
    assert len(everything) == 2, "不带 space_id 时仍然是全部（老行为不变）"

    none = c.get("/api/follow-ups?space_id=nope", headers=_h(w["dev"])).json()
    assert none == [], "空间下没有项目时返回空列表，不是回落成全部"


# ---------------------------------------------------------------------------
# outbox?mine=1：个人账号的通知记录
# ---------------------------------------------------------------------------
def test_outbox_mine_only_returns_my_own_notifications(client):
    c, w = client
    dev_rows = c.get("/api/notification/outbox?mine=1", headers=_h(w["dev"])).json()
    assert len(dev_rows) == 1, "只该有我自己的那一条"
    payload = json.loads(dev_rows[0]["payload"])
    assert payload["assignee_id"] == w["dev"].id

    other_rows = c.get("/api/notification/outbox?mine=1", headers=_h(w["other"])).json()
    assert len(other_rows) == 1
    assert json.loads(other_rows[0]["payload"])["assignee_id"] == w["other"].id

    # 没收到任何指派的人：空列表（不是别人的流水）
    admin_rows = c.get("/api/notification/outbox?mine=1", headers=_h(w["admin"])).json()
    assert admin_rows == []


def test_outbox_without_mine_stays_available_for_admin(client):
    """不带 mine 时仍返回全部（排查「私聊怎么没发出去」要看得到别人的）。"""
    c, w = client
    rows = c.get("/api/notification/outbox", headers=_h(w["admin"])).json()
    assert len(rows) == 2


def test_outbox_mine_includes_both_received_and_sent(client):
    """通知页是每个人自己的记录：收到的 + 发出的。

    admin 把 dev 指派进项目 → 这一条 dev.assigned：
      - dev 的 mine=1 里是「收到的」，对方是发件人（管理员），正文写「你被指派…」；
      - admin 的 mine=1 里是「发出的」，对方是收件人（李四），正文写「你把…指派给了 李四」；
      - 与两人都无关的 other 看不到；direction 参数能把两边分开筛。
    """
    c, w = client
    r = c.post(
        f"/api/projects/{w['p2'].id}/assignments",
        headers=_h(w["admin"]),
        json={"dev_id": w["dev"].id, "role": "主责"},
    )
    assert r.status_code == 201, r.text

    dev_rows = [
        x for x in c.get("/api/notification/outbox?mine=1", headers=_h(w["dev"])).json()
        if x["event_type"] == "dev.assigned"
    ]
    assert len(dev_rows) == 1
    assert dev_rows[0]["direction"] == "收到的"
    assert dev_rows[0]["actor_name"] == "管理员"
    assert "你被指派" in dev_rows[0]["body"]

    admin_rows = [
        x for x in c.get("/api/notification/outbox?mine=1", headers=_h(w["admin"])).json()
        if x["event_type"] == "dev.assigned"
    ]
    assert len(admin_rows) == 1, "发件人也要在自己的通知记录里看到这条"
    assert admin_rows[0]["direction"] == "发出的"
    assert "李四" in admin_rows[0]["recipient_names"]
    assert "指派给了 李四" in admin_rows[0]["body"]

    other_rows = c.get("/api/notification/outbox?mine=1", headers=_h(w["other"])).json()
    assert all(x["event_type"] != "dev.assigned" for x in other_rows)

    # 方向筛选：admin 只看发出的能拿到这条，dev 只看发出的拿不到
    admin_out = c.get(
        "/api/notification/outbox?mine=1&direction=发出的", headers=_h(w["admin"])
    ).json()
    assert any(x["event_type"] == "dev.assigned" for x in admin_out)
    dev_out = c.get(
        "/api/notification/outbox?mine=1&direction=发出的", headers=_h(w["dev"])
    ).json()
    assert all(x["event_type"] != "dev.assigned" for x in dev_out)
