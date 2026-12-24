"""T15 lead 纠错界面配套接口测试。

对应阶段 4。后端纠错命令本来就存在（commands_correction.py），
但没有界面，也没有 rejections 列表接口，纠错入口是断的。

覆盖：
- GET /api/rejections 列表（含 rejected_at、round_no、project_name）
- GET /api/follow-ups 返回纠错所需字段
- 纠错接口的权限（仅 lead）与理由必填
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
from pmtool.services import feishu_auth, passwords as pwd  # noqa: E402

PASSWORDS = {"lead_t15": "lead123456", "qa_t15": "qa123456", "dev_t15": "dev123456"}


@pytest.fixture
def w(engine):
    """造项目 + 一轮打回（带一条工单），返回 (client, factory, ctx)。"""
    from pmtool.models import DevAssignment, Project, TestRound
    from pmtool.services import commands as cmd

    factory = make_session_factory(engine)
    session = factory()
    lead = User(name="李总", role="admin", username="lead_t15", password_hash=pwd.hash_password("lead123456"))
    qa = User(name="王芳", role="qa", username="qa_t15", password_hash=pwd.hash_password("qa123456"))
    dev = User(name="李四", role="dev", username="dev_t15", password_hash=pwd.hash_password("dev123456"))
    session.add_all([lead, qa, dev])
    session.flush()
    proj = Project(name="纠错项目", pm_id=None)
    session.add(proj)
    session.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    session.add(asg)
    session.flush()
    rnd = cmd.submit_acceptance(session, dev, proj.id, asg.id, doc_version="v1.0")
    session.flush()
    rej = cmd.reject_round(
        session,
        qa,
        rnd.round_id,
        [cmd.IssueInput(title="登录态失效后仍显示已登录", assignee_id=dev.id)],
        summary="首轮验收不通过",
    )
    session.commit()
    ctx = {
        "lead": lead, "qa": qa, "dev": dev,
        "project": proj, "assignment": asg,
        "round_id": rnd.round_id,
        "rejection_id": rej.rejection_id,
        "follow_up_id": rej.follow_up_ids[0],
    }
    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    yield client, factory, ctx
    session.execute(text("DELETE FROM notification_outbox WHERE event_type LIKE 'round.%'"))
    session.execute(text("DELETE FROM follow_up_events WHERE follow_up_id IN (SELECT id FROM follow_ups WHERE title LIKE '登录态%')"))
    session.execute(text("DELETE FROM follow_ups WHERE project_id = :p"), {"p": proj.id})
    session.execute(text("DELETE FROM rejections WHERE test_round_id = :r"), {"r": rnd.round_id})
    session.execute(text("DELETE FROM test_rounds WHERE id = :r"), {"r": rnd.round_id})
    session.execute(text("DELETE FROM dev_assignments WHERE project_id = :p"), {"p": proj.id})
    session.execute(text("DELETE FROM projects WHERE id = :p"), {"p": proj.id})
    for u in (lead, qa, dev):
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
# rejections 列表
# ---------------------------------------------------------------------------
def test_rejections_list(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.get("/api/rejections")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == ctx["rejection_id"]
    assert row["round_no"] == 1
    assert row["project_name"] == "纠错项目"
    assert row["rejected_at"]
    assert row["rejected_by_name"] == "王芳"


def test_rejections_filter_by_project(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.get(f"/api/rejections?project_id={ctx['project'].id}")
    assert len(r.json()) == 1
    r2 = client.get("/api/rejections?project_id=no-such-project")
    assert len(r2.json()) == 0


def test_rejections_requires_login(w):
    client, _f, _ctx = w
    assert client.get("/api/rejections").status_code == 401


# ---------------------------------------------------------------------------
# follow-ups 返回纠错所需字段
# ---------------------------------------------------------------------------
def test_follow_ups_expose_correction_fields(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.get("/api/follow-ups")
    assert r.status_code == 200
    row = next(x for x in r.json() if x["id"] == ctx["follow_up_id"])
    for key in ("responsibility", "severity", "resolved_at", "verified_at",
                "origin_assignment_id", "assignee_name", "project_name"):
        assert key in row, f"缺字段 {key}"
    assert row["assignee_name"] == "李四"
    assert row["project_name"] == "纠错项目"


# ---------------------------------------------------------------------------
# 纠错接口
# ---------------------------------------------------------------------------
def test_lead_can_correct_responsibility(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.post(
        f"/api/commands/correct-follow-up/{ctx['follow_up_id']}",
        json={"corrected_fields": {"responsibility": "需求"}, "reason": "责任归属填错了"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["corrected_fields"] == ["responsibility"]
    assert body["previous_id"] == ctx["follow_up_id"]
    assert body["follow_up_id"] != ctx["follow_up_id"], "纠错写新记录，不覆盖原行"


def test_lead_can_correct_timestamps(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.post(
        f"/api/commands/correct-follow-up/{ctx['follow_up_id']}",
        json={
            "corrected_fields": {
                "resolved_at": "2026-12-19T06:00:00+00:00",
                "verified_at": "2026-12-19T07:00:00+00:00",
            },
            "reason": "时间录错了",
        },
    )
    assert r.status_code == 200, r.text
    assert set(r.json()["corrected_fields"]) == {"resolved_at", "verified_at"}


def test_correction_requires_reason(w):
    """不填理由不能纠错（矩阵 1.1 / §3.5）。"""
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.post(
        f"/api/commands/correct-follow-up/{ctx['follow_up_id']}",
        json={"corrected_fields": {"responsibility": "需求"}, "reason": "   "},
    )
    assert r.status_code == 400
    assert "理由" in r.json()["detail"]


def test_non_lead_cannot_correct(w):
    """非 lead 不能纠错（qa / dev 都试）。"""
    client, _f, ctx = w
    for who in ("qa", "dev"):
        auth(client, ctx[who])
        r = client.post(
            f"/api/commands/correct-follow-up/{ctx['follow_up_id']}",
            json={"corrected_fields": {"responsibility": "需求"}, "reason": "试试"},
        )
        assert r.status_code == 403, f"{who} 应该被拒"
        assert "管理员" in r.json()["detail"]


def test_correction_requires_login(w):
    client, _f, ctx = w
    r = client.post(
        f"/api/commands/correct-follow-up/{ctx['follow_up_id']}",
        json={"corrected_fields": {"responsibility": "需求"}, "reason": "x"},
    )
    assert r.status_code == 401


def test_cannot_correct_status(w):
    """状态只能走状态机命令，不能经纠错改。"""
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.post(
        f"/api/commands/correct-follow-up/{ctx['follow_up_id']}",
        json={"corrected_fields": {"status": "已关闭"}, "reason": "试试"},
    )
    assert r.status_code == 400
    assert "状态和结论不能直接改" in r.json()["detail"]


# ---------------------------------------------------------------------------
# 纠打回时间
# ---------------------------------------------------------------------------
def test_lead_can_correct_rejection_time(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.post(
        f"/api/commands/correct-rejection-time/{ctx['rejection_id']}",
        json={
            "rejected_at": "2026-12-18T08:30:00+00:00",
            "reason": "打回时间录错了",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["new_rejected_at"].startswith("2026-12-18T08:30")


def test_non_lead_cannot_correct_rejection_time(w):
    client, _f, ctx = w
    auth(client, ctx["qa"])
    r = client.post(
        f"/api/commands/correct-rejection-time/{ctx['rejection_id']}",
        json={"rejected_at": "2026-12-18T08:30:00+00:00", "reason": "试试"},
    )
    assert r.status_code == 403
    assert "管理员" in r.json()["detail"]


def test_correct_rejection_time_requires_reason(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.post(
        f"/api/commands/correct-rejection-time/{ctx['rejection_id']}",
        json={"rejected_at": "2026-12-18T08:30:00+00:00", "reason": ""},
    )
    # 请求体校验（Field(min_length=1)）就会拒，不必等服务层
    assert r.status_code in (400, 422)


def test_correct_rejection_time_unknown_id_404(w):
    client, _f, ctx = w
    auth(client, ctx["lead"])
    r = client.post(
        "/api/commands/correct-rejection-time/no-such-id",
        json={"rejected_at": "2026-12-18T08:30:00+00:00", "reason": "x"},
    )
    assert r.status_code == 404
