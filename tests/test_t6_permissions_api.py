"""T6 API 层越权用例：矩阵里每个「—」通过 HTTP 都被 403 拒绝。"""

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
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=f"ou_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{uuid.uuid4().hex[:6]}", name="李四", role="dev")
    dev2 = User(feishu_open_id=f"ou_dev2_{uuid.uuid4().hex[:6]}", name="张三", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_lead_{uuid.uuid4().hex[:6]}", name="李总", role="admin")
    outsider = User(
        feishu_open_id=f"ou_out_{uuid.uuid4().hex[:6]}", name="别的PM", role="product"
    )
    session.add_all([pm, dev, dev2, qa, lead, outsider])
    session.flush()

    my_proj = Project(name="我管的项目", pm_id=pm.id)
    other_proj = Project(name="别人管的项目", pm_id=outsider.id)
    session.add_all([my_proj, other_proj])
    session.flush()

    asg = DevAssignment(project_id=my_proj.id, dev_id=dev.id, role="主责")
    asg2 = DevAssignment(project_id=my_proj.id, dev_id=dev2.id, role="主责")
    session.add_all([asg, asg2])
    session.commit()
    attach_tokens(session, [pm, dev, dev2, qa, lead, outsider])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {
            "pm": pm, "dev": dev, "dev2": dev2, "qa": qa, "lead": lead,
            "outsider": outsider, "project": my_proj, "other_project": other_proj,
            "asg": asg, "asg2": asg2,
        }
    finally:
        with engine.begin() as conn:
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


def _h(user) -> dict:
    return auth_headers(user)


# ---------------------------------------------------------------------------
# 提交验收：角色能力（测试 / 产品 / 管理员都能提交），研发仅限自己的 assignment
# ---------------------------------------------------------------------------
def test_submit_acceptance_qa_and_product_allowed(client):
    """2026-12-24 角色改造：测试与产品都能提交验收（不再只限 PM）。"""
    c, w = client
    for actor in ("qa", "pm"):
        # 同一项目同时只能有一轮「待验收」：先让研发提交一轮并判完，
        # 清空待验收队列，actor 自己才能再提交一轮。
        rid = _submit(c, w)
        c.post(f"/api/commands/pass-round/{rid}", headers=_h(w["lead"]), json={})
        r = c.post(
            "/api/commands/submit-acceptance",
            headers=_h(w[actor]),
            json={"project_id": w["project"].id, "assignment_id": w["asg"].id},
        )
        assert r.status_code == 201, f"{actor} 应能提交验收：{r.text}"
        # 把这一轮也判掉，为下一轮腾位置
        c.post(
            f"/api/commands/pass-round/{r.json()['round_id']}",
            headers=_h(w["lead"]),
            json={},
        )


def test_submit_acceptance_dev_on_other_assignment_403(client):
    c, w = client
    r = c.post(
        "/api/commands/submit-acceptance",
        headers=_h(w["dev"]),
        json={"project_id": w["project"].id, "assignment_id": w["asg2"].id},
    )
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 判打回：研发 403（测试 / 产品 / 管理员都可以）
# ---------------------------------------------------------------------------
def _submit(client, w):
    r = client.post(
        "/api/commands/submit-acceptance",
        headers=_h(w["dev"]),
        json={"project_id": w["project"].id, "assignment_id": w["asg"].id},
    )
    return r.json()["round_id"]


def test_reject_round_dev_403(client):
    """研发不能判打回。"""
    c, w = client
    rid = _submit(c, w)
    r = c.post(
        f"/api/commands/reject-round?round_id={rid}",
        headers=_h(w["dev"]),
        json={"issues": [{"title": "问题", "assignee_id": w["dev"].id}]},
    )
    assert r.status_code == 403, f"{r.text}"


def test_reject_round_qa_product_admin_allowed(client):
    """测试 / 产品 / 管理员都能判打回。"""
    c, w = client
    for actor in ("qa", "pm", "lead"):
        rid = _submit(c, w)
        r = c.post(
            f"/api/commands/reject-round?round_id={rid}",
            headers=_h(w[actor]),
            json={"issues": [{"title": "问题", "assignee_id": w["dev"].id}]},
        )
        assert r.status_code == 201, f"{actor} 应能判打回：{r.text}"
        # 判完这轮才能开下一轮（同一项目同时只允许一轮待验收）
        c.post(f"/api/commands/pass-round/{rid}", headers=_h(w["lead"]), json={})


# ---------------------------------------------------------------------------
# 复验：测试 / 产品 / 管理员可以，研发（不是负责人）不行
# ---------------------------------------------------------------------------
def test_verify_follow_up_dev_403(client):
    """研发不能复验别人的工单。"""
    c, w = client
    rid = _submit(c, w)
    rej = c.post(
        f"/api/commands/reject-round?round_id={rid}",
        headers=_h(w["qa"]),
        json={"issues": [{"title": "问题", "assignee_id": w["dev"].id}]},
    ).json()
    fid = rej["follow_up_ids"][0]
    c.post(f"/api/commands/resolve-follow-up/{fid}", headers=_h(w["dev"]), json={})

    r = c.post(
        f"/api/commands/verify-follow-up/{fid}",
        headers=_h(w["dev2"]),
        json={"passed": True},
    )
    assert r.status_code == 403


def test_verify_follow_up_qa_product_admin_allowed(client):
    """测试 / 产品 / 管理员都能复验。"""
    c, w = client
    for actor in ("qa", "pm", "lead"):
        rid = _submit(c, w)
        rej = c.post(
            f"/api/commands/reject-round?round_id={rid}",
            headers=_h(w["qa"]),
            json={"issues": [{"title": "问题", "assignee_id": w["dev"].id}]},
        ).json()
        fid = rej["follow_up_ids"][0]
        c.post(f"/api/commands/resolve-follow-up/{fid}", headers=_h(w["dev"]), json={})
        r = c.post(
            f"/api/commands/verify-follow-up/{fid}",
            headers=_h(w[actor]),
            json={"passed": True},
        )
        assert r.status_code == 200, f"{actor} 应能复验：{r.text}"


# ---------------------------------------------------------------------------
# 纠错：只有 lead（qa / pm / dev 都 403）
# ---------------------------------------------------------------------------
def test_correct_follow_up_only_lead(client):
    c, w = client
    rid = _submit(c, w)
    rej = c.post(
        f"/api/commands/reject-round?round_id={rid}",
        headers=_h(w["qa"]),
        json={"issues": [{"title": "问题", "assignee_id": w["dev"].id}]},
    ).json()
    fid = rej["follow_up_ids"][0]

    body = {"corrected_fields": {"responsibility": "需求"}, "reason": "裁决"}
    for actor in (w["dev"], w["pm"], w["qa"]):
        r = c.post(
            f"/api/commands/correct-follow-up/{fid}", headers=_h(actor), json=body
        )
        assert r.status_code == 403, f"{actor.role} 不应能纠错"

    ok = c.post(
        f"/api/commands/correct-follow-up/{fid}", headers=_h(w["lead"]), json=body
    )
    assert ok.status_code == 200
    assert ok.json()["superseded_by"]


# ---------------------------------------------------------------------------
# 看板：研发看团队层 403；研发看别人事实清单 403
# ---------------------------------------------------------------------------
def test_metrics_team_dev_403(client):
    c, w = client
    r = c.get("/api/metrics/team", headers=_h(w["dev"]))
    assert r.status_code == 403


def test_metrics_personal_dev_on_other_403(client):
    c, w = client
    r = c.get(
        f"/api/metrics/personal/{w['dev2'].id}", headers=_h(w["dev"])
    )
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 对已作废的行操作：必须 4xx（曾经漏成 500）
# ---------------------------------------------------------------------------
def test_operations_on_superseded_follow_up_are_4xx(client):
    c, w = client
    rid = _submit(c, w)
    rej = c.post(
        f"/api/commands/reject-round?round_id={rid}",
        headers=_h(w["qa"]),
        json={"issues": [{"title": "问题", "assignee_id": w["dev"].id}]},
    ).json()
    fid = rej["follow_up_ids"][0]

    # lead 纠错 → 产生新行，旧的 fid 变成已作废
    ok = c.post(
        f"/api/commands/correct-follow-up/{fid}",
        headers=_h(w["lead"]),
        json={"corrected_fields": {"responsibility": "需求"}, "reason": "裁决"},
    )
    assert ok.status_code == 200
    live_id = ok.json()["follow_up_id"]

    # 对已作废的行再纠 / 提交复验 / 复验 → 全部 400（不是 500）
    r2 = c.post(
        f"/api/commands/correct-follow-up/{fid}",
        headers=_h(w["lead"]),
        json={"corrected_fields": {"severity": "P2"}, "reason": "再纠一次"},
    )
    assert r2.status_code == 400, r2.text
    assert live_id in r2.json()["detail"]

    r3 = c.post(
        f"/api/commands/resolve-follow-up/{fid}", headers=_h(w["dev"]), json={}
    )
    assert r3.status_code == 400, r3.text
    r4 = c.post(
        f"/api/commands/verify-follow-up/{fid}",
        headers=_h(w["qa"]),
        json={"passed": True},
    )
    assert r4.status_code == 400, r4.text

    # 对当前有效行操作正常
    r5 = c.post(
        f"/api/commands/resolve-follow-up/{live_id}", headers=_h(w["dev"]), json={}
    )
    assert r5.status_code == 200, r5.text


# ---------------------------------------------------------------------------
# 边界：非法输入必须是 4xx，不能是 500（功能测试发现）
# ---------------------------------------------------------------------------
def test_reject_round_long_title_is_4xx_not_500(client):
    """标题超过 varchar(200) 时给 4xx；原先直接撑到数据库 → DataError → 500。"""
    c, w = client
    rid = _submit(c, w)

    r = c.post(
        f"/api/commands/reject-round?round_id={rid}",
        headers=_h(w["qa"]),
        json={"issues": [{"title": "A" * 300}]},
    )
    assert r.status_code == 400, f"应 400，实际 {r.status_code}: {r.text[:200]}"
    assert "过长" in r.json()["detail"]

    # 事务没写脏：轮次还是待验收，没产生 rejection/follow_up
    from sqlalchemy import text

    with c.app.state.session_factory() as s:
        assert s.execute(
            text("select result from test_rounds where id = :i"), {"i": rid}
        ).scalar() == "待验收"
        assert s.execute(
            text("select count(*) from rejections where test_round_id = :i"), {"i": rid}
        ).scalar() == 0


def test_reject_round_blank_title_is_400(client):
    """空标题 / 只有空白的标题 → 400。"""
    c, w = client
    rid = _submit(c, w)
    r = c.post(
        f"/api/commands/reject-round?round_id={rid}",
        headers=_h(w["qa"]),
        json={"issues": [{"title": "   "}]},
    )
    assert r.status_code == 400, r.text[:200]


# ---------------------------------------------------------------------------
# 建卡被拒要回 403，不是 500（角色改造时踩到的真 bug）
# ---------------------------------------------------------------------------
def test_create_follow_up_permission_denied_is_403_not_500(client):
    """非项目成员建卡 → 403，不是 500。

    2026-12-24 角色改造后「建卡」要判项目成员，
    结果 create-follow-up 这条命令没接 PermissionDenied，
    越权时直接冒成 500 —— 前端拿到的是「服务器错误」而不是
    「你没有这个权限」，用户和排查的人都被误导。
    """
    c, w = client
    r = c.post(
        "/api/commands/create-follow-up",
        headers=_h(w["qa"]),  # 测试不是这个项目的成员
        json={
            "project_id": w["project"].id,
            "title": "越权建卡",
            "source": "日常",
            "severity": "P2",
        },
    )
    assert r.status_code == 403, f"应 403，实际 {r.status_code}: {r.text[:200]}"
    assert "权限" in r.json()["detail"] or "成员" in r.json()["detail"]

    # 事务没写脏：没落下这张卡
    with c.app.state.session_factory() as s:
        assert s.execute(
            text("select count(*) from follow_ups where title = '越权建卡'")
        ).scalar() == 0
