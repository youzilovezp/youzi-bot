"""飞书 OAuth 提为默认登录方式后的后端行为测试。

覆盖三件事：
1. `/api/auth/mode` 要告诉前端「飞书登录能不能用」（凭据没配不能说能用）；
2. OAuth 回调后的 302 要落回**前端 origin**，不是 API origin
   （开发模式前端 5173、API 18000，相对路径会把用户甩到 API 上）；
3. 登录后回原页（`?redirect=`）不因为登录方式变了而失效。
"""

from __future__ import annotations

import os
import sys
import uuid
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"

from pmtool.api.app import _login_success_target, create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import User  # noqa: E402


@pytest.fixture()
def client(engine):
    """起一个 app，模式相关环境变量由各测试自己设。"""
    factory = make_session_factory(engine)
    app = create_app(session_factory=factory)
    return TestClient(app)


def _make_user(engine, name="张敏", role="pm"):
    factory = make_session_factory(engine)
    session = factory()
    u = User(feishu_open_id=f"ou_{uuid.uuid4().hex[:8]}", name=name, role=role)
    session.add(u)
    session.flush()
    open_id = u.feishu_open_id
    session.commit()
    session.close()
    return open_id


# ---------------------------------------------------------------------------
# 1. /api/auth/mode
# ---------------------------------------------------------------------------


def test_auth_mode_reports_feishu_ready_in_mock(client, monkeypatch):
    """mock 模式下飞书登录能走（本地拿假 code 换身份），算就绪。"""
    monkeypatch.setenv("FEISHU_MOCK", "1")
    r = client.get("/api/auth/mode")
    assert r.status_code == 200
    body = r.json()
    assert body["mock"] is True
    assert body["feishu_ready"] is True


def test_auth_mode_not_ready_without_credentials(client, monkeypatch):
    """凭据没配、又不是 mock：不能假装飞书登录能用。

    否则用户点了「用飞书登录」只会被 400 挡回来，白跑一趟。
    """
    monkeypatch.setenv("FEISHU_MOCK", "0")
    monkeypatch.delenv("FEISHU_APP_ID", raising=False)
    monkeypatch.delenv("FEISHU_APP_SECRET", raising=False)
    body = client.get("/api/auth/mode").json()
    assert body["mock"] is False
    assert body["feishu_ready"] is False


def test_auth_mode_ready_with_credentials(client, monkeypatch):
    """凭据齐了就算就绪。"""
    monkeypatch.setenv("FEISHU_MOCK", "0")
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.setenv("FEISHU_APP_SECRET", "secret")
    body = client.get("/api/auth/mode").json()
    assert body["feishu_ready"] is True


def test_auth_mode_partial_credentials_not_ready(client, monkeypatch):
    """只配一半不算就绪（换 token 必然失败）。"""
    monkeypatch.setenv("FEISHU_MOCK", "0")
    monkeypatch.setenv("FEISHU_APP_ID", "cli_test")
    monkeypatch.delenv("FEISHU_APP_SECRET", raising=False)
    body = client.get("/api/auth/mode").json()
    assert body["feishu_ready"] is False


# ---------------------------------------------------------------------------
# 2. 登录后 302 的落点
# ---------------------------------------------------------------------------


class _FakeRequest:
    """只带 headers 的最小请求对象。

    _login_success_target 只读 request.headers，所以够用；
    类型标注成 Any 避免 Pyright 拿它跟 starlette.Request 硬比。
    """

    def __init__(self, headers: dict[str, str]):
        self.headers = headers


def _request(headers: dict[str, str]):
    return cast(Any, _FakeRequest(headers))


def test_login_target_uses_frontend_base_url(monkeypatch):
    """显式配了 FRONTEND_BASE_URL：相对路径要拼上它。"""
    monkeypatch.setenv("FRONTEND_BASE_URL", "http://127.0.0.1:5173")
    monkeypatch.setenv("LOGIN_SUCCESS_REDIRECT", "/settings?login=ok")
    target = _login_success_target(_request({}))
    assert target == "http://127.0.0.1:5173/settings?login=ok"


def test_login_target_absolute_redirect_used_as_is(monkeypatch):
    """配了绝对地址就直接用，不拼。"""
    monkeypatch.setenv("FRONTEND_BASE_URL", "http://127.0.0.1:5173")
    monkeypatch.setenv("LOGIN_SUCCESS_REDIRECT", "http://other.example/x")
    target = _login_success_target(_request({}))
    assert target == "http://other.example/x"


def test_login_target_falls_back_to_referer(monkeypatch):
    """没配 FRONTEND_BASE_URL 时，从 Referer 推断前端 origin。

    开发模式回调落在 API（18000），但浏览器是从前端页面（5173）跳过来的，
    Referer 指向 5173 —— 那才是用户该回到的地方。
    """
    monkeypatch.delenv("FRONTEND_BASE_URL", raising=False)
    monkeypatch.setenv("LOGIN_SUCCESS_REDIRECT", "/settings?login=ok")
    req = _request({"referer": "http://127.0.0.1:5173/login?redirect=/projects"})
    target = _login_success_target(req)
    assert target == "http://127.0.0.1:5173/settings?login=ok"


def test_login_target_relative_when_no_frontend_origin(monkeypatch):
    """拿不到前端 origin（生产同源部署）时，相对路径就是对的。"""
    monkeypatch.delenv("FRONTEND_BASE_URL", raising=False)
    monkeypatch.setenv("LOGIN_SUCCESS_REDIRECT", "/settings?login=ok")
    target = _login_success_target(_request({}))
    assert target == "/settings?login=ok"


def test_login_target_ignores_malicious_referer(monkeypatch):
    """Referer 是浏览器给的，但别把 javascript: 之类拼进重定向。"""
    monkeypatch.delenv("FRONTEND_BASE_URL", raising=False)
    monkeypatch.setenv("LOGIN_SUCCESS_REDIRECT", "/settings?login=ok")
    req = _request({"referer": "javascript:alert(1)"})
    target = _login_success_target(req)
    assert target == "/settings?login=ok"


# ---------------------------------------------------------------------------
# 3. 端到端：OAuth 登录后种上会话
# ---------------------------------------------------------------------------


def test_oauth_login_issues_session(client, engine, monkeypatch):
    """走完整 mock OAuth 流程：拿到会话 Cookie，能调 /api/auth/me。"""
    monkeypatch.setenv("FEISHU_MOCK", "1")
    open_id = _make_user(engine, name="孙华袖", role="pm")

    from urllib.parse import parse_qs, urlparse

    st = client.get("/api/auth/feishu/login", params={"as_user": open_id}).json()
    code = parse_qs(urlparse(st["authorize_url"]).query)["code"][0]
    r = client.get(
        "/api/auth/feishu/callback",
        params={"code": code, "state": st["state"]},
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert "pmtool_session" in r.cookies

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["name"] == "孙华袖"
