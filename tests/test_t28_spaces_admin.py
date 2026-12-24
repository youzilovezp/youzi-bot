"""T28 空间管理（我的团队）与管理员标记。

产品口径（对照板栗看板第六轮）：
- 管理员标记独立于角色：**任何角色成员都可以被设为管理员**（dev 也行），
  被设为管理员后能管人员与空间；但流程里的角色不变（谁能提交验收仍看 role）。
  role='admin' 继续按管理员对待（老数据不回填）。
- 空间管理页仅管理员能看，接口也按管理员门禁（403），不只是前端隐藏菜单。
- 看板的「负责人由空间创建者关联」：空间创建者即使不是管理员也能关联负责人；
  看板状态（四档人工表态）由负责人 / 空间创建者 / 管理员改。
- 概览接口带上空间、状态、权限开关与看板动态（来自 audit_logs）。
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
from pmtool.models import Project, Space, SpaceMember, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from pmtool.services import project_list  # noqa: E402
from pmtool.services import spaces as space_svc  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


def _u(tag: str) -> str:
    return f"{tag}_{uuid.uuid4().hex[:8]}"


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    lead = User(feishu_open_id=_u("ou_lead"), name="李总", role="admin", username=_u("t28"))
    pm = User(feishu_open_id=_u("ou_pm"), name="张敏", role="product", username=_u("t28"))
    dev = User(feishu_open_id=_u("ou_dev"), name="李四", role="dev", username=_u("t28"))
    other = User(feishu_open_id=_u("ou_qa"), name="王芳", role="qa", username=_u("t28"))
    session.add_all([lead, pm, dev, other])
    session.flush()

    proj = Project(name="空间里的看板", pm_id=pm.id)
    lone = Project(name="未归属看板", pm_id=pm.id)
    session.add_all([proj, lone])
    session.commit()
    attach_tokens(session, [lead, pm, dev, other])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {
            "lead": lead, "pm": pm, "dev": dev, "other": other,
            "project": proj, "lone": lone, "factory": factory,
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
                "space_members",
                "projects",
                "spaces",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(user) -> dict:
    return auth_headers(user)


def _make_space(c, actor, name=None) -> dict:
    r = c.post("/api/spaces", headers=_h(actor), json={"name": name or _u("空间")})
    assert r.status_code == 201, r.text
    return r.json()


def _move_project(c, actor, project_id, space_id):
    return c.post(
        f"/api/projects/{project_id}/space",
        headers=_h(actor),
        json={"space_id": space_id},
    )


# ---------------------------------------------------------------------------
# 管理员标记
# ---------------------------------------------------------------------------
def test_me_reports_is_admin_for_lead_and_flagged_dev(client):
    c, w = client
    assert c.get("/api/auth/me", headers=_h(w["lead"])).json()["is_admin"] is True
    assert c.get("/api/auth/me", headers=_h(w["dev"])).json()["is_admin"] is False

    r = c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w["lead"]),
        json={"is_admin": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["is_admin"] is True
    # 角色没被改：管理员是额外权限，不是新角色
    assert r.json()["role"] == "dev"
    assert c.get("/api/auth/me", headers=_h(w["dev"])).json()["is_admin"] is True


def test_any_role_becomes_admin_and_can_manage_users(client):
    c, w = client
    # 非管理员管不了人员（列表接口本来就对下拉框开放，门禁在写接口上）
    new_user = {
        "name": "无权建号",
        "username": _u("t28no"),
        "password": "pw123456",
        "role": "dev",
    }
    assert c.post("/api/admin/users", headers=_h(w["dev"]), json=new_user).status_code == 403

    c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w["lead"]),
        json={"is_admin": True},
    )
    # 研发被设为管理员后就能列人员、建号
    r = c.get("/api/admin/users", headers=_h(w["dev"]))
    assert r.status_code == 200
    r = c.post(
        "/api/admin/users",
        headers=_h(w["dev"]),
        json={
            "name": "新同事",
            "username": _u("t28new"),
            "password": "pw123456",
            "role": "dev",
        },
    )
    assert r.status_code in (200, 201), r.text

    # 不能取消自己的管理员（会锁死入口）
    r = c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w["dev"]),
        json={"is_admin": False},
    )
    assert r.status_code == 400

    # 别人可以取消他，取消后立刻失去人员管理权限
    r = c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w["lead"]),
        json={"is_admin": False},
    )
    assert r.status_code == 200 and r.json()["is_admin"] is False
    new_user["username"] = _u("t28no")
    assert c.post("/api/admin/users", headers=_h(w["dev"]), json=new_user).status_code == 403


# ---------------------------------------------------------------------------
# 空间管理门禁（仅管理员）
# ---------------------------------------------------------------------------
def test_space_endpoints_are_admin_only(client):
    """产品对空间是**只读可见**（能看到有哪些空间），写操作仍只有管理员能做。"""
    c, w = client
    # 产品：列表可读（200），建空间不行（403）
    assert c.get("/api/spaces", headers=_h(w["pm"])).status_code == 200
    assert c.post("/api/spaces", headers=_h(w["pm"]), json={"name": _u("x")}).status_code == 403
    # 研发 / 测试：连列表都看不到
    for who in ("dev", "other"):
        assert c.get("/api/spaces", headers=_h(w[who])).status_code == 403, who
    # 管理员：全部可以
    assert c.get("/api/spaces", headers=_h(w["lead"])).status_code == 200


# ---------------------------------------------------------------------------
# 空间生命周期与成员
# ---------------------------------------------------------------------------
def test_space_lifecycle_and_members(client):
    c, w = client
    sp = _make_space(c, w["lead"], name=_u("研发空间"))
    # 创建者自动成为成员
    assert [m["id"] for m in sp["members"]] == [w["lead"].id]
    assert sp["creator_name"] == "李总"
    sid = sp["id"]

    # 重复名字 400
    r = c.post("/api/spaces", headers=_h(w["lead"]), json={"name": sp["name"]})
    assert r.status_code == 400

    # 加成员；重复加 400
    r = c.post(f"/api/spaces/{sid}/members", headers=_h(w["lead"]), json={"user_id": w["dev"].id})
    assert r.status_code == 201
    assert {m["id"] for m in r.json()["members"]} == {w["lead"].id, w["dev"].id}
    r = c.post(f"/api/spaces/{sid}/members", headers=_h(w["lead"]), json={"user_id": w["dev"].id})
    assert r.status_code == 400

    # 创建者移不出去（负责人由创建者关联）
    r = c.post(
        f"/api/spaces/{sid}/members/{w['lead'].id}/remove", headers=_h(w["lead"])
    )
    assert r.status_code == 400

    # 普通成员可以移出
    r = c.post(f"/api/spaces/{sid}/members/{w['dev'].id}/remove", headers=_h(w["lead"]))
    assert r.status_code == 200
    assert [m["id"] for m in r.json()["members"]] == [w["lead"].id]

    # 改名
    r = c.post(
        f"/api/spaces/{sid}/update", headers=_h(w["lead"]), json={"name": _u("改名后")}
    )
    assert r.status_code == 200 and r.json()["name"] != sp["name"]

    # 里面有看板时删不掉
    assert _move_project(c, w["lead"], w["project"].id, sid).status_code == 200
    r = c.post(f"/api/spaces/{sid}/delete", headers=_h(w["lead"]))
    assert r.status_code == 400
    # 挪走之后能删
    assert _move_project(c, w["lead"], w["project"].id, None).status_code == 200
    assert c.post(f"/api/spaces/{sid}/delete", headers=_h(w["lead"])).status_code == 200


# ---------------------------------------------------------------------------
# 负责人由空间创建者关联 / 看板状态
# ---------------------------------------------------------------------------
def test_space_creator_sets_owner_even_without_admin(client):
    c, w = client
    # 研发先被设为管理员，创建空间，再被取消管理员 —— 他仍是空间创建者
    c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w["lead"]),
        json={"is_admin": True},
    )
    sp = _make_space(c, w["dev"])
    c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w["lead"]),
        json={"is_admin": False},
    )
    assert _move_project(c, w["lead"], w["project"].id, sp["id"]).status_code == 200

    # 创建者现在不是管理员，仍能关联负责人
    r = c.post(
        f"/api/projects/{w['project'].id}/owner",
        headers=_h(w["dev"]),
        json={"pm_id": w["other"].id},
    )
    assert r.status_code == 200, r.text
    assert r.json()["pm_id"] == w["other"].id
    assert r.json()["pm_name"] == "王芳"

    # 不在这个空间里的 pm 改不了负责人
    r = c.post(
        f"/api/projects/{w['project'].id}/owner",
        headers=_h(w["pm"]),
        json={"pm_id": w["pm"].id},
    )
    assert r.status_code == 403

    # 停用的人不能关联为负责人
    r = c.post(
        f"/api/projects/{w['project'].id}/owner",
        headers=_h(w["dev"]),
        json={"pm_id": "nope"},
    )
    assert r.status_code == 400


def test_board_status_options_and_permissions(client):
    c, w = client
    sp = _make_space(c, w["lead"])
    _move_project(c, w["lead"], w["project"].id, sp["id"])
    # 让 pm 当负责人：负责人能改状态，但改不了负责人
    _move_project(c, w["lead"], w["project"].id, sp["id"])
    c.post(
        f"/api/projects/{w['project'].id}/owner",
        headers=_h(w["lead"]),
        json={"pm_id": w["pm"].id},
    )

    # 非法状态 400
    r = c.post(
        f"/api/projects/{w['project'].id}/board-status",
        headers=_h(w["pm"]),
        json={"status": "假的"},
    )
    assert r.status_code == 400

    r = c.post(
        f"/api/projects/{w['project'].id}/board-status",
        headers=_h(w["pm"]),
        json={"status": "存在风险"},
    )
    assert r.status_code == 200 and r.json()["board_status"] == "存在风险"

    # 负责人改不了负责人
    r = c.post(
        f"/api/projects/{w['project'].id}/owner",
        headers=_h(w["pm"]),
        json={"pm_id": w["dev"].id},
    )
    assert r.status_code == 403

    # 既不是管理员/创建者/负责人的人改不了状态
    r = c.post(
        f"/api/projects/{w['project'].id}/board-status",
        headers=_h(w["dev"]),
        json={"status": "偏离进度"},
    )
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 概览与列表
# ---------------------------------------------------------------------------
def test_overview_exposes_space_status_permissions_and_activity(client):
    c, w = client
    sp = _make_space(c, w["lead"], name="研发一队")
    _move_project(c, w["lead"], w["project"].id, sp["id"])
    c.post(
        f"/api/projects/{w['project'].id}/board-status",
        headers=_h(w["lead"]),
        json={"status": "存在风险"},
    )

    r = c.get(f"/api/projects/{w['project'].id}/overview", headers=_h(w["lead"]))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["space"]["name"] == "研发一队"
    assert data["space"]["creator_name"] == "李总"
    assert data["project"]["space_name"] == "研发一队"
    assert data["project"]["board_status"] == "存在风险"
    assert data["permissions"]["can_set_owner"] is True
    assert data["permissions"]["can_set_status"] is True
    # 动态里有状态变更，人能看懂
    texts = [a["text"] for a in data["activity"]]
    assert any("存在风险" in t for t in texts), texts

    # 无权限的人打开概览：能看到状态，但按钮它是关的
    r = c.get(f"/api/projects/{w['project'].id}/overview", headers=_h(w["dev"]))
    d2 = r.json()
    assert d2["project"]["board_status"] == "存在风险"
    assert d2["permissions"]["can_set_owner"] is False
    assert d2["permissions"]["can_set_status"] is False


def test_project_summary_carries_space_and_status(client):
    c, w = client
    sp = _make_space(c, w["lead"], name="研发二队")
    _move_project(c, w["lead"], w["project"].id, sp["id"])
    r = c.get("/api/projects", headers=_h(w["lead"]))
    assert r.status_code == 200
    rows = r.json()
    rows = rows["items"] if isinstance(rows, dict) else rows
    mine = next(p for p in rows if p["id"] == w["project"].id)
    assert mine["space_id"] == sp["id"]
    assert mine["space_name"] == "研发二队"
    assert mine["board_status"] == "暂无状态"


def test_project_activity_reads_audit(client):
    """动态来自 audit_logs：改负责人应出现在动态里，不用另造表。"""
    c, w = client
    sp = _make_space(c, w["lead"])
    _move_project(c, w["lead"], w["project"].id, sp["id"])
    c.post(
        f"/api/projects/{w['project'].id}/owner",
        headers=_h(w["lead"]),
        json={"pm_id": w["dev"].id},
    )
    acts = space_svc.project_activity(
        w["factory"](), w["project"].id, limit=5
    )
    assert any("负责人" in a["text"] and "李四" in a["text"] for a in acts)


def test_space_service_rejects_bad_input(client, db):
    """服务层直测：空名、超长、重复名都拦在 400 前，脏数据不进库。"""
    c, w = client
    lead = db.get(User, w["lead"].id)
    with pytest.raises(space_svc.SpaceError):
        space_svc.create_space(db, lead, "   ")
    with pytest.raises(space_svc.SpaceError):
        space_svc.create_space(db, lead, "长" * 121)
    sp = space_svc.create_space(db, lead, _u("直测"))
    with pytest.raises(space_svc.SpaceError):
        space_svc.create_space(db, lead, sp["name"])
    with pytest.raises(space_svc.SpaceNotFound):
        space_svc.rename_space(db, lead, "nope", "x")


def test_list_users_marks_admin(client):
    c, w = client
    c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w["lead"]),
        json={"is_admin": True},
    )
    rows = c.get("/api/admin/users", headers=_h(w["lead"])).json()
    by_id = {u["id"]: u for u in rows}
    assert by_id[w["dev"].id]["is_admin"] is True
    assert by_id[w["pm"].id]["is_admin"] is False


def test_project_summary_uses_space_name(client, db):
    """project_list.project_summary 也带空间名与状态（列表页列用）。"""
    c, w = client
    factory = w["factory"]
    s = factory()
    try:
        lead = s.get(User, w["lead"].id)
        sp = space_svc.create_space(s, lead, _u("列表空间"))
        space_svc.set_project_space(s, lead, w["project"].id, sp["id"])
        space_svc.set_board_status(s, lead, w["project"].id, "正常进度")
        s.commit()
        proj = s.get(Project, w["project"].id)
        row = project_list.project_summary(s, proj)
        assert row["space_name"] == sp["name"]
        assert row["board_status"] == "正常进度"
    finally:
        s.close()


def test_activity_hides_internal_fields_and_translates_values(client, db):
    """看板动态是给人看的：不露出 undo_of / 外键 id / UUID，负责人与时间值翻成人话。"""
    from datetime import datetime, timezone
    from pmtool.models import AuditLog, FollowUp

    s = db
    proj = s.get(Project, client[1]["project"].id)
    dev_id = client[1]["dev"].id
    fu = FollowUp(project_id=proj.id, title="动态测试工单", status="处理中")
    s.add(fu)
    s.flush()
    s.add_all([
        AuditLog(entity="follow_up", entity_id=fu.id, field="undo_of", old_value="处理中",
                 new_value='{"undone_actor_id": "807e273b-4cd6-4130-965a-4cf74f944050"}', actor_id=dev_id),
        AuditLog(entity="follow_up", entity_id=fu.id, field="origin_assignment_id", old_value=None,
                 new_value="047a8170-eaa1-41ce-bc97-4fd265fa6835", actor_id=dev_id),
        AuditLog(entity="follow_up", entity_id=fu.id, field="assignee_id", old_value=None,
                 new_value=dev_id, actor_id=dev_id),
        AuditLog(entity="follow_up", entity_id=fu.id, field="resolved_at", old_value=None,
                 new_value="2026-12-22T10:01:08.356353+00:00", actor_id=dev_id),
        AuditLog(entity="project", entity_id=proj.id, field="pm_id", old_value=None,
                 new_value=dev_id, actor_id=dev_id),
    ])
    s.commit()
    try:
        acts = space_svc.project_activity(s, proj.id, limit=12)
        texts = [a["text"] for a in acts]
        joined = "\n".join(texts)
        assert "undo_of" not in joined and "undone_actor_id" not in joined
        assert "origin_assignment_id" not in joined
        assert not any("047a8170-" in t for t in texts)
        assert any("负责人" in t and "李四" in t for t in texts), texts
        assert any("修复时间" in t and "12-22 18:01" in t for t in texts), texts
    finally:
        s.rollback()


# ---------------------------------------------------------------------------
# 管理员标记的前后端语义必须一致（2026-12-24 第三轮审计补）
# ---------------------------------------------------------------------------
def test_flagged_admin_can_read_spaces_just_like_write(client):
    """标记持有者读空间与写空间必须一致。

    之前的自相矛盾：POST /api/spaces 的门禁是 assert_is_admin（含标记），
    GET /api/spaces 的门禁是 can_view_spaces（只看 role）——
    于是「能建空间却看不到空间」。
    标记给的权限里就包含「管空间」，读也必须认标记。
    """
    c, w = client
    c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w["lead"]),
        json={"is_admin": True},
    )
    # 研发被设为管理员后：能建，也能看
    r = c.post("/api/spaces", headers=_h(w["dev"]), json={"name": _u("标记空间")})
    assert r.status_code == 201, r.text
    assert c.get("/api/spaces", headers=_h(w["dev"])).status_code == 200


def test_flagged_admin_does_not_gain_flow_powers(client, engine):
    """标记**不**给流程能力：判结论与团队指标仍然只看 role。

    这是前端菜单与后端门禁对齐后的口径：
    标记持有者（role=dev）看得到「人员」「空间」，看不到「验收」「度量」——
    因为后端 can_verdict / can_view_team_metrics 只看 role。
    前端多给他一个入口 = 给他一堆必然 403 的入口。
    """
    c, w = client
    from pmtool.services import permissions as perm

    c.post(
        f"/api/admin/users/{w['dev'].id}/admin",
        headers=_h(w["lead"]),
        json={"is_admin": True},
    )
    # 接口层先确认标记真的生效了
    me = c.get("/api/auth/me", headers=_h(w["dev"])).json()
    assert me["is_admin"] is True and me["role"] == "dev"

    # 权限判定要读库里的最新状态（API 用的是另一个 session）
    factory = make_session_factory(engine)
    with factory() as s:
        dev = s.get(User, w["dev"].id)
        assert perm.can_verdict(s, dev) is False
        assert perm.can_view_team_metrics(dev) is False
        # 但管人、管空间、纠错是有的
        assert perm.is_admin(dev) is True
        assert perm.can_view_spaces(dev) is True
        assert perm.can_correct_timestamps(dev) is True
    # 团队指标接口真的拒
    assert c.get("/api/metrics/team", headers=_h(w["dev"])).status_code == 403
