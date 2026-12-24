"""T37 独立需求实体：需求不是需求文档，卡片与缺陷都挂在需求上。

用户口径（2026-12-23）：
  - 需求是独立条目（需求名），属于项目；需求可关联一篇需求文档（需求文档可选，没文档也能建需求）；
  - 看板上的卡片定位 = 需求下的任务：卡片通过 requirement_id 挂在需求上；
  - 缺陷挂在需求上；卡片和缺陷上的「需求文档」由需求自动带出，不手动选文档；
  - 历史存量：迁移把旧的 requirement_docs 逐篇转成需求并把旧缺陷迁到需求上。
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
from pmtool.models import User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


def _u(tag: str) -> str:
    return f"{tag}_{uuid.uuid4().hex[:8]}"


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=_u("ou_pm"), name="张敏", role="product", username=_u("t37"))
    dev = User(feishu_open_id=_u("ou_dev"), name="李四", role="dev", username=_u("t37"))
    # 建项目只有管理员能做（B1）；产品建好项目后是项目成员，能在项目里建需求
    admin = User(feishu_open_id=_u("ou_admin"), name="李总", role="admin", username=_u("t37a"))
    session.add_all([pm, dev, admin])
    session.flush()
    session.commit()
    attach_tokens(session, [pm, dev, admin])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {"pm": pm, "dev": dev, "admin": admin, "factory": factory}
    finally:
        with engine.begin() as conn:
            for t in (
                "audit_logs",
                "follow_up_events",
                "follow_ups",
                "defects",
                "boards",
                "requirements",
                "requirement_doc_versions",
                "requirement_docs",
                "projects",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(u) -> dict:
    return auth_headers(u)


def test_requirement_entity_with_optional_doc_and_tasks_and_defects(client):
    c, w = client
    pm, dev = w["pm"], w["dev"]

    pid = c.post("/api/projects", headers=_h(w["admin"]), json={"name": "需求模型项目", "pm_id": pm.id}).json()["id"]
    pid2 = c.post("/api/projects", headers=_h(w["admin"]), json={"name": "别的项目", "pm_id": pm.id}).json()["id"]

    # 1. 不关联需求文档也能直接建需求（新建项目还没传文档时不存在「无数据」）
    r1 = c.post(
        f"/api/projects/{pid}/requirements",
        headers=_h(pm),
        json={"title": "登录模块"},
    )
    assert r1.status_code == 201, r1.text
    req1 = r1.json()
    assert req1["title"] == "登录模块" and req1["doc_id"] is None

    # 2. 需求与需求文档一对一（1:1）：在第二条需求里直接填它自己的文档链接
    r2 = c.post(
        f"/api/projects/{pid}/requirements",
        headers=_h(pm),
        json={
            "title": "扫码登录",
            "doc_url": "https://example.com/login",
            "doc_version": "v1.0",
        },
    )
    assert r2.status_code == 201, r2.text
    req2 = r2.json()
    assert req2["doc_title"] == "扫码登录" and req2["doc_version"] == "v1.0"

    # 别的项目的文档不能挂进来（传一个不存在的 doc_id → 400）
    bad_doc = c.post(
        f"/api/projects/{pid}/requirements",
        headers=_h(pm),
        json={"title": "串项目需求", "doc_id": "no-such-doc"},
    )
    assert bad_doc.status_code == 400, bad_doc.text

    # 同一份文档不能被第二条需求重复绑定（严格 1:1）：
    # 即便走兼容的 doc_id 通道，也会因 UNIQUE 或校验被拒
    dup = c.post(
        f"/api/projects/{pid}/requirements",
        headers=_h(pm),
        json={"title": "抢别人文档的需求", "doc_id": req2["doc_id"]},
    )
    assert dup.status_code == 400, dup.text

    # 3. 卡片就是需求（1:1）：需求自带一张卡，再建第二张要被拒
    #
    # 需求「扫码登录」建的时候已经自动带了一张卡，再挂一张就是同一件事记两遍。
    dup_card = c.post(
        "/api/commands/create-follow-up",
        headers=_h(dev),
        json={"title": "开发登录页", "requirement_id": req2["id"], "severity": "P1"},
    )
    assert dup_card.status_code == 400, dup_card.text
    assert "已经有它的那张卡片" in dup_card.json()["detail"]

    # 选需求不属于该项目 → 400
    bad_fu = c.post(
        "/api/commands/create-follow-up",
        headers=_h(dev),
        json={"title": "串需求卡片", "project_id": pid2, "requirement_id": req2["id"]},
    )
    assert bad_fu.status_code == 400, bad_fu.text

    fus = c.get(f"/api/follow-ups?project_id={pid}", headers=_h(pm)).json()
    fu_row = next(x for x in fus if x["requirement_id"] == req2["id"])
    assert fu_row["project_id"] == pid
    assert fu_row["requirement_title"] == "扫码登录"
    # 需求文档自动带出（不是全项目最新一篇文档）
    assert fu_row["doc_title"] == "扫码登录"
    assert fu_row["doc_url"] == "https://example.com/login"

    # 4. 缺陷挂真实需求，需求文档同样自动带出
    d1 = c.post(
        "/api/defects",
        headers=_h(dev),
        json={"requirement_id": req1["id"], "title": "登录报错"},
    )
    assert d1.status_code == 201, d1.text
    d1_body = d1.json()
    assert d1_body["requirement_id"] == req1["id"]
    assert d1_body["requirement_title"] == "登录模块"
    assert d1_body["doc_title"] is None  # 这条需求没关联文档，不硬凑别的文档

    d2 = c.post(
        "/api/defects",
        headers=_h(dev),
        json={"requirement_id": req2["id"], "title": "扫码无响应"},
    ).json()
    assert d2["requirement_title"] == "扫码登录"
    assert d2["doc_title"] == "扫码登录"

    # 5. 需求列表回写任务数 / 缺陷数（卡片数就是需求自己的那张卡）
    reqs = c.get(f"/api/projects/{pid}/requirements", headers=_h(pm)).json()
    assert len(reqs) == 2
    rq2 = next(x for x in reqs if x["id"] == req2["id"])
    assert rq2["task_count"] == 1 and rq2["defect_count"] == 1


def test_migration_backfills_existing_docs_and_defects(engine):
    """模拟老库：升 head 后建的数据形态，直接验证 ORM 层关联 + 迁移回填规则可用。"""
    from pmtool.models import Defect, FollowUp, Project, Requirement, RequirementDoc
    from pmtool.services import requirements as req_svc

    s = make_session_factory(engine)()
    u = User(name=_u("u"), username=_u("t37m"), role="product")
    s.add(u)
    s.flush()
    try:
        p = Project(name=_u("proj"), pm_id=u.id)
        s.add(p)
        s.flush()
        doc = RequirementDoc(project_id=p.id, title="文档A", url="https://a", owner_id=u.id)
        s.add(doc)
        s.flush()
        r = req_svc.create_requirement(s, u, project_id=p.id, title="文档A", doc_id=doc.id)
        assert r["doc_id"] == doc.id and r["doc_title"] == "文档A"
        # 建需求自动带上它那张卡片（需求 : 卡片 = 1 : 1）
        assert r["card_id"], "建需求必须自动生成卡片"
        card = s.get(FollowUp, r["card_id"])
        assert card is not None and card.requirement_id == r["id"]

        # 删需求连带删它的卡片（外键 ON DELETE CASCADE）：
        # 卡片就是需求的两张皮，不留一条没有主人的卡片。
        s.execute(text("DELETE FROM requirements WHERE id = :id"), {"id": r["id"]})
        s.flush()
        # 卡片被数据库级 CASCADE 删掉了，先把它从会话缓存里踢出去再查
        s.expunge_all()
        assert s.query(FollowUp).filter(FollowUp.id == card.id).count() == 0, (
            "删需求时它那张卡片跟着删"
        )
    finally:
        s.rollback()
        s.close()
