"""首次部署默认账号：只初始化四个（admin / sunhuaxiu / zhaoyuchun / xiaoquer），密码都是 admin。

口径（2026-12-24，用户指定）：
- 随工程第一部署初始化、只初始化一次 —— 真实首次部署就是 backend 容器启动时的
  `alembic upgrade head`；所以这里建一个全新空库、跑一遍 upgrade head 再断言，
  不依赖共享测试库（别的用例收尾会整表 `DELETE FROM users`）。
- admin 是管理员（role='admin'）；sunhuaxiu 产品（pm）、zhaoyuchun 测试（qa）、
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
    "admin": "admin",
    "sunhuaxiu": "product",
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


def test_admin_has_default_feishu_open_id(fresh_deploy_engine):
    """首次部署后 admin 默认绑定该飞书 open_id（初始化默认挂管理员，不挂 sunhuaxiu）。"""
    rows = _default_users(fresh_deploy_engine)
    assert rows["admin"].feishu_open_id == "ou_6d68f4dfa2431c75d3322242f2ca81db"
    # 其他三个默认账号不预绑飞书
    for username in ("sunhuaxiu", "zhaoyuchun", "xiaoquer"):
        assert not rows[username].feishu_open_id


def test_migration_does_not_overwrite_existing_binding_or_collide(engine):
    """老库跑迁移：已绑其他 open_id 不覆盖；默认 open_id 被别人占用时不撞唯一约束。"""
    s = make_session_factory(engine)()
    prefix = f"t37_{uuid.uuid4().hex[:8]}"
    try:
        # 测试库的 conftest 已跑过 head 迁移，默认 open_id 已在 admin 名下：
        # 先把默认 open_id 从现有持有者身上清掉（事务结束 rollback，不污染共享测试库），
        # 再模拟「另一个用户占用了这个 open_id」的场景。
        s.execute(text("UPDATE users SET feishu_open_id = NULL WHERE feishu_open_id = :oid"), {"oid": "ou_6d68f4dfa2431c75d3322242f2ca81db"})
        s.flush()
        u1 = User(name="已有绑定", username=f"{prefix}_s1", role="product", feishu_open_id=f"ou_existing_{prefix}")
        u2 = User(name="占用者", username=f"{prefix}_s2", role="product", feishu_open_id="ou_6d68f4dfa2431c75d3322242f2ca81db")
        u3 = User(name="空绑定", username=f"{prefix}_s3", role="product", feishu_open_id=None)
        s.add_all([u1, u2, u3])
        s.flush()

        # 用迁移里的同一个 UPDATE 逻辑（直接执行迁移的 SQL 分支）模拟升级
        import types
        from alembic import command
        from alembic.config import Config
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "m_b8c9",
            os.path.join(ROOT, "alembic", "versions", "b8c9d0e1f2a3_sunhuaxiu_feishu_open_id.py"),
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # 把临时账号之一改名成 sunhuaxiu 前先清掉原有的 sunhuaxiu（测试库内隔离，最后回滚）
        s.execute(text("UPDATE users SET username = :tmp WHERE username = 'sunhuaxiu'"), {"tmp": f"{prefix}_orig"})
        # 1) u3 空绑定 + 默认 open_id 被 u2 占用 → 不写、不抛错
        s.execute(text("UPDATE users SET username = 'sunhuaxiu' WHERE id = :id"), {"id": u3.id})
        s.flush()

        import types
        mod.op = types.SimpleNamespace(get_bind=lambda: s.connection(), execute=lambda *a, **kw: None)
        mod.upgrade()
        s.flush()
        s.refresh(u3)
        assert u3.feishu_open_id is None, "open_id 被别人占用时不强写、不撞唯一约束"

        # 2) 释放占用，再跑迁移 → 空绑定成功写入
        u2.feishu_open_id = f"ou_moved_{prefix}"
        s.flush()
        mod.upgrade()
        s.flush()
        s.refresh(u3)
        assert u3.feishu_open_id == mod.SUNHUAIXIU_OPEN_ID

        # 3) 手动改成别的 open_id 后再跑迁移 → 不覆盖
        u3.feishu_open_id = f"ou_custom_{prefix}"
        s.flush()
        mod.upgrade()
        s.flush()
        s.refresh(u3)
        assert u3.feishu_open_id == f"ou_custom_{prefix}"

        # 4) 原本已绑的 u1 在恢复原名后也不受影响
        u1.feishu_open_id = f"ou_keep_{prefix}"
        s.flush()
        mod.upgrade()
        s.flush()
        s.refresh(u1)
        assert u1.feishu_open_id == f"ou_keep_{prefix}"
    finally:
        s.rollback()
        s.close()


def test_admin_default_open_id_migration_moves_from_sunhuaxiu_and_respects_admin(engine):
    """新迁移 c9d0e1f2a3b4：
    1. 老库升级前默认 open_id 在 sunhuaxiu 名下、admin 为空 → 挪给 admin；
    2. admin 已手工绑了别的 open_id → 不覆盖 admin，也不清 sunhuaxiu；
    3. 默认 open_id 被第三方账号占用 → 不抢占、不撞唯一约束。
    """
    import importlib.util
    import types

    s = make_session_factory(engine)()
    prefix = f"t38_{uuid.uuid4().hex[:8]}"
    oid = "ou_6d68f4dfa2431c75d3322242f2ca81db"
    spec = importlib.util.spec_from_file_location(
        "m_c9d0",
        os.path.join(ROOT, "alembic", "versions", "c9d0e1f2a3b4_admin_feishu_open_id.py"),
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.op = types.SimpleNamespace(
        get_bind=lambda: s.connection(), execute=lambda *a, **kw: None
    )

    try:
        # 1) 模拟 b8c9 跑完后的状态：admin 空、sunhuaxiu 持默认 open_id
        # 兼容共享测试库里前序用例清掉了预置 admin 的情况：不存在就按初始字段补建
        admin_u = s.query(User).filter(User.username == "admin").first()
        if admin_u is None:
            admin_u = User(name="管理员", username="admin", role="admin")
            s.add(admin_u)
            s.flush()
        sun_u = s.query(User).filter(User.username == "sunhuaxiu").first()
        if sun_u is None:
            sun_u = User(name="孙华袖", username="sunhuaxiu", role="product")
            s.add(sun_u)
            s.flush()
        s.execute(text("UPDATE users SET feishu_open_id = NULL WHERE feishu_open_id = :oid"), {"oid": oid})
        s.execute(text("UPDATE users SET feishu_open_id = :oid WHERE id = :id"), {"oid": oid, "id": sun_u.id})
        s.expire_all()
        s.flush()
        mod.upgrade()
        s.flush()
        s.refresh(admin_u)
        s.refresh(sun_u)
        assert admin_u.feishu_open_id == oid
        assert sun_u.feishu_open_id is None

        # 2) admin 已手工绑别的值 → 不覆盖
        s.execute(text("UPDATE users SET feishu_open_id = :o WHERE id = :id"), {"o": f"ou_admin_custom_{prefix}", "id": admin_u.id})
        s.execute(text("UPDATE users SET feishu_open_id = :o WHERE id = :id"), {"o": f"ou_sun_keep_{prefix}", "id": sun_u.id})
        s.expire_all()
        s.flush()
        mod.upgrade()
        s.flush()
        s.refresh(admin_u)
        s.refresh(sun_u)
        assert admin_u.feishu_open_id == f"ou_admin_custom_{prefix}"
        assert sun_u.feishu_open_id == f"ou_sun_keep_{prefix}"

        # 3) 第三方占用默认 open_id，admin 空 → 不强写
        s.execute(text("UPDATE users SET feishu_open_id = NULL WHERE feishu_open_id = :oid"), {"oid": oid})
        s.execute(text("UPDATE users SET feishu_open_id = NULL WHERE id = :id"), {"id": admin_u.id})
        s.expire_all()
        third = User(name="第三方", username=f"{prefix}_third", role="dev", feishu_open_id=oid)
        s.add(third)
        s.flush()
        mod.upgrade()
        s.flush()
        s.refresh(admin_u)
        assert admin_u.feishu_open_id is None
    finally:
        s.rollback()
        s.close()
