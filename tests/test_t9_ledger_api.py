"""项目台账接口测试：建项目 / 指派 / 里程碑 / 文档 / 流水 / 阻塞 / 概览。

覆盖功能测试留下的缺口（建项目与指派原本只能手写 SQL）：
- 权限：PM 只能维护自己管的项目，lead 全部可以，研发/验收人 403
- 业务规则：不能重复指派同一人在办、只能指派角色为 dev 的人、阶段仍是派生值
- 概览健康度：未关 P0-P1 数、逾期里程碑数、停留天数
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_engine, make_session_factory  # noqa: E402
from pmtool.models import Project, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from conftest import default_test_dsn, attach_tokens, auth_headers  # noqa: E402

# 测试库名跟 conftest 一致：PMTOOL_TEST_DSN 可覆盖（整条 DSN）。
# 不硬编码库名是必须的——本机常有多个 pytest 进程并行跑，共用一个库会互相清库。
TEST_DSN = default_test_dsn()


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=f"ou_l_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="product")
    pm2 = User(feishu_open_id=f"ou_l_pm2_{uuid.uuid4().hex[:6]}", name="赵PM", role="product")
    dev = User(feishu_open_id=f"ou_l_dev_{uuid.uuid4().hex[:6]}", name="李四", role="dev")
    qa = User(feishu_open_id=f"ou_l_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_l_lead_{uuid.uuid4().hex[:6]}", name="李总", role="admin")
    session.add_all([pm, pm2, dev, qa, lead])
    session.flush()
    proj = Project(name="台账测试项目", pm_id=pm.id)
    session.add(proj)
    session.commit()
    attach_tokens(session, [pm, pm2, dev, qa, lead])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {
            "pm": pm, "pm2": pm2, "dev": dev, "qa": qa, "lead": lead, "project": proj
        }
    finally:
        with engine.begin() as conn:
            from sqlalchemy import text

            for t in (
                "progress_entries",
                "blockers",
                "milestones",
                "requirement_docs",
                "dev_assignments",
                "projects",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(user) -> dict:
    return auth_headers(user)


# ---------------------------------------------------------------------------
# 建项目
# ---------------------------------------------------------------------------
def test_admin_can_create_project(client):
    """B1 决策（2026-12-24）：建项目只有管理员能做。"""
    c, w = client
    r = c.post("/api/projects", headers=_h(w["lead"]), json={"name": "新项目"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "新项目"
    # 管理员自己建的项目默认自己是负责人
    assert body["pm_id"] == w["lead"].id


def test_dev_qa_and_product_cannot_create_project(client):
    """研发 / 测试 / 产品都不能建项目（B1）。"""
    c, w = client
    for actor in ("dev", "qa", "pm"):
        r = c.post("/api/projects", headers=_h(w[actor]), json={"name": "越权项目"})
        assert r.status_code == 403, f"{actor} 不应能建项目：{r.text}"


def test_project_name_validated(client):
    c, w = client
    r = c.post("/api/projects", headers=_h(w["lead"]), json={"name": "   "})
    assert r.status_code == 400
    r = c.post("/api/projects", headers=_h(w["lead"]), json={"name": "A" * 300})
    assert r.status_code == 400
    assert "过长" in r.json()["detail"]


def test_create_project_allows_any_active_member_as_owner(client):
    c, w = client
    # 负责人不限角色：指定研发当负责人 → 201 且落库
    r = c.post(
        "/api/projects",
        headers=_h(w["lead"]),
        json={"name": "研发负责的项目", "pm_id": w["dev"].id},
    )
    assert r.status_code == 201, r.text
    assert r.json()["pm_id"] == w["dev"].id

    # 不存在的成员 → 400
    bad = c.post(
        "/api/projects",
        headers=_h(w["lead"]),
        json={"name": "不存在的人", "pm_id": "no-such-user"},
    )
    assert bad.status_code == 400
    assert "负责人不存在" in bad.json()["detail"]


# ---------------------------------------------------------------------------
# 指派研发
# ---------------------------------------------------------------------------
def test_admin_assigns_dev_and_cannot_duplicate(client):
    """B1 决策：指派研发只有管理员能做。"""
    c, w = client
    ok = c.post(
        f"/api/projects/{w['project'].id}/assignments",
        headers=_h(w["lead"]),
        json={"dev_id": w["dev"].id, "role": "主责"},
    )
    assert ok.status_code == 201, ok.text

    # 同一人在办的重复指派 → 400（避免两条在办记录把归属搞乱）
    dup = c.post(
        f"/api/projects/{w['project'].id}/assignments",
        headers=_h(w["lead"]),
        json={"dev_id": w["dev"].id, "role": "协作"},
    )
    assert dup.status_code == 400
    assert "已有在办" in dup.json()["detail"]


def test_assign_rejects_non_dev_role(client):
    c, w = client
    r = c.post(
        f"/api/projects/{w['project'].id}/assignments",
        headers=_h(w["lead"]),
        json={"dev_id": w["qa"].id},
    )
    assert r.status_code == 400
    assert "角色不对" in r.json()["detail"]


def test_non_admin_cannot_assign(client):
    """产品 / 测试 / 研发都不能指派研发（B1）。"""
    c, w = client
    for actor in ("pm", "pm2", "dev", "qa"):
        r = c.post(
            f"/api/projects/{w['project'].id}/assignments",
            headers=_h(w[actor]),
            json={"dev_id": w["dev"].id},
        )
        assert r.status_code == 403, f"{actor} 不应能指派：{r.text}"


def test_end_assignment_then_reassign(client):
    """转手流程：结束旧记录 → 再指派新记录。"""
    c, w = client
    first = c.post(
        f"/api/projects/{w['project'].id}/assignments",
        headers=_h(w["lead"]),
        json={"dev_id": w["dev"].id},
    ).json()
    r = c.post(f"/api/assignments/{first['id']}/end", headers=_h(w["lead"]))
    assert r.status_code == 200, r.text
    # 结束后可再指派（在办记录已没有）
    again = c.post(
        f"/api/projects/{w['project'].id}/assignments",
        headers=_h(w["lead"]),
        json={"dev_id": w["dev"].id},
    )
    assert again.status_code == 201, again.text
    # 再结束同一条 → 400（已结束）
    r2 = c.post(f"/api/assignments/{first['id']}/end", headers=_h(w["lead"]))
    assert r2.status_code == 400


# ---------------------------------------------------------------------------
# 里程碑 / 文档 / 流水 / 阻塞
# ---------------------------------------------------------------------------
def test_milestone_doc_progress_blocker_crud(client):
    c, w = client
    pid = w["project"].id

    ms = c.post(
        f"/api/projects/{pid}/milestones",
        headers=_h(w["pm"]),
        json={"name": "里程碑A", "planned_at": "2026-12-31"},
    )
    assert ms.status_code == 201, ms.text
    assert ms.json()["status"] == "未开始"

    doc = c.post(
        f"/api/projects/{pid}/docs",
        headers=_h(w["pm"]),
        json={"title": "需求文档 v1", "url": "https://example.com/doc", "version": "v1"},
    )
    assert doc.status_code == 201, doc.text
    docs = c.get(f"/api/projects/{pid}/docs", headers=_h(w["pm"])).json()
    assert len(docs) == 1 and docs[0]["title"] == "需求文档 v1"

    pg = c.post(
        f"/api/projects/{pid}/progress",
        headers=_h(w["pm"]),
        json={"body": "第一阶段完成"},
    )
    assert pg.status_code == 201, pg.text
    progress = c.get(f"/api/projects/{pid}/progress", headers=_h(w["pm"])).json()
    assert len(progress) == 1 and progress[0]["body"] == "第一阶段完成"

    blk = c.post(
        f"/api/projects/{pid}/blockers",
        headers=_h(w["pm"]),
        json={"title": "等第三方接口", "level": "高"},
    )
    assert blk.status_code == 201, blk.text
    cleared = c.post(f"/api/blockers/{blk.json()['id']}/clear", headers=_h(w["pm"]))
    assert cleared.status_code == 200
    assert cleared.json()["cleared_at"] is not None
    # 重复解除 → 400
    again = c.post(f"/api/blockers/{blk.json()['id']}/clear", headers=_h(w["pm"]))
    assert again.status_code == 400


def test_ledger_write_requires_pm_or_lead(client):
    c, w = client
    pid = w["project"].id
    for actor in ("dev", "qa"):
        for path, payload in (
            (f"/api/projects/{pid}/milestones", {"name": "x"}),
            (f"/api/projects/{pid}/docs", {"title": "x", "url": "https://e.com"}),
            (f"/api/projects/{pid}/progress", {"body": "x"}),
            (f"/api/projects/{pid}/blockers", {"title": "x"}),
        ):
            r = c.post(path, headers=_h(w[actor]), json=payload)
            assert r.status_code == 403, f"{actor} {path} 应 403，实际 {r.status_code}"


def test_milestone_level_validated(client):
    c, w = client
    r = c.post(
        f"/api/projects/{w['project'].id}/blockers",
        headers=_h(w["pm"]),
        json={"title": "x", "level": "超高"},
    )
    assert r.status_code == 400
    assert "阻塞级别只能是" in r.json()["detail"]


# ---------------------------------------------------------------------------
# 概览（项目详情 概览 Tab 的数据源）
# ---------------------------------------------------------------------------
def test_overview_returns_stage_and_health(client):
    c, w = client
    pid = w["project"].id
    # 造：一个逾期里程碑 + 一个阻塞 + 一条接手
    past = (date.today() - timedelta(days=10)).isoformat()
    c.post(
        f"/api/projects/{pid}/milestones",
        headers=_h(w["pm"]),
        json={"name": "已逾期里程碑", "planned_at": past},
    )
    c.post(
        f"/api/projects/{pid}/blockers",
        headers=_h(w["pm"]),
        json={"title": "阻塞项A", "level": "高"},
    )
    c.post(
        f"/api/projects/{pid}/assignments",
        headers=_h(w["lead"]),
        json={"dev_id": w["dev"].id},
    )

    r = c.get(f"/api/projects/{pid}/overview", headers=_h(w["pm"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["project"]["board_status"] == "暂无状态"
    assert "stage" not in body
    assert len(body["milestones"]) == 1
    assert body["health"]["overdue_milestones"] == 1
    assert body["health"]["open_high_severity"] == 0
    assert body["health"]["stay_days"] is not None
    assert body["project"]["pm_name"] == "张敏"
    assert body["assignments"][0]["dev_name"] == "李四"
    assert body["assignments"][0]["in_hand"] is True


def test_overview_404_for_unknown_project(client):
    c, w = client
    r = c.get("/api/projects/nope/overview", headers=_h(w["lead"]))
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 成员列表（前端下拉）
# ---------------------------------------------------------------------------
def test_users_endpoint_lists_active_members(client):
    c, w = client
    rows = c.get("/api/users", headers=_h(w["pm"])).json()
    names = {u["name"] for u in rows}
    assert {"张敏", "李四", "王芳", "李总"} <= names
    # 只给 id / name / role，不含任何业绩字段
    assert set(rows[0].keys()) == {"id", "name", "role"}

    devs = c.get("/api/users?role=dev", headers=_h(w["pm"])).json()
    assert all(u["role"] == "dev" for u in devs)
    assert any(u["name"] == "李四" for u in devs)
