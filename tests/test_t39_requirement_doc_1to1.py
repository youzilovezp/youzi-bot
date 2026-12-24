"""T39 需求与需求文档一对一（1:1）+ 项目动态可读性回归。

用户口径（2026-12-23）：
- 「需求文档不应该仅仅是需求里的一个字段么」「需求、需求文档一对一关系」；
- 项目概览里的「项目动态」可读性（时区一致、一次操作合并成一句话、新建不拆成几条默认值）。
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import FollowUp, Project, Requirement, RequirementDoc, RequirementDocVersion, User  # noqa: E402
from pmtool.services import feishu_auth, ledger as ledger_svc, spaces as space_svc  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


def _u(tag: str) -> str:
    return f"{tag}_{uuid.uuid4().hex[:8]}"


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=_u("ou_pm"), name="张敏", role="product", username=_u("t39p"))
    dev = User(feishu_open_id=_u("ou_dev"), name="李四", role="dev", username=_u("t39d"))
    # 建项目只有管理员能做（B1）；产品建好项目后是项目成员，能在项目里建需求
    admin = User(feishu_open_id=_u("ou_admin"), name="李总", role="admin", username=_u("t39a"))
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
                "milestones",
                "progress_entries",
                "projects",
                "users",
            ):
                if t == "projects":
                    conn.execute(text("DELETE FROM projects"))
                else:
                    conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(u) -> dict:
    return auth_headers(u)


def test_requirement_doc_strict_one_to_one_lifecycle(client):
    c, w = client
    pm = w["pm"]
    pid = c.post("/api/projects", headers=_h(w["admin"]), json={"name": "1对1项目", "pm_id": pm.id}).json()["id"]

    # 1. 建需求时直接填它的文档链接与版本 → 需求与文档都建好，专属归属
    r1 = c.post(
        f"/api/projects/{pid}/requirements",
        headers=_h(pm),
        json={"title": "登录需求", "doc_url": "https://example.com/login-v1", "doc_version": "v1.0"},
    )
    assert r1.status_code == 201, r1.text
    d1 = r1.json()
    assert d1["doc_id"] and d1["doc_url"] == "https://example.com/login-v1" and d1["doc_version"] == "v1.0"

    # 2. 数据库 UNIQUE：同一 doc_id 不能同时属于两条需求
    s = w["factory"]()
    try:
        r_other = Requirement(project_id=pid, title="抢同一文档", doc_id=d1["doc_id"], status="进行中")
        s.add(r_other)
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()

        # 文档存在游离时补不上 UNIQUE：验证库里没有无主文档（通过正常接口建的文档都有需求）
        unbound = s.execute(
            text("SELECT count(*) FROM requirement_docs WHERE id NOT IN (SELECT doc_id FROM requirements WHERE doc_id IS NOT NULL)")
        ).scalar()
        assert unbound == 0
    finally:
        s.close()

    # 3. 更新需求里的文档链接/版本 → 文档行不新增第二条，版本历史多一条快照（旧快照保留）
    upd = c.post(
        f"/api/requirements/{d1['id']}/update",
        headers=_h(pm),
        json={"doc_url": "https://example.com/login-v2", "doc_version": "v1.1"},
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["doc_id"] == d1["doc_id"]
    assert upd.json()["doc_url"] == "https://example.com/login-v2"

    vers = c.get(f"/api/projects/{pid}/docs/{d1['doc_id']}/versions", headers=_h(pm)).json()
    assert len(vers) == 2 and vers[0]["version"] == "v1.1"

    # 4. 级联：删除需求 → 需求行与它的专属文档、版本快照一并删除；若旗下有缺陷则拒删保护数据
    dele = c.post(f"/api/requirements/{d1['id']}/delete", headers=_h(pm))
    assert dele.status_code == 200, dele.text
    s = w["factory"]()
    try:
        assert s.get(Requirement, d1["id"]) is None, "删除需求后需求行本身也必须删掉（不能留空壳）"
        assert s.get(RequirementDoc, d1["doc_id"]) is None, "专属需求文档一并删除"
        cnt = s.query(RequirementDocVersion).filter(RequirementDocVersion.doc_id == d1["doc_id"]).count()
        assert cnt == 0
    finally:
        s.close()

    # 5. 有缺陷的需求拒删保护数据；无缺陷需求删除时卡片保留并解除挂接
    r_guard = c.post(f"/api/projects/{pid}/requirements", headers=_h(pm), json={"title": "有缺陷的需求", "doc_url": "https://example.com/g"}).json()
    d_guard = c.post("/api/defects", headers=_h(pm), json={"requirement_id": r_guard["id"], "title": "保护缺陷"})
    assert d_guard.status_code == 201, d_guard.text
    blocked = c.post(f"/api/requirements/{r_guard['id']}/delete", headers=_h(pm))
    assert blocked.status_code == 400 and "缺陷" in blocked.json()["detail"]

    r_keep = c.post(f"/api/projects/{pid}/requirements", headers=_h(pm), json={"title": "带卡片的需求", "doc_url": "https://example.com/k"}).json()
    # 建需求已经自动带上它那张卡片（需求 : 卡片 = 1 : 1）
    card_id = r_keep["card_id"]
    assert card_id, "建需求必须自动生成卡片"
    dele2 = c.post(f"/api/requirements/{r_keep['id']}/delete", headers=_h(pm))
    assert dele2.status_code == 200, dele2.text
    s = w["factory"]()
    try:
        fu = s.get(FollowUp, card_id)
        assert fu is None, "删需求时它那张卡片跟着删（卡片就是需求，不能留半截）"
    finally:
        s.close()


def test_legacy_doc_endpoints_never_create_orphan_docs(client):
    """旧 POST /projects/{id}/docs 与上传接口也不会造出无主的游离需求文档。"""
    c, w = client
    pm = w["pm"]
    pid = c.post("/api/projects", headers=_h(w["admin"]), json={"name": "文档兼容项目", "pm_id": pm.id}).json()["id"]
    r = c.post(
        f"/api/projects/{pid}/docs",
        headers=_h(pm),
        json={"title": "旧接口文档", "url": "https://example.com/legacy", "version": "v1"},
    )
    assert r.status_code == 201, r.text
    reqs = c.get(f"/api/projects/{pid}/requirements", headers=_h(pm)).json()
    assert any(x["doc_id"] == r.json()["id"] and x["title"] == "旧接口文档" for x in reqs), reqs

    # 上传文件接口同样挂到对应需求下
    up = c.post(
        f"/api/projects/{pid}/docs/upload",
        headers=_h(pm),
        files={"file": ("req.txt", b"hello requirement", "text/plain")},
        data={"title": "上传的需求文档", "version": "v1"},
    )
    assert up.status_code == 201, up.text
    reqs2 = c.get(f"/api/projects/{pid}/requirements", headers=_h(pm)).json()
    assert any(x["doc_id"] == up.json()["id"] and x["doc_file_name"] == "req.txt" for x in reqs2), reqs2


def test_project_activity_grouping_and_timezone_readable(client):
    """动态把同一秒的新建默认值合并成一句，时间按本地（UTC+8）显示而不是差 8 小时。"""
    _, w = client
    s = w["factory"]()
    try:
        pm = s.query(User).filter(User.username == w["pm"].username).one()
        dev = s.query(User).filter(User.username == w["dev"].username).one()
        proj = Project(name=_u("动态项目"), pm_id=pm.id)
        s.add(proj)
        s.flush()
        fu = FollowUp(code="TSK 777", title="时区验证工单", project_id=proj.id, status="待处理", severity="P1")
        s.add(fu)
        s.flush()
        # 模拟一次提交里同时写状态 + 修复时间（UTC 06:15:22 → 北京时间 14:15:22）
        from pmtool.models import AuditLog
        s.add_all([
            AuditLog(entity="follow_up", entity_id=fu.id, field="status", old_value=None, new_value="待处理",
                     actor_id=dev.id, at=datetime(2026, 12, 23, 6, 15, 22, tzinfo=timezone.utc)),
            AuditLog(entity="follow_up", entity_id=fu.id, field="severity", old_value=None, new_value="P1",
                     actor_id=dev.id, at=datetime(2026, 12, 23, 6, 15, 22, tzinfo=timezone.utc)),
            AuditLog(entity="follow_up", entity_id=fu.id, field="status", old_value="处理中", new_value="待确认",
                     actor_id=dev.id, at=datetime(2026, 12, 23, 6, 16, 0, tzinfo=timezone.utc)),
            AuditLog(entity="follow_up", entity_id=fu.id, field="resolved_at", old_value=None,
                     new_value="2026-12-23T06:15:22+00:00",
                     actor_id=dev.id, at=datetime(2026, 12, 23, 6, 16, 0, tzinfo=timezone.utc)),
        ])
        s.flush()
        acts = space_svc.project_activity(s, proj.id, limit=10)
        bodies = [a["body"] for a in acts]
        # 新建合并成一句，不再拆成「设置了状态」「设置了严重度」
        assert any("新建了工单" in b and "P1" in b for b in bodies), bodies
        assert not any("设置了状态" in b or "设置了严重度" in b for b in bodies), bodies
        # 状态与修复时间合并，修复时间是北京时间 14:15 而不是 UTC 06:15
        assert any("待确认" in b and "14:15" in b and "06:15" not in b for b in bodies), bodies
        # 目标编号单独给前端标签渲染
        assert all(a["target_code"] == "TSK 777" for a in acts)
        # 撤销
        s.rollback()
    finally:
        s.close()
