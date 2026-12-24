"""T13 测试执行记录（test_run）测试：登记、查询、双口径统计、权限。

对应阶段 2。test_run 之前是死表，模型和外键都有，但没有任何 API 与界面，
需求里的「测试了几次」在系统里完全查不出来。

口径依据：docs/01-solution-v2.md 3.4「测试了几次」双口径
    验收口径 = test_round 数
    执行口径 = test_run 数，按 type 分列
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
from pmtool.models import DevAssignment, Project, TestRound, User  # noqa: E402
from pmtool.services import feishu_auth, passwords as pwd  # noqa: E402

PASSWORDS = {
    "pm_t13": "pm123456",
    "dev_t13": "dev123456",
    "dev2_t13": "dev123456",
    "qa_t13": "qa123456",
    "lead_t13": "lead123456",
}


@pytest.fixture
def w(engine):
    """造一个项目 + 一个接手记录 + 一轮验收，返回 (client, factory, ctx)。"""
    factory = make_session_factory(engine)
    session = factory()
    pm = User(name="张敏", role="product", username="pm_t13", password_hash=pwd.hash_password("pm123456"))
    dev = User(name="李四", role="dev", username="dev_t13", password_hash=pwd.hash_password("dev123456"))
    dev2 = User(name="王五", role="dev", username="dev2_t13", password_hash=pwd.hash_password("dev123456"))
    qa = User(name="王芳", role="qa", username="qa_t13", password_hash=pwd.hash_password("qa123456"))
    lead = User(name="李总", role="admin", username="lead_t13", password_hash=pwd.hash_password("lead123456"))
    session.add_all([pm, dev, dev2, qa, lead])
    session.flush()
    proj = Project(name="口径项目", pm_id=pm.id)
    session.add(proj)
    session.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    session.add(asg)
    session.flush()
    rnd = TestRound(
        project_id=proj.id, assignment_id=asg.id, round_no=1,
        submitted_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
        result="待验收",
    )
    session.add(rnd)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    ctx = {
        "pm": pm, "dev": dev, "dev2": dev2, "qa": qa, "lead": lead,
        "project": proj, "assignment": asg, "round": rnd,
    }
    yield client, factory, ctx
    # 清理顺序：先删引用了 user 的业务数据（project → assignment → round），
    # 再删 user，否则外键约束报错
    extra = ctx.get("extra_cleanup")
    if extra:
        session.execute(text("DELETE FROM test_runs WHERE round_id IN (SELECT id FROM test_rounds WHERE project_id = :p)"), {"p": extra})
        session.execute(text("DELETE FROM test_rounds WHERE project_id = :p"), {"p": extra})
        session.execute(text("DELETE FROM dev_assignments WHERE project_id = :p"), {"p": extra})
        session.execute(text("DELETE FROM projects WHERE id = :p"), {"p": extra})
    session.execute(text("DELETE FROM test_runs WHERE round_id = :r"), {"r": rnd.id})
    session.execute(text("DELETE FROM test_rounds WHERE id = :r"), {"r": rnd.id})
    session.execute(text("DELETE FROM dev_assignments WHERE id = :a"), {"a": asg.id})
    session.execute(text("DELETE FROM projects WHERE id = :p"), {"p": proj.id})
    for u in (pm, dev, dev2, qa, lead):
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
# 登记
# ---------------------------------------------------------------------------
def test_dev_can_record_self_test(w):
    """研发可登记「自测」（docs/01 §1.1：研发可登记修复与自测）。"""
    client, _f, ctx = w
    auth(client, ctx["dev"])
    r = client.post(
        "/api/test-runs",
        json={"round_id": ctx["round"].id, "type": "自测", "result": "通过"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["type"] == "自测"
    assert body["round_id"] == ctx["round"].id
    assert body["runner_id"] == ctx["dev"].id
    assert body["result"] == "通过"


def test_qa_can_record_acceptance_run(w):
    client, _f, ctx = w
    auth(client, ctx["qa"])
    r = client.post(
        "/api/test-runs",
        json={"round_id": ctx["round"].id, "type": "验收", "result": "2 个缺陷"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["type"] == "验收"


def test_qa_can_record_automation_run(w):
    client, _f, ctx = w
    auth(client, ctx["qa"])
    r = client.post(
        "/api/test-runs",
        json={"round_id": ctx["round"].id, "type": "自动化", "external_ref": "CI-1234"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["external_ref"] == "CI-1234"


def test_dev_cannot_record_acceptance_type(w):
    """研发登记「验收」会虚增验收执行次数，污染执行口径，必须拒。"""
    client, _f, ctx = w
    auth(client, ctx["dev"])
    r = client.post(
        "/api/test-runs", json={"round_id": ctx["round"].id, "type": "验收"}
    )
    assert r.status_code == 403
    assert "验收" in r.json()["detail"]


def test_pm_cannot_record(w):
    """PM 不是执行人，不能登记测试执行。"""
    client, _f, ctx = w
    auth(client, ctx["pm"])
    r = client.post(
        "/api/test-runs", json={"round_id": ctx["round"].id, "type": "自测"}
    )
    assert r.status_code == 403


def test_dev_cannot_record_on_other_dev_project(w):
    """研发只能给自己被指派的项目登记自测。"""
    client, _f, ctx = w
    auth(client, ctx["dev2"])
    r = client.post(
        "/api/test-runs", json={"round_id": ctx["round"].id, "type": "自测"}
    )
    assert r.status_code == 403
    assert "被指派" in r.json()["detail"]


def test_record_on_nonexistent_round_returns_404(w):
    client, _f, ctx = w
    auth(client, ctx["qa"])
    r = client.post(
        "/api/test-runs", json={"round_id": "no-such-round", "type": "验收"}
    )
    assert r.status_code == 404


def test_record_rejects_bad_type(w):
    client, _f, ctx = w
    auth(client, ctx["qa"])
    r = client.post(
        "/api/test-runs", json={"round_id": ctx["round"].id, "type": "随便"}
    )
    assert r.status_code == 422


def test_record_rejects_non_http_evidence_url(w):
    client, _f, ctx = w
    auth(client, ctx["qa"])
    r = client.post(
        "/api/test-runs",
        json={
            "round_id": ctx["round"].id,
            "type": "验收",
            "evidence_url": "javascript:alert(1)",
        },
    )
    assert r.status_code == 400
    assert "http" in r.json()["detail"]


def test_record_requires_login(w):
    client, _f, ctx = w
    r = client.post(
        "/api/test-runs", json={"round_id": ctx["round"].id, "type": "自测"}
    )
    assert r.status_code == 401


# ---------------------------------------------------------------------------
# 查询
# ---------------------------------------------------------------------------
def test_list_round_runs(w):
    client, _f, ctx = w
    auth(client, ctx["dev"])
    client.post("/api/test-runs", json={"round_id": ctx["round"].id, "type": "自测"})
    client.post("/api/test-runs", json={"round_id": ctx["round"].id, "type": "自测"})
    auth(client, ctx["qa"])
    client.post("/api/test-runs", json={"round_id": ctx["round"].id, "type": "验收"})

    r = client.get(f"/api/rounds/{ctx['round'].id}/runs")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 3
    types = [x["type"] for x in rows]
    assert types.count("自测") == 2
    assert types.count("验收") == 1


def test_rounds_endpoint_includes_test_counts(w):
    """项目验收轮次每行要带「本轮跑了 N 次测试」。"""
    client, _f, ctx = w
    auth(client, ctx["dev"])
    client.post("/api/test-runs", json={"round_id": ctx["round"].id, "type": "自测"})
    auth(client, ctx["qa"])
    client.post("/api/test-runs", json={"round_id": ctx["round"].id, "type": "验收"})

    r = client.get(f"/api/projects/{ctx['project'].id}/rounds")
    assert r.status_code == 200
    row = r.json()[0]
    assert row["test_counts"]["total"] == 2
    assert row["test_counts"]["by_type"] == {"自测": 1, "验收": 1}

    r_all = client.get("/api/rounds")
    assert r_all.status_code == 200
    listed = {x["id"]: x for x in r_all.json()}
    assert listed[ctx["round"].id]["test_counts"]["total"] == 2
    assert listed[ctx["round"].id]["test_counts"]["by_type"] == {"自测": 1, "验收": 1}


def test_rounds_endpoint_test_counts_zero_when_no_runs(w):
    client, _f, ctx = w
    auth(client, ctx["qa"])
    r = client.get(f"/api/projects/{ctx['project'].id}/rounds")
    row = r.json()[0]
    assert row["test_counts"]["total"] == 0
    assert row["test_counts"]["by_type"] == {}


# ---------------------------------------------------------------------------
# 双口径统计
# ---------------------------------------------------------------------------
def test_project_test_counts_dual_caliber(w):
    """docs/01 3.4：一轮验收里跑了 3 次执行 → 「验收 1 轮、执行 3 次」。"""
    client, _f, ctx = w
    auth(client, ctx["dev"])
    client.post("/api/test-runs", json={"round_id": ctx["round"].id, "type": "自测"})
    auth(client, ctx["qa"])
    client.post("/api/test-runs", json={"round_id": ctx["round"].id, "type": "验收"})
    client.post("/api/test-runs", json={"round_id": ctx["round"].id, "type": "自动化"})

    r = client.get(f"/api/projects/{ctx['project'].id}/test-counts")
    assert r.status_code == 200
    body = r.json()
    assert body["rounds_total"] == 1, "验收口径 = 轮次数"
    assert body["runs_total"] == 3, "执行口径 = 执行次数"
    assert body["runs_by_type"] == {"自测": 1, "验收": 1, "自动化": 1}


def test_project_test_counts_isolated_between_projects(w):
    """一个项目的执行次数不能串到另一个项目。"""
    client, factory, ctx = w
    session = factory()
    other = Project(name="另一个项目", pm_id=ctx["pm"].id)
    session.add(other)
    session.flush()
    other_asg = DevAssignment(project_id=other.id, dev_id=ctx["dev"].id, role="主责")
    session.add(other_asg)
    session.flush()
    other_round = TestRound(
        project_id=other.id, assignment_id=other_asg.id, round_no=1, result="待验收"
    )
    session.add(other_round)
    session.commit()
    other_id = other.id
    other_round_id = other_round.id
    session.close()
    ctx["extra_cleanup"] = other_id

    auth(client, ctx["dev"])
    client.post("/api/test-runs", json={"round_id": ctx["round"].id, "type": "自测"})
    client.post("/api/test-runs", json={"round_id": other_round_id, "type": "自测"})

    a = client.get(f"/api/projects/{ctx['project'].id}/test-counts").json()
    b = client.get(f"/api/projects/{other_id}/test-counts").json()
    assert a["runs_total"] == 1
    assert b["runs_total"] == 1
    assert a["rounds_total"] == 1
    assert b["rounds_total"] == 1


def test_counts_require_login(w):
    client, _f, ctx = w
    assert client.get(f"/api/projects/{ctx['project'].id}/test-counts").status_code == 401
