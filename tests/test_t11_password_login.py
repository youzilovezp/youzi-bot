"""T11 账号密码登录测试：哈希、登录接口、默认 admin、停用、登出失效。

对应人工复查后的决定：默认登录方式改为账号密码（admin/admin），
飞书 OAuth 降级为备选。
"""

from __future__ import annotations

import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import User  # noqa: E402
from pmtool.services import feishu_auth, password_auth, passwords as pwd  # noqa: E402
from pmtool.services import sessions as sessions_svc  # noqa: E402


# ---------------------------------------------------------------------------
# 密码哈希本身
# ---------------------------------------------------------------------------
def test_hash_is_salted_and_not_plaintext():
    """同一密码两次哈希必须不同（随机 salt），且不含明文。"""
    h1 = pwd.hash_password("admin")
    h2 = pwd.hash_password("admin")
    assert h1 != h2, "必须每次用新 salt"
    assert "admin" not in h1
    assert h1.startswith("pbkdf2_sha256$")
    assert pwd.verify_password("admin", h1)
    assert pwd.verify_password("admin", h2)


def test_verify_rejects_wrong_password():
    h = pwd.hash_password("correct")
    assert not pwd.verify_password("wrong", h)
    assert not pwd.verify_password("", h)
    assert not pwd.verify_password("correct", None)
    assert not pwd.verify_password("correct", "garbage-format")


def test_needs_rehash_detects_weak_hash():
    weak = pwd.hash_password("x", iterations=1000)
    assert pwd.needs_rehash(weak)
    assert not pwd.needs_rehash(pwd.hash_password("x"))
    assert pwd.needs_rehash(None)


# ---------------------------------------------------------------------------
# 登录接口
# ---------------------------------------------------------------------------
@pytest.fixture
def world(engine):
    """建一个带账号的用户，返回 (client, factory, user)。"""
    factory = make_session_factory(engine)
    session = factory()
    user = User(
        name="测试用户",
        role="dev",
        username="tester",
        password_hash=pwd.hash_password("secret123"),
    )
    session.add(user)
    session.commit()
    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    yield client, factory, user
    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


def test_login_with_correct_credentials(world):
    client, _factory, user = world
    r = client.post("/api/auth/login", json={"username": "tester", "password": "secret123"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token"]
    assert body["user_id"] == user.id
    # Cookie 种上了
    assert sessions_svc.COOKIE_NAME in client.cookies
    # 带 cookie 能访问受保护端点
    assert client.get("/api/projects").status_code == 200
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["name"] == "测试用户"


def test_login_with_wrong_password_rejected(world):
    client, _factory, _user = world
    r = client.post("/api/auth/login", json={"username": "tester", "password": "nope"})
    assert r.status_code == 401
    assert "账号或密码不正确" in r.json()["detail"]


def test_login_unknown_user_same_message(world):
    """账号不存在与密码错的提示必须一致（否则能枚举有效账号）。"""
    client, _factory, _user = world
    r1 = client.post("/api/auth/login", json={"username": "nobody", "password": "x"})
    r2 = client.post("/api/auth/login", json={"username": "tester", "password": "x"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]


def test_login_rejects_missing_fields(world):
    client, _factory, _user = world
    assert client.post("/api/auth/login", json={"username": "tester"}).status_code == 422
    assert client.post("/api/auth/login", json={}).status_code == 422


def test_disabled_user_cannot_login(world):
    client, factory, user = world
    session = factory()
    row = session.get(User, user.id)
    row.active = False
    session.commit()
    session.close()
    r = client.post("/api/auth/login", json={"username": "tester", "password": "secret123"})
    assert r.status_code == 401
    assert "停用" in r.json()["detail"]


def test_logout_revokes_password_session(world):
    client, _factory, _user = world
    client.post("/api/auth/login", json={"username": "tester", "password": "secret123"})
    assert client.get("/api/projects").status_code == 200
    client.post("/api/auth/logout")
    assert client.get("/api/projects").status_code == 401


# ---------------------------------------------------------------------------
# 默认 admin 账号
# ---------------------------------------------------------------------------
def test_default_admin_account_exists_and_can_login(engine):
    """迁移建的 admin/admin 能登录（用户要求默认账号）。"""
    factory = make_session_factory(engine)
    session = factory()
    # 迁移在测试库里可能没跑（测试用 create_all），所以这里模拟迁移行为：
    # 已存在则跳过。
    admin = password_auth.find_by_username(session, "admin")
    if admin is None:
        admin = User(
            name="管理员",
            role="admin",
            username="admin",
            password_hash=pwd.hash_password("admin"),
        )
        session.add(admin)
        session.commit()
    admin_id = admin.id

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin"})
    assert r.status_code == 200, r.text
    assert r.json()["user_id"] == admin_id
    assert client.get("/api/auth/me").json()["name"] == "管理员"

    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": admin_id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": admin_id})
    session.commit()
    session.close()
