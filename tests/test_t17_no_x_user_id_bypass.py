"""鉴权收口：X-User-Id 旁路已彻底删除。

背景：之前 `get_current_user` 接受客户端自报的 `X-User-Id` 头当身份，
那个头改一下就能变成别人，等于没有鉴权。本文件锁死这条规则：
**带 X-User-Id 也不能进系统，必须有服务端签发的会话凭证。**
"""

from __future__ import annotations

import os
import re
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
from pmtool.models import Project, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402

from conftest import attach_tokens, auth_headers  # noqa: E402


@pytest.fixture()
def client(engine):
    factory = make_session_factory(engine)
    session = factory()
    pm = User(feishu_open_id=f"ou_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="product")
    dev = User(feishu_open_id=f"ou_dev_{uuid.uuid4().hex[:6]}", name="李四", role="dev")
    session.add_all([pm, dev])
    session.flush()
    proj = Project(name="鉴权收口测试项目", pm_id=pm.id)
    session.add(proj)
    session.commit()
    attach_tokens(session, [pm, dev])

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    c = TestClient(app)
    try:
        yield c, {"pm": pm, "dev": dev, "project": proj}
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


# ---------------------------------------------------------------------------
# 旁路必须无效
# ---------------------------------------------------------------------------
def test_x_user_id_header_no_longer_authenticates(client):
    """只带 X-User-Id 头访问业务接口 → 401（旁路已删）。"""
    c, w = client
    r = c.get("/api/projects", headers={"X-User-Id": w["pm"].id})
    assert r.status_code == 401, r.text


def test_x_user_id_header_does_not_work_on_auth_me(client):
    """/api/auth/me 也不能靠 X-User-Id 认出用户。"""
    c, w = client
    r = c.get("/api/auth/me", headers={"X-User-Id": w["pm"].id})
    assert r.status_code == 401, r.text


def test_x_user_id_header_cannot_impersonate_a_lead(client):
    """伪造 lead 身份的 X-User-Id 必须无效。"""
    c, w = client
    lead = User(feishu_open_id=f"ou_lead_{uuid.uuid4().hex[:6]}", name="李总", role="admin")
    # 直接落库（不经 fixture，避免动到别的用例数据）
    with c.app.state.session_factory() as s:
        s.add(lead)
        s.commit()
        lead_id = lead.id
    try:
        r = c.get("/api/metrics/team", headers={"X-User-Id": lead_id})
        assert r.status_code == 401, r.text
    finally:
        with c.app.state.session_factory() as s:
            s.execute(text("DELETE FROM users WHERE id = :i"), {"i": lead_id})
            s.commit()


def test_no_credentials_at_all_is_401(client):
    """完全不带凭证 → 401（不是 500）。"""
    c, _ = client
    r = c.get("/api/projects")
    assert r.status_code == 401, r.text


def test_invalid_bearer_token_is_401(client):
    """乱编的 Bearer token → 401。"""
    c, _ = client
    r = c.get("/api/projects", headers={"Authorization": "Bearer totally-made-up"})
    assert r.status_code == 401, r.text


# ---------------------------------------------------------------------------
# 正常路径仍然通
# ---------------------------------------------------------------------------
def test_valid_session_token_still_works(client):
    """真会话凭证照旧能用（收口不能把正路堵死）。"""
    c, w = client
    r = c.get("/api/projects", headers=auth_headers(w["pm"]))
    assert r.status_code == 200, r.text


def test_bearer_and_cookie_both_accepted(client):
    """Bearer 与 Cookie 两种携带方式都认。"""
    c, w = client
    r1 = c.get("/api/auth/me", headers=auth_headers(w["pm"]))
    assert r1.status_code == 200
    assert r1.json()["role"] == "product"
    assert r1.json()["via"] == "session"

    r2 = c.get("/api/auth/me", cookies={"pmtool_session": w["pm"].test_token})
    assert r2.status_code == 200, r2.text


# ---------------------------------------------------------------------------
# 代码里不能再有旁路
# ---------------------------------------------------------------------------
def test_no_x_user_id_literal_in_backend_source():
    """源码里不能再**读** X-User-Id 这个头（防止旁路复活）。

    用 AST 扫：只看真的取了这个头的调用（如 request.headers.get("X-User-Id")）。
    文档字符串里提到「曾经有 X-User-Id」是允许的，那是要说清楚为什么删。
    """
    import ast

    root = os.path.join(os.path.dirname(__file__), "..", "src")
    hits = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dirpath, fn)
            with open(path) as f:
                tree = ast.parse(f.read(), filename=path)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if not isinstance(func, ast.Attribute) or func.attr not in ("get", "__getitem__"):
                    continue
                for arg in node.args[:1]:
                    if isinstance(arg, ast.Constant) and arg.value == "X-User-Id":
                        hits.append(f"{path}:{node.lineno}: {func.attr}('X-User-Id')")
                for kw in node.keywords:
                    if isinstance(kw.value, ast.Constant) and kw.value.value == "X-User-Id":
                        hits.append(f"{path}:{node.lineno}: {func.attr}(... 'X-User-Id')")
    assert not hits, "源码里还有读 X-User-Id 的代码路径：\n" + "\n".join(hits)


def test_no_x_user_id_in_request_header_tables():
    """任何地方都不能把 X-User-Id 写进请求头（前端 / 脚本层面）。

    这条从源头堵住：即使后端忘了校验，前端与脚本也不会再发这个头。
    """
    root = os.path.join(os.path.dirname(__file__), "..")
    targets = []
    for sub in ("frontend/src", "scripts"):
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for dirpath, _dirnames, filenames in os.walk(base):
            if "node_modules" in dirpath or "dist" in dirpath:
                continue
            for fn in filenames:
                if fn.endswith((".js", ".vue", ".py", ".sh")):
                    targets.append(os.path.join(dirpath, fn))

    hits = []
    for path in targets:
        with open(path) as f:
            for lineno, line in enumerate(f, 1):
                code = line.split("#")[0]
                # 排除纯文档行（提到名字但没真的发这个头）
                if "X-User-Id" not in code:
                    continue
                # 真的在构造请求头才算
                if re.search(r"""["']X-User-Id["']\s*:|add_header\(\s*["']X-User-Id""", code):
                    hits.append(f"{path}:{lineno}: {line.strip()}")
    assert not hits, "还有地方在发 X-User-Id 头：\n" + "\n".join(hits)
