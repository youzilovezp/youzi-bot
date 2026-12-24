"""需求文档版本快照：在线预览 + 版本 diff。

覆盖：
- 登记文档时自动写初始版本快照（含可选正文）
- 登记新版本：追加快照（旧快照不动）+ 更新文档当前字段 + 留审计
- 权限：只有 PM（所管项目）/ lead 能登记新版本；dev/qa 403
- 校验：正文快照超长 400
- 在线预览：版本详情返回正文快照
- 版本 diff：字段级 + 正文按行（+/-/相同）
- 版本快照不属于该文档 / 该文档不属于该项目 → 404
"""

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
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import (  # noqa: E402
    Project,
    User,
)
from pmtool.services import doc_versions as dv_svc  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=f"ou_dv_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="product")
    pm2 = User(feishu_open_id=f"ou_dv_pm2_{uuid.uuid4().hex[:6]}", name="赵PM", role="product")
    dev = User(feishu_open_id=f"ou_dv_dev_{uuid.uuid4().hex[:6]}", name="李四", role="dev")
    qa = User(feishu_open_id=f"ou_dv_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    lead = User(feishu_open_id=f"ou_dv_lead_{uuid.uuid4().hex[:6]}", name="李总", role="admin")
    session.add_all([pm, pm2, dev, qa, lead])
    session.flush()
    proj = Project(name="文档版本测试项目", pm_id=pm.id)
    session.add(proj)
    session.commit()
    attach_tokens(session, [pm, pm2, dev, qa, lead])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {
            "pm": pm, "pm2": pm2, "dev": dev, "qa": qa, "lead": lead,
            "project": proj, "session": session,
        }
    finally:
        with engine.begin() as conn:
            from sqlalchemy import text

            for t in (
                "requirement_doc_versions",
                "requirement_docs",
                "dev_assignments",
                "projects",
                "users",
            ):
                conn.execute(text(f"DELETE FROM {t}"))
        session.close()


def _h(user) -> dict:
    return auth_headers(user)


def _add_doc(c, w, **over):
    pid = w["project"].id
    body = {"title": "需求文档 v1", "url": "https://example.com/doc", "version": "v1"}
    body.update(over)
    r = c.post(f"/api/projects/{pid}/docs", headers=_h(w["pm"]), json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---------------------------------------------------------------------------
# 初始版本快照
# ---------------------------------------------------------------------------
def test_register_doc_creates_initial_version(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w, content="第一版正文\n第二条要求")

    r = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions", headers=_h(w["pm"]))
    assert r.status_code == 200, r.text
    rows = r.json()
    assert len(rows) == 1
    v = rows[0]
    assert v["version"] == "v1"
    assert v["title"] == "需求文档 v1"
    assert v["url"] == "https://example.com/doc"
    assert v["created_by_name"] == "张敏"
    assert v["has_content"] is True


def test_initial_version_without_content(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w)
    rows = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions", headers=_h(w["pm"])).json()
    assert len(rows) == 1
    assert rows[0]["has_content"] is False


# ---------------------------------------------------------------------------
# 登记新版本
# ---------------------------------------------------------------------------
def test_add_version_appends_snapshot_and_updates_doc(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w, content="第一版正文")

    r = c.post(
        f"/api/projects/{pid}/docs/{doc_id}/versions",
        headers=_h(w["pm"]),
        json={
            "version": "v2",
            "url": "https://example.com/doc-v2",
            "content": "第一版正文\n新增一条要求",
            "note": "补充验收标准",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["version"] == "v2"

    # 版本列表：新的在前，两条都在（旧快照不被覆盖）
    rows = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions", headers=_h(w["pm"])).json()
    assert [x["version"] for x in rows] == ["v2", "v1"]
    assert rows[0]["note"] == "补充验收标准"

    # 文档当前字段已更新到 v2
    docs = c.get(f"/api/projects/{pid}/docs", headers=_h(w["pm"])).json()
    d = next(x for x in docs if x["id"] == doc_id)
    assert d["version"] == "v2"
    assert d["url"] == "https://example.com/doc-v2"


def test_add_version_defaults_to_current_fields(client):
    """不传 title/url/version 时沿用文档当前值。"""
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w, content="正文")

    r = c.post(
        f"/api/projects/{pid}/docs/{doc_id}/versions",
        headers=_h(w["pm"]),
        json={"content": "正文改了"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["title"] == "需求文档 v1"
    assert body["url"] == "https://example.com/doc"
    assert body["version"] == "v1"


def test_add_version_requires_pm_or_lead(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w)
    for actor in ("dev", "qa", "pm2"):
        r = c.post(
            f"/api/projects/{pid}/docs/{doc_id}/versions",
            headers=_h(w[actor]),
            json={"version": "v9"},
        )
        assert r.status_code == 403, f"{actor} 不应能登记新版本（{r.status_code}）"
    # lead 可以
    r = c.post(
        f"/api/projects/{pid}/docs/{doc_id}/versions",
        headers=_h(w["lead"]),
        json={"version": "v2"},
    )
    assert r.status_code == 201, r.text


def test_add_version_rejects_too_long_content(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w)
    r = c.post(
        f"/api/projects/{pid}/docs/{doc_id}/versions",
        headers=_h(w["pm"]),
        json={"version": "v2", "content": "x" * (dv_svc.MAX_DOC_CONTENT_LEN + 1)},
    )
    assert r.status_code == 400
    assert "过长" in r.json()["detail"]


def test_add_version_leaves_audit_when_fields_change(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w)
    c.post(
        f"/api/projects/{pid}/docs/{doc_id}/versions",
        headers=_h(w["pm"]),
        json={"version": "v2", "title": "需求文档 v2"},
    )
    from pmtool.models import AuditLog

    session = w["session"]
    rows = (
        session.query(AuditLog)
        .filter(AuditLog.entity == "requirement_doc", AuditLog.entity_id == doc_id)
        .all()
    )
    fields = {r.field for r in rows}
    assert "title" in fields, f"标题变更要留审计（现有 {fields}）"


# ---------------------------------------------------------------------------
# 在线预览：版本详情
# ---------------------------------------------------------------------------
def test_version_detail_returns_content(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w, content="第一版正文")
    rows = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions", headers=_h(w["qa"])).json()
    vid = rows[0]["id"]

    r = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions/{vid}", headers=_h(w["qa"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["content"] == "第一版正文"


def test_version_not_found_cross_doc(client):
    c, w = client
    pid = w["project"].id
    doc1 = _add_doc(c, w, title="文档一")
    doc2 = _add_doc(c, w, title="文档二")
    vid1 = c.get(f"/api/projects/{pid}/docs/{doc1}/versions", headers=_h(w["pm"])).json()[0]["id"]

    r = c.get(f"/api/projects/{pid}/docs/{doc2}/versions/{vid1}", headers=_h(w["pm"]))
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 版本 diff
# ---------------------------------------------------------------------------
def test_diff_versions_fields_and_content(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w, content="第一行\n第二行\n第三行")
    v1 = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions", headers=_h(w["pm"])).json()[0]

    c.post(
        f"/api/projects/{pid}/docs/{doc_id}/versions",
        headers=_h(w["pm"]),
        json={
            "version": "v2",
            "url": "https://example.com/doc-v2",
            "content": "第一行\n第二行改了\n第三行\n第四行",
        },
    )
    v2 = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions", headers=_h(w["pm"])).json()[0]

    r = c.get(
        f"/api/projects/{pid}/docs/{doc_id}/diff",
        headers=_h(w["pm"]),
        params={"from_id": v1["id"], "to_id": v2["id"]},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["from"]["version"] == "v1" and body["to"]["version"] == "v2"
    assert body["fields"]["version"]["changed"] is True
    assert body["fields"]["version"]["from"] == "v1"
    assert body["fields"]["version"]["to"] == "v2"
    assert body["fields"]["url"]["changed"] is True
    assert body["fields"]["title"]["changed"] is False

    content = body["content"]
    assert content["changed"] is True
    assert content["added"] == 2, f"新增 2 行（改后的第二行 + 第四行）：{content}"
    assert content["removed"] == 1, f"删 1 行（原第二行）：{content}"
    texts = [(op["op"], op["text"]) for op in content["ops"]]
    assert ("del", "第二行") in texts
    assert ("add", "第二行改了") in texts
    assert ("add", "第四行") in texts
    assert ("equal", "第一行") in texts


def test_diff_no_changes(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w, content="同一份正文")
    rows = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions", headers=_h(w["pm"])).json()
    v1 = rows[0]
    c.post(
        f"/api/projects/{pid}/docs/{doc_id}/versions",
        headers=_h(w["pm"]),
        json={"version": "v1", "content": "同一份正文"},
    )
    rows2 = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions", headers=_h(w["pm"])).json()
    v2 = rows2[0]

    r = c.get(
        f"/api/projects/{pid}/docs/{doc_id}/diff",
        headers=_h(w["pm"]),
        params={"from_id": v1["id"], "to_id": v2["id"]},
    )
    body = r.json()
    assert all(not f["changed"] for f in body["fields"].values())
    assert body["content"]["changed"] is False
    assert body["content"]["added"] == 0 and body["content"]["removed"] == 0


def test_diff_unknown_version_is_404(client):
    c, w = client
    pid = w["project"].id
    doc_id = _add_doc(c, w)
    vid = c.get(f"/api/projects/{pid}/docs/{doc_id}/versions", headers=_h(w["pm"])).json()[0]["id"]
    r = c.get(
        f"/api/projects/{pid}/docs/{doc_id}/diff",
        headers=_h(w["pm"]),
        params={"from_id": vid, "to_id": "does-not-exist"},
    )
    assert r.status_code == 404
