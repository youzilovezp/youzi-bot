"""T5 API 层测试：看板端点、权限、保存视图。"""

from __future__ import annotations

import os
import sys
import uuid

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_engine, make_session_factory  # noqa: E402
from pmtool.models import DevAssignment, Project, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from conftest import default_test_dsn, attach_tokens, auth_headers, issue_session  # noqa: E402

# 测试库名跟 conftest 一致：PMTOOL_TEST_DSN 可覆盖（整条 DSN）。
# 不硬编码库名是必须的——本机常有多个 pytest 进程并行跑，共用一个库会互相清库。
TEST_DSN = default_test_dsn()


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=f"ou_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{uuid.uuid4().hex[:6]}", name="李四", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{uuid.uuid4().hex[:6]}", name="李总", role="admin")
    session.add_all([pm, dev, qa, lead])
    session.flush()
    proj = Project(name="看板测试项目", pm_id=pm.id)
    session.add(proj)
    session.flush()
    session.add(DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责"))
    session.commit()
    attach_tokens(session, [pm, dev, qa, lead])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {"pm": pm, "dev": dev, "qa": qa, "lead": lead, "project": proj}
    finally:
        with engine.begin() as conn:
            from sqlalchemy import text

            for t in (
                "saved_views",
                "follow_up_events",
                "follow_ups",
                "rejections",
                "test_rounds",
                "notification_outbox",
                "audit_logs",
                "dev_assignments",
                "projects",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def test_health(client):
    c, _ = client
    assert c.get("/api/health").json()["status"] == "ok"


# ---------------------------------------------------------------------------
# 团队层指标
# ---------------------------------------------------------------------------
def test_team_metrics_allowed_for_product_and_admin(client):
    """2026-12-24 角色改造：团队指标只给产品与管理员（测试看不到）。"""
    c, w = client
    for role in ("pm", "lead"):
        r = c.get("/api/metrics/team", headers=auth_headers(w[role]))
        assert r.status_code == 200, f"{role} 应可看团队指标"
        body = r.json()
        assert body["caliber_version"] == "v1"
        assert "computed_at" in body
        assert "assignment_count" in body
        assert "first_pass_rate" in body
        assert "avg_acceptance_rounds" in body


def test_team_metrics_denied_for_dev_and_qa(client):
    """研发与测试无权看团队层指标（权限矩阵）。"""
    c, w = client
    for role in ("dev", "qa"):
        r = c.get("/api/metrics/team", headers=auth_headers(w[role]))
        assert r.status_code == 403, f"{role} 不应能看团队指标"


# ---------------------------------------------------------------------------
# 个人层事实清单
# ---------------------------------------------------------------------------
def test_personal_facts_dev_can_view_self_only(client):
    c, w = client
    mine = c.get(
        f"/api/metrics/personal/{w['dev'].id}", headers=auth_headers(w["dev"])
    )
    assert mine.status_code == 200
    body = mine.json()
    # 无比率字段
    for k in ("rate", "ratio", "percent", "rank", "pass_rate"):
        assert k not in body

    other = c.get(
        f"/api/metrics/personal/{w['qa'].id}", headers=auth_headers(w["dev"])
    )
    assert other.status_code == 403


def test_personal_facts_lead_and_qa_can_view_anyone(client):
    c, w = client
    for viewer in ("lead", "qa"):
        r = c.get(
            f"/api/metrics/personal/{w['dev'].id}",
            headers=auth_headers(w[viewer]),
        )
        assert r.status_code == 200


def test_personal_facts_unknown_user_404(client):
    c, w = client
    r = c.get(
        "/api/metrics/personal/nope", headers=auth_headers(w["lead"])
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 保存视图
# ---------------------------------------------------------------------------
def test_saved_view_create_list_delete(client):
    c, w = client
    r = c.post(
        "/api/saved-views",
        headers=auth_headers(w["pm"]),
        json={
            "name": "我的待跟进",
            "scope": "follow_up",
            "config": {"filter": {"status": "待处理"}, "group": "severity"},
        },
    )
    assert r.status_code == 201
    vid = r.json()["id"]

    listed = c.get("/api/saved-views", headers=auth_headers(w["pm"])).json()
    assert any(v["id"] == vid for v in listed)
    assert any(v["name"] == "我的待跟进" for v in listed)

    deleted = c.delete(
        f"/api/saved-views/{vid}", headers=auth_headers(w["pm"])
    )
    assert deleted.status_code == 204


def test_saved_view_duplicate_name_conflict(client):
    c, w = client
    body = {"name": "同名", "scope": "project", "config": {}}
    assert c.post("/api/saved-views", headers=auth_headers(w["pm"]), json=body).status_code == 201
    r2 = c.post("/api/saved-views", headers=auth_headers(w["pm"]), json=body)
    assert r2.status_code == 409


def test_saved_view_only_owner_can_delete(client):
    c, w = client
    r = c.post(
        "/api/saved-views",
        headers=auth_headers(w["pm"]),
        json={"name": "PM 的视图", "scope": "metric", "config": {}},
    )
    vid = r.json()["id"]
    r2 = c.delete(f"/api/saved-views/{vid}", headers=auth_headers(w["dev"]))
    assert r2.status_code == 403


def test_saved_view_scope_validated(client):
    c, w = client
    r = c.post(
        "/api/saved-views",
        headers=auth_headers(w["pm"]),
        json={"name": "非法 scope", "scope": "hack", "config": {}},
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# PM 的数据范围：只能看「所管项目」里的业绩（矩阵 1.1 的「看谁」+ 范围）
# ---------------------------------------------------------------------------
def test_personal_facts_pm_sees_only_managed_projects(client, engine):
    """研发同时接了两个 PM 的项目时，PM 甲不得从清单里看到乙的项目。

    审计员实测的泄露路径：只做「有无共管项目」的门禁、不过滤 payload，
    于是乙的机密项目名称、轮次、打回问题全部出现在甲的响应里。
    """
    from datetime import datetime, timezone

    c, w = client
    from pmtool.db import make_session_factory
    from pmtool.models import DevAssignment, Project, TestRound, User

    factory = make_session_factory(engine)
    s = factory()
    other_pm = User(feishu_open_id=f"ou_pm2_{uuid.uuid4().hex[:6]}", name="别的 PM", role="product")
    s.add(other_pm)
    s.flush()
    secret_proj = Project(name="乙的机密项目", pm_id=other_pm.id)
    s.add(secret_proj)
    s.flush()
    # 同一个 dev 也接了这个机密项目的活
    s.add(
        DevAssignment(
            project_id=secret_proj.id,
            dev_id=w["dev"].id,
            role="主责",
            assigned_at=datetime(2026, 2, 1, tzinfo=timezone.utc),
        )
    )
    # 我方项目也有一个接手记录（否则门禁不过）
    s.add(
        DevAssignment(
            project_id=w["project"].id,
            dev_id=w["dev"].id,
            role="主责",
            assigned_at=datetime(2026, 2, 1, tzinfo=timezone.utc),
        )
    )
    s.commit()
    s.close()

    r = c.get(
        f"/api/metrics/personal/{w['dev'].id}",
        headers=auth_headers(w["pm"]),
        params={"start": "2026-01-01T00:00:00Z", "end": "2026-12-31T00:00:00Z"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    names = [f["project_name"] for f in body["facts"]]
    assert "乙的机密项目" not in names, f"PM 甲看到了别人管的项目: {names}"
    assert "看板测试项目" in names, names
    # 事实行里也不能出现那个项目 id
    assert all(f["project_id"] != secret_proj.id for f in body["facts"])


def test_personal_facts_pm_without_shared_project_403(client, engine):
    """PM 与某研发没有任何共管项目 → 403（门禁不变）。"""
    from pmtool.db import make_session_factory
    from pmtool.models import Project, User

    c, w = client
    factory = make_session_factory(engine)
    s = factory()
    outsider = User(
        feishu_open_id=f"ou_pm3_{uuid.uuid4().hex[:6]}", name="无共管 PM", role="product"
    )
    s.add(outsider)
    s.flush()
    s.add(Project(name="他自己管的项目", pm_id=outsider.id))
    s.commit()
    outsider_token = issue_session(s, outsider)
    s.close()

    r = c.get(
        f"/api/metrics/personal/{w['dev'].id}",
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    assert r.status_code == 403, r.text
