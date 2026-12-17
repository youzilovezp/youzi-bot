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

TEST_DSN = "postgresql+psycopg://postgres:postgres@127.0.0.1:55432/pmtool_test"


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=f"ou_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="pm")
    dev = User(feishu_open_id=f"ou_dev_{uuid.uuid4().hex[:6]}", name="李四", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{uuid.uuid4().hex[:6]}", name="李总", role="lead")
    session.add_all([pm, dev, qa, lead])
    session.flush()
    proj = Project(name="看板测试项目", pm_id=pm.id)
    session.add(proj)
    session.flush()
    session.add(DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责"))
    session.commit()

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
def test_team_metrics_allowed_for_pm_qa_lead(client):
    c, w = client
    for role in ("pm", "qa", "lead"):
        r = c.get("/api/metrics/team", headers={"X-User-Id": w[role].id})
        assert r.status_code == 200, f"{role} 应可看团队指标"
        body = r.json()
        assert body["caliber_version"] == "v1"
        assert "computed_at" in body
        assert "assignment_count" in body
        assert "first_pass_rate" in body
        assert "avg_acceptance_rounds" in body


def test_team_metrics_denied_for_dev(client):
    """研发无权看团队层指标（权限矩阵）。"""
    c, w = client
    r = c.get("/api/metrics/team", headers={"X-User-Id": w["dev"].id})
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 个人层事实清单
# ---------------------------------------------------------------------------
def test_personal_facts_dev_can_view_self_only(client):
    c, w = client
    mine = c.get(
        f"/api/metrics/personal/{w['dev'].id}", headers={"X-User-Id": w["dev"].id}
    )
    assert mine.status_code == 200
    body = mine.json()
    # 无比率字段
    for k in ("rate", "ratio", "percent", "rank", "pass_rate"):
        assert k not in body

    other = c.get(
        f"/api/metrics/personal/{w['qa'].id}", headers={"X-User-Id": w["dev"].id}
    )
    assert other.status_code == 403


def test_personal_facts_lead_and_qa_can_view_anyone(client):
    c, w = client
    for viewer in ("lead", "qa"):
        r = c.get(
            f"/api/metrics/personal/{w['dev'].id}",
            headers={"X-User-Id": w[viewer].id},
        )
        assert r.status_code == 200


def test_personal_facts_unknown_user_404(client):
    c, w = client
    r = c.get(
        "/api/metrics/personal/nope", headers={"X-User-Id": w["lead"].id}
    )
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 保存视图
# ---------------------------------------------------------------------------
def test_saved_view_create_list_delete(client):
    c, w = client
    r = c.post(
        "/api/saved-views",
        headers={"X-User-Id": w["pm"].id},
        json={
            "name": "我的待跟进",
            "scope": "follow_up",
            "config": {"filter": {"status": "待处理"}, "group": "severity"},
        },
    )
    assert r.status_code == 201
    vid = r.json()["id"]

    listed = c.get("/api/saved-views", headers={"X-User-Id": w["pm"].id}).json()
    assert any(v["id"] == vid for v in listed)
    assert any(v["name"] == "我的待跟进" for v in listed)

    deleted = c.delete(
        f"/api/saved-views/{vid}", headers={"X-User-Id": w["pm"].id}
    )
    assert deleted.status_code == 204


def test_saved_view_duplicate_name_conflict(client):
    c, w = client
    body = {"name": "同名", "scope": "project", "config": {}}
    assert c.post("/api/saved-views", headers={"X-User-Id": w["pm"].id}, json=body).status_code == 201
    r2 = c.post("/api/saved-views", headers={"X-User-Id": w["pm"].id}, json=body)
    assert r2.status_code == 409


def test_saved_view_only_owner_can_delete(client):
    c, w = client
    r = c.post(
        "/api/saved-views",
        headers={"X-User-Id": w["pm"].id},
        json={"name": "PM 的视图", "scope": "metric", "config": {}},
    )
    vid = r.json()["id"]
    r2 = c.delete(f"/api/saved-views/{vid}", headers={"X-User-Id": w["dev"].id})
    assert r2.status_code == 403


def test_saved_view_scope_validated(client):
    c, w = client
    r = c.post(
        "/api/saved-views",
        headers={"X-User-Id": w["pm"].id},
        json={"name": "非法 scope", "scope": "hack", "config": {}},
    )
    assert r.status_code == 422
