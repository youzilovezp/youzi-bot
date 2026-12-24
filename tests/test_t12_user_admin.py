"""T12 人员管理测试：建号、改角色、停用启用、改密码、权限矩阵。

对应阶段 1：users 之前只有只读接口（给下拉框填 id/name/role），
建号只能跑 SQL 脚本，界面完全无法维护人员。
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
from pmtool.services import feishu_auth, passwords as pwd  # noqa: E402


@pytest.fixture
def w(engine):
    """建 lead / pm / dev 三个人，返回 (client, factory, dict)。"""
    factory = make_session_factory(engine)
    session = factory()
    lead = User(name="李总", role="admin", username="lead_t12", password_hash=pwd.hash_password("lead123"))
    pm = User(name="张敏", role="product", username="pm_t12", password_hash=pwd.hash_password("pm123456"))
    dev = User(name="李四", role="dev", username="dev_t12", password_hash=pwd.hash_password("dev123456"))
    session.add_all([lead, pm, dev])
    session.commit()
    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    yield client, factory, {"lead": lead, "pm": pm, "dev": dev}
    for u in (lead, pm, dev):
        session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": u.id})
        session.execute(text("DELETE FROM users WHERE id = :i"), {"i": u.id})
    session.commit()
    session.close()


def auth(client, user):
    """以该用户身份登录（走真实密码链路）。"""
    r = client.post(
        "/api/auth/login",
        json={"username": user.username, "password": {
            "lead_t12": "lead123", "pm_t12": "pm123456", "dev_t12": "dev123456",
        }[user.username]},
    )
    assert r.status_code == 200, r.text
    return r


# ---------------------------------------------------------------------------
# 建号
# ---------------------------------------------------------------------------
def test_lead_can_create_user(w):
    client, _f, users = w
    auth(client, users["lead"])
    r = client.post(
        "/api/admin/users",
        json={
            "name": "王芳",
            "username": "wangfang_t12",
            "password": "qa123456",
            "role": "qa",
            "team": "甲组",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "王芳"
    assert body["role"] == "qa"
    assert body["team"] == "甲组"
    assert body["active"] is True


def test_created_user_can_login_with_password(w):
    """建出来的号能直接用密码登录（这是账号密码方案的闭环）。"""
    client, factory, users = w
    auth(client, users["lead"])
    client.post(
        "/api/admin/users",
        json={"name": "王芳", "username": "wf_t12", "password": "qa123456", "role": "qa"},
    )
    session = factory()
    new_id = session.query(User).filter(User.username == "wf_t12").one().id
    session.close()

    c2 = TestClient(client.app)
    r = c2.post("/api/auth/login", json={"username": "wf_t12", "password": "qa123456"})
    assert r.status_code == 200, r.text
    assert c2.get("/api/auth/me").json()["user_id"] == new_id


def test_create_user_rejects_duplicate_username(w):
    client, _f, users = w
    auth(client, users["lead"])
    r = client.post(
        "/api/admin/users",
        json={"name": "重复", "username": "dev_t12", "password": "xxxxxx", "role": "dev"},
    )
    assert r.status_code == 400
    assert "账号已存在" in r.json()["detail"]


def test_create_user_validates_input(w):
    client, _f, users = w
    auth(client, users["lead"])
    # 密码太短
    r = client.post(
        "/api/admin/users",
        json={"name": "短密码", "username": "short_pw", "password": "123", "role": "dev"},
    )
    assert r.status_code == 400
    assert "至少 6 位" in r.json()["detail"]
    # 角色非法
    r = client.post(
        "/api/admin/users",
        json={"name": "怪角色", "username": "bad_role", "password": "xxxxxx", "role": "boss"},
    )
    assert r.status_code == 422


def test_non_lead_cannot_create_user(w):
    """产品不能建号，否则能建一个 role=admin 的号给自己提权。"""
    client, _f, users = w
    auth(client, users["pm"])
    r = client.post(
        "/api/admin/users",
        json={"name": "自造", "username": "fake_admin", "password": "xxxxxx", "role": "admin"},
    )
    assert r.status_code == 403
    assert "管理员" in r.json()["detail"]


def test_dev_cannot_create_user(w):
    client, _f, users = w
    auth(client, users["dev"])
    r = client.post(
        "/api/admin/users",
        json={"name": "研发建号", "username": "dev_made", "password": "xxxxxx", "role": "dev"},
    )
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 改角色
# ---------------------------------------------------------------------------
def test_lead_can_change_role(w):
    client, _f, users = w
    auth(client, users["lead"])
    r = client.post(f"/api/admin/users/{users['dev'].id}/update", json={"role": "qa"})
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "qa"


def test_cannot_demote_last_active_lead(w):
    """系统至少要留一个 lead，否则没人能管人了。

    测试库里迁移会建一个默认 admin（role=lead），本用例又建了一个 lead，
    所以先把 admin 停用，让本用例的 lead 成为唯一的一个，
    再尝试降级它，这时才应该被拒。
    """
    client, factory, users = w
    session = factory()
    admin = session.query(User).filter(User.username == "admin").one_or_none()
    if admin is not None:
        admin.active = False
        session.commit()
    session.close()

    auth(client, users["lead"])
    r = client.post(f"/api/admin/users/{users['lead'].id}/update", json={"role": "dev"})
    assert r.status_code == 400
    assert "管理员" in r.json()["detail"]


def test_non_lead_cannot_change_role(w):
    client, _f, users = w
    auth(client, users["pm"])
    r = client.post(f"/api/admin/users/{users['dev'].id}/update", json={"role": "admin"})
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 停用 / 启用
# ---------------------------------------------------------------------------
def test_deactivate_user_blocks_login_and_revokes_sessions(w):
    client, _f, users = w
    dev = users["dev"]
    # 研发先登录
    c2 = TestClient(client.app)
    r = c2.post("/api/auth/login", json={"username": "dev_t12", "password": "dev123456"})
    assert r.status_code == 200
    assert c2.get("/api/projects").status_code == 200

    # lead 停用他
    auth(client, users["lead"])
    r = client.post(f"/api/admin/users/{dev.id}/deactivate")
    assert r.status_code == 200, r.text
    assert r.json()["active"] is False

    # 旧会话失效
    assert c2.get("/api/projects").status_code == 401
    # 新登录也不行
    r = c2.post("/api/auth/login", json={"username": "dev_t12", "password": "dev123456"})
    assert r.status_code == 401


def test_activate_user_restores_login(w):
    client, _f, users = w
    dev = users["dev"]
    auth(client, users["lead"])
    client.post(f"/api/admin/users/{dev.id}/deactivate")
    r = client.post(f"/api/admin/users/{dev.id}/activate")
    assert r.status_code == 200
    assert r.json()["active"] is True
    c2 = TestClient(client.app)
    assert c2.post(
        "/api/auth/login", json={"username": "dev_t12", "password": "dev123456"}
    ).status_code == 200


def test_cannot_deactivate_self(w):
    client, _f, users = w
    auth(client, users["lead"])
    r = client.post(f"/api/admin/users/{users['lead'].id}/deactivate")
    assert r.status_code == 400
    assert "不能停用自己" in r.json()["detail"]


def test_non_lead_cannot_deactivate(w):
    client, _f, users = w
    auth(client, users["pm"])
    r = client.post(f"/api/admin/users/{users['dev'].id}/deactivate")
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 改密码
# ---------------------------------------------------------------------------
def test_user_can_change_own_password_with_old_password(w):
    client, _f, users = w
    auth(client, users["dev"])
    r = client.post(
        f"/api/admin/users/{users['dev'].id}/password",
        json={"new_password": "newpass123", "old_password": "dev123456"},
    )
    assert r.status_code == 200, r.text
    # 新密码能登，旧密码不能
    c2 = TestClient(client.app)
    assert c2.post(
        "/api/auth/login", json={"username": "dev_t12", "password": "newpass123"}
    ).status_code == 200
    assert c2.post(
        "/api/auth/login", json={"username": "dev_t12", "password": "dev123456"}
    ).status_code == 401


def test_change_own_password_requires_old_password(w):
    client, _f, users = w
    auth(client, users["dev"])
    r = client.post(
        f"/api/admin/users/{users['dev'].id}/password", json={"new_password": "newpass123"}
    )
    assert r.status_code == 400
    assert "旧密码" in r.json()["detail"]


def test_change_own_password_rejects_wrong_old_password(w):
    client, _f, users = w
    auth(client, users["dev"])
    r = client.post(
        f"/api/admin/users/{users['dev'].id}/password",
        json={"new_password": "newpass123", "old_password": "wrong"},
    )
    assert r.status_code == 400
    assert "旧密码不正确" in r.json()["detail"]


def test_lead_can_reset_others_password(w):
    client, _f, users = w
    auth(client, users["lead"])
    r = client.post(
        f"/api/admin/users/{users['dev'].id}/password", json={"new_password": "reset123456"}
    )
    assert r.status_code == 200, r.text
    c2 = TestClient(client.app)
    assert c2.post(
        "/api/auth/login", json={"username": "dev_t12", "password": "reset123456"}
    ).status_code == 200


def test_password_change_revokes_existing_sessions(w):
    """改密码后旧会话应立即失效（否则密码改了等于没改）。"""
    client, _f, users = w
    c2 = TestClient(client.app)
    c2.post("/api/auth/login", json={"username": "dev_t12", "password": "dev123456"})
    assert c2.get("/api/projects").status_code == 200
    auth(client, users["lead"])
    client.post(
        f"/api/admin/users/{users['dev'].id}/password", json={"new_password": "reset123456"}
    )
    assert c2.get("/api/projects").status_code == 401


def test_non_lead_cannot_reset_others_password(w):
    client, _f, users = w
    auth(client, users["pm"])
    r = client.post(
        f"/api/admin/users/{users['dev'].id}/password", json={"new_password": "hacked123"}
    )
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 列表
# ---------------------------------------------------------------------------
def test_list_users_includes_inactive_for_lead(w):
    client, _f, users = w
    auth(client, users["lead"])
    client.post(f"/api/admin/users/{users['dev'].id}/deactivate")
    r = client.get("/api/admin/users?include_inactive=true")
    assert r.status_code == 200
    names = {u["name"] for u in r.json()}
    assert "李四" in names, "lead 应能看到停用的人"
    # 不带参数则不含停用的
    r2 = client.get("/api/admin/users")
    assert "李四" not in {u["name"] for u in r2.json()}


def test_list_users_requires_login(w):
    client, _f, _users = w
    assert client.get("/api/admin/users").status_code == 401


# ---------------------------------------------------------------------------
# 飞书 open_id 绑定（白名单）：之前只能手工改库，界面与接口都做不到
# ---------------------------------------------------------------------------
def _cleanup_username(factory, username: str) -> None:
    session = factory()
    session.execute(text("DELETE FROM users WHERE username = :u"), {"u": username})
    session.commit()
    session.close()


def test_create_user_with_feishu_open_id(w):
    client, factory, users = w
    auth(client, users["lead"])
    uname = "zl_t12_bind"
    r = client.post(
        "/api/admin/users",
        json={
            "name": "赵六",
            "username": uname,
            "password": "abc123456",
            "role": "dev",
            "feishu_open_id": "  ou_t12_zl_create  ",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["feishu_open_id"] == "ou_t12_zl_create", "入库前去空白"

    # 列表接口也要带出来，人员表才能显示「已绑定 / 未绑定」
    rows = client.get("/api/admin/users?include_inactive=true").json()
    row = next(x for x in rows if x["username"] == uname)
    assert row["feishu_open_id"] == "ou_t12_zl_create"
    _cleanup_username(factory, uname)


def test_update_user_binds_then_clears_feishu_open_id(w):
    client, factory, users = w
    auth(client, users["lead"])
    uid = users["dev"].id

    # 绑定
    r = client.post(f"/api/admin/users/{uid}/update", json={"feishu_open_id": "ou_t12_dev_bind"})
    assert r.status_code == 200, r.text
    assert r.json()["feishu_open_id"] == "ou_t12_dev_bind"

    # 不带该字段 = 不改（不能把已绑的冲掉）
    r = client.post(f"/api/admin/users/{uid}/update", json={"team": "乙组"})
    assert r.status_code == 200, r.text
    assert r.json()["feishu_open_id"] == "ou_t12_dev_bind"
    assert r.json()["team"] == "乙组"

    # 空串 = 解绑
    r = client.post(f"/api/admin/users/{uid}/update", json={"feishu_open_id": ""})
    assert r.status_code == 200, r.text
    assert r.json()["feishu_open_id"] is None


def test_update_feishu_open_id_rejects_duplicate(w):
    client, _f, users = w
    auth(client, users["lead"])
    r = client.post(
        f"/api/admin/users/{users['dev'].id}/update", json={"feishu_open_id": "ou_t12_dup"}
    )
    assert r.status_code == 200, r.text
    # 另一个人想绑同一个 open_id → 400，否则谁先绑谁登录、两个账号撞成一个人
    r = client.post(
        f"/api/admin/users/{users['pm'].id}/update", json={"feishu_open_id": "ou_t12_dup"}
    )
    assert r.status_code == 400
    assert "已被占用" in r.json()["detail"]


def test_non_lead_cannot_bind_feishu_open_id(w):
    client, _f, users = w
    auth(client, users["pm"])
    r = client.post(
        f"/api/admin/users/{users['dev'].id}/update", json={"feishu_open_id": "ou_t12_hack"}
    )
    assert r.status_code == 403
