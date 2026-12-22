"""首次部署默认账号：只初始化四个（admin / sunhuaxiu / zhaoyuchun / xiaoquer），密码都是 admin。

口径（2026-12-24，用户指定）：
- 随工程第一部署初始化、只初始化一次 —— 真实首次部署就是 backend 容器启动时的
  `alembic upgrade head`；所以这里建一个全新空库、跑一遍 upgrade head 再断言，
  不依赖共享测试库（别的用例收尾会整表 `DELETE FROM users`）。
- admin 是管理员（role='lead'）；sunhuaxiu 产品（pm）、zhaoyuchun 测试（qa）、
  xiaoquer 研发（dev）都不是管理员（is_admin=false，permissions.is_admin=False）。
"""

from __future__ import annotations

import os
import sys
import uuid

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"
os.environ["FEISHU_MOCK"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_engine, make_session_factory  # noqa: E402
from pmtool.models import User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402
from pmtool.services import passwords as pwd  # noqa: E402
from pmtool.services import permissions as perm  # noqa: E402
from conftest import default_test_dsn  # noqa: E402

EXPECTED = {
    "admin": "lead",
    "sunhuaxiu": "pm",
    "zhaoyuchun": "qa",
    "xiaoquer": "dev",
}


@pytest.fixture()
def fresh_deploy_engine():
    """全新空库 + alembic upgrade head = 工程第一次部署。"""
    base = make_url(default_test_dsn())
    name = f"pmtool_test_firstdeploy_{uuid.uuid4().hex[:8]}"

    admin_eng = create_engine(
        base.set(database="postgres"), future=True, isolation_level="AUTOCOMMIT"
    )
    with admin_eng.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin_eng.dispose()
    dsn = base.set(database=name).render_as_string(hide_password=False)

    old = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = dsn
    eng = None
    try:
        cfg = Config(os.path.join(ROOT, "alembic.ini"))
        cfg.set_main_option("script_location", os.path.join(ROOT, "alembic"))
        command.upgrade(cfg, "head")
        eng = make_engine(dsn)
        yield eng
    finally:
        if eng is not None:
            eng.dispose()
        if old is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old
        admin_eng = create_engine(
            base.set(database="postgres"), future=True, isolation_level="AUTOCOMMIT"
        )
        with admin_eng.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_eng.dispose()


def _default_users(engine) -> dict[str, User]:
    s = make_session_factory(engine)()
    try:
        rows = s.query(User).filter(User.username.in_(tuple(EXPECTED))).all()
        return {u.username: u for u in rows}
    finally:
        s.close()


def test_default_accounts_seeded_with_roles(fresh_deploy_engine):
    rows = _default_users(fresh_deploy_engine)
    assert set(rows) == set(EXPECTED), "首次部署应初始化这四个账号，一个不多一个不少"
    for username, role in EXPECTED.items():
        u = rows[username]
        assert u.role == role, f"{username} 的角色应是 {role}"
        assert u.active is True
        assert pwd.verify_password("admin", u.password_hash), f"{username} 的密码应是 admin"

    # admin 是管理员；其余三人不是
    assert perm.is_admin(rows["admin"]) is True
    for username in ("sunhuaxiu", "zhaoyuchun", "xiaoquer"):
        assert rows[username].is_admin is False
        assert perm.is_admin(rows[username]) is False


def test_only_four_accounts_on_first_deploy(fresh_deploy_engine):
    """第一部署只有这四个账号（开发/测试种子里的账号不该被建进新库）。"""
    s = make_session_factory(fresh_deploy_engine)()
    try:
        usernames = {
            u.username for u in s.query(User).filter(User.username.isnot(None))
        }
    finally:
        s.close()
    assert usernames == set(EXPECTED)


def test_default_accounts_can_login_and_admin_flag(fresh_deploy_engine):
    factory = make_session_factory(fresh_deploy_engine)
    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    for username, role in EXPECTED.items():
        client = TestClient(app)
        r = client.post(
            "/api/auth/login", json={"username": username, "password": "admin"}
        )
        assert r.status_code == 200, f"{username} 应该能用 admin 登录: {r.text}"
        me = client.get("/api/auth/me").json()
        assert me["role"] == role
        assert me["is_admin"] is (username == "admin")
