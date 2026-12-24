"""T34 建项目直接归属空间 + 看板添加卡片必须落在当前空间可见。

来源：用户在「猎豹test」空间（还没有任何项目）的「本空间全部项目」看板下点
「添加卡片」建了一张线上工单，后端 201 落库成功，但工单 project_id 为 NULL，
而空间下没有任何项目，看板按 space_id 过滤查不到 → 用户看到「共 0 张」。

契约：
- POST /api/projects 支持 space_id：建好的项目直接归在这个空间下
- 传不存在的 space_id → 400；非 PM / 非管理员建项目仍 403（不因传 space_id 放宽）
- 该项目下的工单用 /api/follow-ups?space_id=<空间> 能查到（看板同一口径）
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
from pmtool.models import Space, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


def _u(tag: str) -> str:
    return f"{tag}_{uuid.uuid4().hex[:8]}"


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    lead = User(feishu_open_id=_u("ou_lead"), name="李总", role="admin", username=_u("t34"))
    pm = User(feishu_open_id=_u("ou_pm"), name="张敏", role="product", username=_u("t34"))
    dev = User(feishu_open_id=_u("ou_dev"), name="李四", role="dev", username=_u("t34"))
    session.add_all([lead, pm, dev])
    session.flush()
    space = Space(name=_u("猎豹test"), created_by=lead.id)
    session.add(space)
    session.commit()
    attach_tokens(session, [lead, pm, dev])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {"lead": lead, "pm": pm, "dev": dev, "space": space}
    finally:
        with engine.begin() as conn:
            for t in (
                "audit_logs",
                "follow_up_events",
                "follow_ups",
                "boards",
                "projects",
                "spaces",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(user) -> dict:
    return auth_headers(user)


def test_create_project_with_space_and_add_card_visible(client):
    c, w = client
    sid = w["space"].id

    # 1. 复现用户场景：空间下没有任何项目时，按 space_id 查工单是空的
    assert c.get(f"/api/follow-ups?space_id={sid}", headers=_h(w["pm"])).json() == []

    # 2. 建项目直接落到当前空间
    r = c.post(
        "/api/projects",
        headers=_h(w["lead"]),
        json={"name": "猎豹test项目", "space_id": sid, "pm_id": w["pm"].id},
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    spaces = c.get("/api/spaces", headers=_h(w["lead"])).json()
    sp = next(s for s in spaces if s["id"] == sid)
    assert [p["id"] for p in sp["projects"]] == [pid]

    # 3. 把卡片建进这个项目：本空间看板（space_id 口径）能查到
    r = c.post(
        "/api/commands/create-follow-up",
        headers=_h(w["pm"]),
        json={
            "title": "广告新建功能404",
            "source": "线上",
            "project_id": pid,
        },
    )
    assert r.status_code == 201, r.text
    fu_id = r.json()["follow_up_id"]
    rows = c.get(f"/api/follow-ups?space_id={sid}", headers=_h(w["pm"])).json()
    assert [x["id"] for x in rows] == [fu_id]
    assert rows[0]["project_id"] == pid


def test_create_project_space_permission_and_validation(client):
    c, w = client
    sid = w["space"].id

    # 不存在的空间 -> 400
    r = c.post(
        "/api/projects",
        headers=_h(w["lead"]),
        json={"name": "孤儿项目", "space_id": _u("no-space")},
    )
    assert r.status_code == 400, r.text

    # 研发建项目仍然 403（即使传了 space_id 也不能绕过权限）
    r = c.post(
        "/api/projects",
        headers=_h(w["dev"]),
        json={"name": "越权项目", "space_id": sid},
    )
    assert r.status_code == 403, r.text

    # 不传 space_id 的老行为不变（项目 space_id 为 None）
    r = c.post("/api/projects", headers=_h(w["lead"]), json={"name": "默认无空间"})
    assert r.status_code == 201 and r.json()["name"] == "默认无空间"
