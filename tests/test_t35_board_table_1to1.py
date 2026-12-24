"""T35 三对一对一：项目 1:1 看板、项目 1:1 表格、看板 1:1 表格。

用户口径（2026-12-24）：
  「看板、表格 一对一的关系，项目、看板一对一，项目、表格 一对一」

数据库保证：
- boards.project_id UNIQUE     → 项目 1:1 看板
- boards.table_id   UNIQUE     → 看板 1:1 表格（且一张表格只属于一个项目）
- 两者合起来                    → 项目 1:1 表格

看板与表格展示同一批工单：卡片与表格行按 id 一一对应。
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import Board, BoardTable, Project, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


def _u(tag: str) -> str:
    return f"{tag}_{uuid.uuid4().hex[:8]}"


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=_u("ou_pm"), name="张敏", role="product", username=_u("t35"))
    dev = User(feishu_open_id=_u("ou_dev"), name="李四", role="dev", username=_u("t35"))
    session.add_all([pm, dev])
    session.flush()
    p1 = Project(name=_u("项目甲"), pm_id=pm.id)
    p2 = Project(name=_u("项目乙"), pm_id=pm.id)
    session.add_all([p1, p2])
    session.commit()
    attach_tokens(session, [pm, dev])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {"pm": pm, "dev": dev, "p1": p1, "p2": p2, "factory": factory}
    finally:
        with engine.begin() as conn:
            for t in (
                "audit_logs",
                "follow_up_events",
                "follow_ups",
                "boards",
                "board_tables",
                "projects",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(user) -> dict:
    return auth_headers(user)


def test_three_one_to_one_constraints_and_ids(client):
    c, w = client
    pm, p1, p2 = w["pm"], w["p1"], w["p2"]

    # 读接口把三个 id 都给出，并互相指向同一个项目
    b1 = c.get(f"/api/projects/{p1.id}/board", headers=_h(pm)).json()
    t1 = c.get(f"/api/projects/{p1.id}/table", headers=_h(pm)).json()
    b2 = c.get(f"/api/projects/{p2.id}/board", headers=_h(pm)).json()
    t2 = c.get(f"/api/projects/{p2.id}/table", headers=_h(pm)).json()

    # 项目 1:1 看板 / 项目 1:1 表格 / 看板 1:1 表格
    assert b1["project_id"] == t1["project_id"] == p1.id
    assert b1["table_id"] == t1["id"]
    assert t1["board_id"] == b1["id"]
    assert b2["table_id"] == t2["id"]

    # 不同项目之间：board_id 不同、table_id 不同（不会共用）
    assert b1["id"] != b2["id"]
    assert t1["id"] != t2["id"]
    assert b1["table_id"] != t2["id"]

    # 概览与项目列表也带同一组 id
    ov = c.get(f"/api/projects/{p1.id}/overview", headers=_h(pm)).json()
    assert ov["project"]["board_id"] == b1["id"]
    assert ov["project"]["table_id"] == t1["id"]
    prow = next(
        x for x in c.get("/api/projects", headers=_h(pm)).json() if x["id"] == p1.id
    )
    assert prow["board_id"] == b1["id"] and prow["table_id"] == t1["id"]

    session = w["factory"]()
    try:
        # 1) 项目 1:1 看板：给 p1 再插第二块看板 → 撞 uq_boards_project
        t_extra = BoardTable()
        session.add(t_extra)
        session.flush()
        session.add(Board(project_id=p1.id, table_id=t_extra.id))
        with pytest.raises(IntegrityError) as e1:
            session.flush()
        assert "uq_boards_project" in str(e1.value).lower()
        session.rollback()

        # 2) 看板 1:1 表格：给 p2 另建一块看板？不行（project_id 唯一）；
        #    直接测试两张看板行指向同一 table_id（绕过 project 唯一时用另一项目）
        #    先在库内造第二个无 board 冲突的场景：直接改 p2 的 board 的 table_id 为 t1.id
        other_board = session.query(Board).filter(Board.project_id == p2.id).one()
        other_board.table_id = b1["table_id"]
        with pytest.raises(IntegrityError) as e2:
            session.flush()
        assert "table" in str(e2.value).lower()
        session.rollback()
    finally:
        session.close()


def test_board_and_table_show_same_items_one_to_one(client):
    c, w = client
    pm, dev, p1 = w["pm"], w["dev"], w["p1"]

    # 建三张工单挂在 p1 下
    ids = []
    for title in ("甲缺陷A", "甲缺陷B", "甲缺陷C"):
        r = c.post(
            "/api/commands/create-follow-up",
            headers=_h(pm),
            json={"title": title, "project_id": p1.id, "assignee_id": dev.id},
        )
        assert r.status_code == 201, r.text
        ids.append(r.json()["follow_up_id"])

    # 看板视图读的接口（/follow-ups?project_id=）与表格接口的行必须完全一致
    board_rows = c.get(
        f"/api/follow-ups?project_id={p1.id}", headers=_h(pm)
    ).json()
    t = c.get(f"/api/projects/{p1.id}/table", headers=_h(pm)).json()

    board_ids = {x["id"] for x in board_rows}
    table_ids = [r["id"] for r in t["rows"]]
    assert len(table_ids) == len(set(table_ids)) == 3, "表格行不能重复也不能少"
    assert set(table_ids) == board_ids
    assert set(t["row_ids"]) == board_ids

    # 推进一张工单状态：看板与表格同时看到变化（同源，不会各改各的）
    c.post(f"/api/commands/start-follow-up/{ids[0]}", headers=_h(dev))
    t_after = c.get(f"/api/projects/{p1.id}/table", headers=_h(pm)).json()
    status_map = {r["id"]: r["status"] for r in t_after["rows"]}
    assert status_map[ids[0]] == "处理中"

    # 表格配置持久化（还是这张 table_id，不会换一张新表）
    r = c.post(
        f"/api/projects/{p1.id}/table/update",
        headers=_h(pm),
        json={"group_by": "none", "sort_by": "severity", "compact": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["id"] == t["id"]
    assert r.json()["group_by"] == "none"
    assert r.json()["compact"] is True

    t2 = c.get(f"/api/projects/{p1.id}/table", headers=_h(pm)).json()
    assert t2["id"] == t["id"]
    assert t2["sort_by"] == "severity"

    # 非法配置被拒
    assert (
        c.post(
            f"/api/projects/{p1.id}/table/update",
            headers=_h(pm),
            json={"group_by": "负责人"},
        ).status_code
        == 400
    )
    # 不存在的项目 404
    assert c.get("/api/projects/nope/table", headers=_h(pm)).status_code == 404
