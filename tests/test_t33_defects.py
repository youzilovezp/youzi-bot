"""T33 缺陷管理与四层级关系。

层级关系（用户 2026-12-24 指定）：
- 空间 1:N 项目
- 项目 1:N 需求（requirement_docs）
- 需求 1:N 缺陷（新表 defects）
- 项目 1:1 看板（新表 boards，project_id 唯一）

缺陷只保留核心字段：所属需求 / 标题 / 详情 / 严重度 / 状态 / 负责人 / 创建人 / 创建时间。
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    AuditLog,
    Board,
    Defect,
    Project,
    Requirement,
    RequirementDoc,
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
    lead = User(feishu_open_id=_u("ou_lead"), name="李总", role="admin", username=_u("t33"))
    pm = User(feishu_open_id=_u("ou_pm"), name="张敏", role="product", username=_u("t33"))
    dev = User(feishu_open_id=_u("ou_dev"), name="李四", role="dev", username=_u("t33"))
    qa = User(feishu_open_id=_u("ou_qa"), name="王芳", role="qa", username=_u("t33"))
    session.add_all([lead, pm, dev, qa])
    session.flush()

    space = Space(name=_u("空间"), created_by=lead.id)
    session.add(space)
    session.flush()
    session.add_all(
        [
            SpaceMember(space_id=space.id, user_id=lead.id),
            SpaceMember(space_id=space.id, user_id=pm.id),
        ]
    )
    # 两个项目在同一空间；第三个项目不归属空间（未归属）
    p1 = Project(name=_u("项目一"), pm_id=pm.id, space_id=space.id)
    p2 = Project(name=_u("项目二"), pm_id=pm.id, space_id=space.id)
    p3 = Project(name=_u("未归属项目"), pm_id=pm.id)
    session.add_all([p1, p2, p3])
    session.flush()

    doc1 = RequirementDoc(
        project_id=p1.id, title="需求A-登录", url="https://example.com/a1", version="v1"
    )
    doc2 = RequirementDoc(
        project_id=p1.id, title="需求A-导出", url="https://example.com/a2", version="v1"
    )
    doc3 = RequirementDoc(
        project_id=p2.id, title="需求B-列表", url="https://example.com/b1", version="v1"
    )
    req1 = Requirement(project_id=p1.id, title="需求A-登录", doc_id=doc1.id)
    req2 = Requirement(project_id=p1.id, title="需求A-导出", doc_id=doc2.id)
    req3 = Requirement(project_id=p2.id, title="需求B-列表", doc_id=doc3.id)
    session.add_all([doc1, doc2, doc3, req1, req2, req3])
    session.commit()
    attach_tokens(session, [lead, pm, dev, qa])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {
            "lead": lead,
            "pm": pm,
            "dev": dev,
            "qa": qa,
            "space": space,
            "p1": p1,
            "p2": p2,
            "p3": p3,
            "doc1": doc1,
            "doc2": doc2,
            "doc3": doc3,
            "req1": req1,
            "req2": req2,
            "req3": req3,
            "factory": factory,
        }
    finally:
        with engine.begin() as conn:
            for t in (
                "audit_logs",
                "defects",
                "boards",
                "requirements",
                "requirement_doc_versions",
                "requirement_docs",
                "space_members",
                "projects",
                "spaces",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(user) -> dict:
    return auth_headers(user)


def _create_defect(c, actor, requirement_id, title="页面报错", **over):
    body = {"requirement_id": requirement_id, "title": title}
    body.update(over)
    r = c.post("/api/defects", headers=_h(actor), json=body)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------------------
# 层级关系：空间 1:N 项目 1:N 需求 1:N 缺陷
# ---------------------------------------------------------------------------
def test_requirement_has_many_defects_and_project_has_many_requirements(client):
    c, w = client
    p1 = w["p1"]
    doc1, doc2, req1, req2 = w["doc1"], w["doc2"], w["req1"], w["req2"]

    # 项目 1:N 需求：再通过接口登记一条需求文档
    r = c.post(
        f"/api/projects/{p1.id}/docs",
        headers=_h(w["pm"]),
        json={"title": "需求A-权限", "url": "https://example.com/a3", "version": "v1"},
    )
    assert r.status_code == 201, r.text
    docs = c.get(f"/api/projects/{p1.id}/docs", headers=_h(w["pm"])).json()
    assert len(docs) == 3

    # 需求 1:N 缺陷：同一条需求下登记两条（登录成员 dev 也能登记）
    d1 = _create_defect(
        c, w["dev"], req1.id, "登录按钮没反应", severity="P1", assignee_id=w["dev"].id
    )
    d2 = _create_defect(c, w["qa"], req1.id, "登录页文案写错")
    d3 = _create_defect(c, w["pm"], req2.id, "导出少一列")
    assert d1["requirement_id"] == req1.id
    assert d1["requirement_title"] == "需求A-登录"
    assert d1["project_id"] == p1.id
    assert d1["project_name"] == p1.name
    assert d1["space_id"] == w["space"].id
    assert d1["space_name"] == w["space"].name
    assert d1["status"] == "待处理"
    assert d1["severity"] == "P1"
    assert d1["created_by_name"] == "李四"
    assert d1["assignee_name"] == "李四"

    # 按需求过滤：doc1 下正好两条；doc2 下一条
    by_req = c.get(
        f"/api/defects?requirement_id={req1.id}", headers=_h(w["dev"])
    ).json()
    assert {x["id"] for x in by_req} == {d1["id"], d2["id"]}
    by_req2 = c.get(
        f"/api/defects?requirement_id={req2.id}", headers=_h(w["dev"])
    ).json()
    assert [x["id"] for x in by_req2] == [d3["id"]]

    # 空间 1:N 项目 -> 项目过滤/空间过滤都能把缺陷收进正确的层级
    by_project = c.get(f"/api/defects?project_id={p1.id}", headers=_h(w["dev"])).json()
    assert len(by_project) == 3
    by_space = c.get(f"/api/defects?space_id={w['space'].id}", headers=_h(w["dev"])).json()
    assert len(by_space) == 3
    # 另一个空间/项目下没有缺陷
    other_space = c.get("/api/defects?space_id=nope", headers=_h(w["dev"])).json()
    assert other_space == []

    # 数据库层外键：defect.requirement_id 必须指向存在的需求
    session = w["factory"]()
    try:
        bad = Defect(requirement_id=_u("no-such-doc"), title="孤儿缺陷")
        session.add(bad)
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()
    finally:
        session.close()


def test_defect_create_validation(client):
    c, w = client
    # 不存在的需求 -> 404
    r = c.post(
        "/api/defects",
        headers=_h(w["dev"]),
        json={"requirement_id": _u("nope"), "title": "孤儿"},
    )
    assert r.status_code == 404, r.text
    # 空标题 / 超长标题 / 非法严重度 -> 400
    for body, msg in (
        ({"requirement_id": w["req1"].id, "title": "  "}, "标题"),
        ({"requirement_id": w["req1"].id, "title": "x", "severity": "P9"}, "严重度"),
        (
            {"requirement_id": w["req1"].id, "title": "x", "assignee_id": _u("nobody")},
            "负责人",
        ),
    ):
        r = c.post("/api/defects", headers=_h(w["dev"]), json=body)
        assert r.status_code == 400, (msg, r.text)
    # 不存在的缺陷更新 -> 404
    r = c.post("/api/defects/nope/update", headers=_h(w["dev"]), json={"status": "已关闭"})
    assert r.status_code == 404, r.text


def test_defect_update_fields_filters_and_audit(client):
    c, w = client
    p1, p2 = w["p1"], w["p2"]
    d = _create_defect(c, w["qa"], w["req1"].id, "初始标题")
    assert d["assignee_id"] is None and d["assignee_name"] is None

    # 更新核心字段：状态 / 严重度 / 负责人 / 标题 / 详情
    r = c.post(
        f"/api/defects/{d['id']}/update",
        headers=_h(w["dev"]),
        json={
            "title": "改过的标题",
            "detail": "复现步骤：点一下就好",
            "severity": "P0",
            "status": "处理中",
            "assignee_id": w["dev"].id,
        },
    )
    assert r.status_code == 200, r.text
    row = r.json()
    assert row["title"] == "改过的标题"
    assert row["detail"] == "复现步骤：点一下就好"
    assert row["severity"] == "P0"
    assert row["status"] == "处理中"
    assert row["assignee_id"] == w["dev"].id
    assert row["assignee_name"] == "李四"

    # 未传的字段不动；assignee_id 传 null 表示清空
    r = c.post(
        f"/api/defects/{d['id']}/update",
        headers=_h(w["qa"]),
        json={"assignee_id": None},
    )
    assert r.status_code == 200 and r.json()["assignee_id"] is None
    assert r.json()["status"] == "处理中"

    # 非法状态 / 严重度被拒
    assert (
        c.post(
            f"/api/defects/{d['id']}/update",
            headers=_h(w["qa"]),
            json={"status": "已完成"},
        ).status_code
        == 400
    )
    assert (
        c.post(
            f"/api/defects/{d['id']}/update",
            headers=_h(w["qa"]),
            json={"severity": "P7"},
        ).status_code
        == 400
    )

    # 再建两条不同层级/状态，验证过滤
    d2 = _create_defect(c, w["pm"], w["req1"].id, "待处理一条")
    d3 = _create_defect(c, w["pm"], w["req3"].id, "另一个项目的")
    c.post(f"/api/defects/{d3['id']}/update", headers=_h(w["pm"]), json={"status": "已关闭"})

    qs = lambda q: [x["id"] for x in c.get(f"/api/defects?{q}", headers=_h(w["qa"])).json()]
    assert set(qs(f"project_id={p1.id}")) == {d["id"], d2["id"]}
    assert qs(f"project_id={p2.id}") == [d3["id"]]
    assert qs("status=待处理") == [d2["id"]]
    assert qs("status=已关闭") == [d3["id"]]
    assert qs(f"requirement_id={w['req3'].id}") == [d3["id"]]

    # 改动留了审计（谁改了状态）
    session = w["factory"]()
    try:
        logs = session.execute(
            select(AuditLog).where(
                AuditLog.entity == "defect", AuditLog.entity_id == d["id"]
            )
        ).scalars().all()
        fields = {(x.field, x.old_value, x.new_value) for x in logs}
        assert ("status", "待处理", "处理中") in fields
        assert ("severity", "P2", "P0") in fields
    finally:
        session.close()


# ---------------------------------------------------------------------------
# 项目与看板一对一
# ---------------------------------------------------------------------------
def test_project_board_is_one_to_one(client):
    c, w = client
    p1 = w["p1"]

    # 新建项目（经接口）自动得到一块看板，且接口可查
    r = c.post("/api/projects", headers=_h(w["lead"]), json={"name": "带看板的新项目"})
    assert r.status_code == 201, r.text
    new_pid = r.json()["id"]
    b = c.get(f"/api/projects/{new_pid}/board", headers=_h(w["pm"]))
    assert b.status_code == 200, b.text
    payload = b.json()
    assert payload["project_id"] == new_pid
    assert payload["name"] == "带看板的新项目"
    assert payload["id"]

    # 概览与项目列表都带同一个 board_id
    ov = c.get(f"/api/projects/{new_pid}/overview", headers=_h(w["pm"])).json()
    assert ov["project"]["board_id"] == payload["id"]
    projects = c.get("/api/projects", headers=_h(w["pm"])).json()
    row = next(x for x in projects if x["id"] == new_pid)
    assert row["board_id"] == payload["id"]

    # 再查一次还是同一块看板（读接口幂等，不会每次新建）
    assert c.get(f"/api/projects/{new_pid}/board", headers=_h(w["pm"])).json()["id"] == payload["id"]

    # 数据库唯一约束：同一项目插第二块看板直接报错
    session = w["factory"]()
    try:
        session.add(Board(project_id=new_pid))
        with pytest.raises(IntegrityError) as exc:
            session.flush()
        assert "uq_boards_project" in str(exc.value).lower()
        session.rollback()
    finally:
        session.close()

    # 已有项目（夹具里直接用 ORM 建的）也自动有看板；不存在的项目 404
    assert w["p1"].id
    b1 = c.get(f"/api/projects/{p1.id}/board", headers=_h(w["pm"]))
    assert b1.status_code == 200 and b1.json()["project_id"] == p1.id
    assert c.get("/api/projects/nope/board", headers=_h(w["pm"])).status_code == 404
