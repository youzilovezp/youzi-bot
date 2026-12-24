"""需求文档上传：登记方式从「只能贴链接」扩到「贴链接 / 传文件」两种。

覆盖：
- 上传成功后列表里带 file_name / file_size，url 指向下载端点
- 下载端点原样返回字节，Content-Disposition 带原文件名（含中文，RFC 5987）
- 权限：dev/qa 上传 403（与贴链接同一条权限：PM 所管项目 / lead）
- 校验：空文件 / 标题为空 / 超 5MB → 400
- 贴链接的文档没有文件 → 下载端点 404
- 两种方式在同一张列表里混排，各自可分辨（file_name 有没有值）
"""

from __future__ import annotations

import os
import sys
import uuid
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import Project, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from conftest import attach_tokens, auth_headers  # noqa: E402


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=f"ou_up_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_up_dev_{uuid.uuid4().hex[:6]}", name="李四", role="dev")
    session.add_all([pm, dev])
    session.flush()
    proj = Project(name="文档上传测试项目", pm_id=pm.id)
    session.add(proj)
    session.commit()
    attach_tokens(session, [pm, dev])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {"pm": pm, "dev": dev, "project": proj, "session": session}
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
                conn.execute(text(f"DELETE FROM {t} WHERE true"))


def test_upload_then_download_roundtrip(client):
    c, ctx = client
    pid, pm = ctx["project"].id, ctx["pm"]
    body = "# 需求文档\n\n第一版内容\n".encode()
    r = c.post(
        f"/api/projects/{pid}/docs/upload",
        headers=auth_headers(pm),
        data={"title": "登录改版需求", "version": "v1.0"},
        files={"file": ("需求说明.md", body, "text/markdown")},
    )
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["file_name"] == "需求说明.md"
    assert doc["file_size"] == len(body)

    # 列表里能看到上传的来源与文件名
    rows = c.get(f"/api/projects/{pid}/docs", headers=auth_headers(pm)).json()
    uploaded = [d for d in rows if d["id"] == doc["id"]][0]
    assert uploaded["file_name"] == "需求说明.md"
    assert uploaded["url"].endswith(f"/docs/{doc['id']}/file")

    # 下载原样返回字节 + 原文件名
    f = c.get(uploaded["url"], headers=auth_headers(pm))
    assert f.status_code == 200
    assert f.content == body
    disp = f.headers["content-disposition"]
    assert quote("需求说明.md") in disp
    assert "attachment" in disp


def test_link_doc_has_no_file_and_download_404(client):
    c, ctx = client
    pid, pm = ctx["project"].id, ctx["pm"]
    r = c.post(
        f"/api/projects/{pid}/docs",
        headers=auth_headers(pm),
        json={"title": "外链需求", "url": "https://example.com/doc"},
    )
    assert r.status_code == 201
    doc_id = r.json()["id"]
    rows = c.get(f"/api/projects/{pid}/docs", headers=auth_headers(pm)).json()
    link = [d for d in rows if d["id"] == doc_id][0]
    assert link["file_name"] is None
    assert c.get(f"/api/projects/{pid}/docs/{doc_id}/file", headers=auth_headers(pm)).status_code == 404


def test_upload_permission_and_validation(client):
    c, ctx = client
    pid, pm, dev = ctx["project"].id, ctx["pm"], ctx["dev"]
    payload = {"title": "需求", "file": ("a.txt", b"hello", "text/plain")}

    # dev 不能上传（与贴链接同一权限）
    r = c.post(f"/api/projects/{pid}/docs/upload", headers=auth_headers(dev), data={"title": "需求"}, files={"file": payload["file"]})
    assert r.status_code == 403

    # 空文件
    r = c.post(f"/api/projects/{pid}/docs/upload", headers=auth_headers(pm), data={"title": "需求"}, files={"file": ("a.txt", b"", "text/plain")})
    assert r.status_code == 400 and "空" in r.json()["detail"]

    # 标题为空
    r = c.post(f"/api/projects/{pid}/docs/upload", headers=auth_headers(pm), data={"title": "  "}, files={"file": ("a.txt", b"hi", "text/plain")})
    assert r.status_code == 400 and "标题" in r.json()["detail"]

    # 超过 5MB：API 层拒绝（400），库里不留记录
    big = b"x" * (5 * 1024 * 1024 + 1)
    r = c.post(f"/api/projects/{pid}/docs/upload", headers=auth_headers(pm), data={"title": "大文件"}, files={"file": ("big.bin", big, "application/octet-stream")})
    assert r.status_code == 400
    rows = c.get(f"/api/projects/{pid}/docs", headers=auth_headers(pm)).json()
    assert all(d["title"] != "大文件" for d in rows)


def test_oversize_file_message_comes_from_service(client):
    """大小上限的文案由 service 给出（API 层的 400 也可能来自 multipart 解析）。"""
    _, ctx = client
    from pmtool.services import ledger as ledger_svc

    session, pm = ctx["session"], ctx["pm"]
    with pytest.raises(ledger_svc.LedgerError) as e:
        ledger_svc.add_requirement_doc_file(
            session, pm, ctx["project"].id, "大文件", "big.bin", "application/octet-stream",
            b"x" * (5 * 1024 * 1024 + 1),
        )
    assert "过大" in str(e.value)
