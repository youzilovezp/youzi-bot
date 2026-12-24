"""T3 登录会话测试：session token / Cookie / 登出 / 过期 / mock 登录 / 回调跳转。"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone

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


def _login(client, open_id: str):
    """走完整 mock 登录流程：拿一次性 code → 回调。返回回调响应。"""
    from urllib.parse import parse_qs, urlparse

    st = client.get("/api/auth/feishu/login", params={"as_user": open_id}).json()
    code = parse_qs(urlparse(st["authorize_url"]).query)["code"][0]
    return client.get(
        "/api/auth/feishu/callback", params={"code": code, "state": st["state"]}
    )


# ---------------------------------------------------------------------------
# 登录会话（审计员指出：登录必须签发本系统自己的 session）
# ---------------------------------------------------------------------------
def test_login_issues_session_token_and_cookie(engine):
    """登录成功必须签发 session token（并写 Cookie），不是只返回用户 JSON。"""
    from pmtool.services import sessions as sessions_svc

    factory = make_session_factory(engine)
    session = factory()
    user = User(feishu_open_id="ou_session_user", name="会话用户", role="dev")
    session.add(user)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)

    # 1) 走 mock 登录：拿一次性 code → 回调
    cb = _login(client, "ou_session_user")
    assert cb.status_code == 200, cb.text
    body = cb.json()
    assert body.get("token"), "登录必须返回会话 token"
    assert body.get("expires_at")
    # Cookie 也要设上
    assert sessions_svc.COOKIE_NAME in client.cookies

    # 3) 用 token 访问受保护端点（不带 X-User-Id）
    r = client.get("/api/projects", headers={"Authorization": f"Bearer {body['token']}"})
    assert r.status_code == 200, r.text

    # 4) 清理
    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


def test_session_cookie_works_without_headers(engine):
    """Cookie 方式也能鉴权（浏览器场景）。"""
    factory = make_session_factory(engine)
    session = factory()
    user = User(feishu_open_id="ou_cookie_user", name="Cookie 用户", role="product")
    session.add(user)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    cb = _login(client, "ou_cookie_user")
    assert cb.status_code == 200
    # 不再传任何 header，靠 cookie
    r = client.get("/api/projects")
    assert r.status_code == 200, r.text

    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


def test_logout_revokes_session(engine):
    """登出后 token 立即失效。"""
    factory = make_session_factory(engine)
    session = factory()
    user = User(feishu_open_id="ou_logout_user", name="登出用户", role="dev")
    session.add(user)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    token = _login(client, "ou_logout_user").json()["token"]

    assert client.get("/api/projects", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert client.get("/api/projects", headers={"Authorization": f"Bearer {token}"}).status_code == 401

    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


def test_expired_session_rejected(engine):
    """过期会话被拒。"""
    from datetime import timedelta

    from pmtool.models import UserSession

    factory = make_session_factory(engine)
    session = factory()
    user = User(feishu_open_id="ou_expired_user", name="过期用户", role="dev")
    session.add(user)
    session.flush()
    row = UserSession(
        token="expired-token-abc",
        user_id=user.id,
        expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )
    session.add(row)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    r = client.get("/api/projects", headers={"Authorization": "Bearer expired-token-abc"})
    assert r.status_code == 401

    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


# ---------------------------------------------------------------------------
# 浏览器登录流程（审计员指出：mock 固定 code 导致按指南登录 403）
# ---------------------------------------------------------------------------
def test_mock_login_with_as_user_logs_in_whitelisted_user(engine):
    """mock 模式 `?as_user=<open_id>` 能真正登录（按试运行指南建的 ou_me_pm）。"""
    factory = make_session_factory(engine)
    session = factory()
    user = User(feishu_open_id="ou_me_pm", name="张敏", role="product")
    session.add(user)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)

    st = client.get("/api/auth/feishu/login", params={"as_user": "ou_me_pm"}).json()
    assert "code=" in st["authorize_url"], st["authorize_url"]

    cb = _login(client, "ou_me_pm")
    assert cb.status_code == 200, cb.text
    assert cb.json()["name"] == "张敏"

    session.execute(text("DELETE FROM user_sessions WHERE id IN (SELECT id FROM user_sessions WHERE user_id = :i)"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


def test_mock_login_without_as_user_lands_on_admin(engine):
    """不带 as_user 时落到迁移预置的 admin（而不是发一个对不上白名单的固定 code）。

    早先的期望是「403，语义正确」—— 那其实把 bug 当成了契约：
    mock 固定发 open_id='mock-open-id'，只有靠 seed 脚本改写 admin 的
    open_id 才能对上号，一重建库就复发（本仓库反复出现过）。
    现在身份由库解析（按 users.id 落位），不带 as_user 也能登进去。
    """
    factory = make_session_factory(engine)
    app = create_app(session_factory=factory)
    client = TestClient(app)

    # 库里要有 username='admin' 的账号 —— 那就是 resolver 落的默认身份。
    # 别的测试可能删过它，所以这里保证它存在。
    session = factory()
    if session.query(User).filter(User.username == "admin").one_or_none() is None:
        session.add(User(name="管理员", role="admin", username="admin"))
        session.commit()
    session.close()

    st = client.get("/api/auth/feishu/login").json()
    from urllib.parse import parse_qs, urlparse

    code = parse_qs(urlparse(st["authorize_url"]).query)["code"][0]
    cb = client.get("/api/auth/feishu/callback", params={"code": code, "state": st["state"]})
    assert cb.status_code == 200, cb.text
    assert cb.json()["name"] == "管理员"


def test_redirect_uri_is_absolute(engine):
    """重定向 URL 必须是绝对地址（docs/09：须先在飞书后台登记）。"""
    factory = make_session_factory(engine)
    app = create_app(
        session_factory=factory, backend=feishu_auth.MockAuthBackend()
    )
    client = TestClient(app, base_url="http://localhost:18000")
    st = client.get("/api/auth/feishu/login").json()
    assert st["redirect_uri"].startswith("http://"), st["redirect_uri"]
    assert st["redirect_uri"].endswith("/api/auth/feishu/callback")


def test_redirect_uri_env_override(monkeypatch, engine):
    """FEISHU_REDIRECT_URI 可覆盖（飞书后台登记的那个地址）。"""
    monkeypatch.setenv("FEISHU_REDIRECT_URI", "https://pm.example.com/api/auth/feishu/callback")
    factory = make_session_factory(engine)
    app = create_app(
        session_factory=factory, backend=feishu_auth.MockAuthBackend()
    )
    client = TestClient(app)
    st = client.get("/api/auth/feishu/login").json()
    assert st["redirect_uri"] == "https://pm.example.com/api/auth/feishu/callback"


def test_browser_callback_redirects_to_spa(engine):
    """浏览器（Accept: text/html）走 302 回前端，cookie 已种。"""
    factory = make_session_factory(engine)
    session = factory()
    user = User(feishu_open_id="ou_browser_user", name="浏览器用户", role="dev")
    session.add(user)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    from urllib.parse import parse_qs, urlparse

    st = client.get("/api/auth/feishu/login", params={"as_user": "ou_browser_user"}).json()
    code = parse_qs(urlparse(st["authorize_url"]).query)["code"][0]
    r = client.get(
        "/api/auth/feishu/callback",
        params={"code": code, "state": st["state"]},
        headers={"Accept": "text/html,application/xhtml+xml"},
        follow_redirects=False,
    )
    assert r.status_code == 302, r.status_code
    assert r.headers["location"].startswith("/settings")
    from pmtool.services import sessions as sessions_svc

    assert sessions_svc.COOKIE_NAME in r.cookies

    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


def test_auth_me_reports_session_user(engine):
    """/api/auth/me 用 cookie 会话返回当前登录人（前端靠它显示登录态）。"""
    factory = make_session_factory(engine)
    session = factory()
    user = User(feishu_open_id="ou_me_user", name="我", role="qa")
    session.add(user)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    _login(client, "ou_me_user")
    me = client.get("/api/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["name"] == "我"
    assert me.json()["via"] == "session"

    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()

