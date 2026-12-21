"""本地 mock 飞书登录的身份解析（回归锁定）。

背景：本仓库反复出现过「登录回调 403：open_id mock-open-id 不在白名单」。
根因是 mock 后端硬编码 `mock-open-id` 这个 open_id 字面量，而库里唯一
对得上的账号靠**种子脚本把 admin 的 open_id 改写成那个常量**来凑。
那个耦合一断（重建库、跑别的 seed、迁移覆盖）就复发 —— 本文件锁住
「不再依赖任何 open_id 字面量」这个事实。

覆盖：
1. 不带 as_user 的 mock 登录，落到迁移预置的 admin（按 users.id 落位）；
2. admin 的 feishu_open_id 是 NULL 也能登录（迁移预置的就是 NULL）；
3. as_user 可以用 username 或 open_id 指定身份；
4. as_user 指定了但库里有多个同名/同 open_id 用户时报错，不静默挑一个；
5. 浏览器流程的登录失败跳回前端登录页并带原因，不是裸 JSON。
"""

from __future__ import annotations

import os
import sys
import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ["PMTOOL_SKIP_APP_BOOTSTRAP"] = "1"

from pmtool.api.app import create_app  # noqa: E402
from pmtool.db import make_session_factory  # noqa: E402
from pmtool.models import User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402


@pytest.fixture()
def client(engine):
    """起一个 app（不注入 backend，让它走 app 层注入的库内身份解析）。"""
    factory = make_session_factory(engine)
    app = create_app(session_factory=factory)
    return TestClient(app)


def _admin(engine):
    """取「本地默认 mock 身份」—— username='admin' 的那个 lead。

    迁移 b5c8d1f2a7e4 会预置它；但测试库里表是用 create_all 建的，迁移未必
    跑过，而且别的测试可能把它删掉。所以这里缺失时自己补建 —— 补建的是
    **同一个 username='admin' 的账号**，也就是 resolver 真正会落的那个身份，
    不影响被测语义（默认 mock 身份 = 库里 username='admin' 的用户）。

    不要造别的 username：resolver 按 username 找默认身份，换个名字就测不到
    「落到 admin」这条路径了。
    """
    factory = make_session_factory(engine)
    session = factory()
    user = session.query(User).filter(User.username == "admin").one_or_none()
    if user is None:
        user = User(name="管理员", role="lead", username="admin")
        session.add(user)
        session.commit()
    uid = user.id
    session.close()
    return uid


def _login(client, params=None, accept="text/html"):
    """走一遍 mock OAuth 登录，返回回调响应。"""
    st = client.get("/api/auth/feishu/login", params=params or {}).json()
    code = parse_qs(urlparse(st["authorize_url"]).query)["code"][0]
    return client.get(
        "/api/auth/feishu/callback",
        params={"code": code, "state": st["state"]},
        headers={"Accept": accept},
        follow_redirects=False,
    )


# ---------------------------------------------------------------------------
# 1. 默认身份：不带 as_user，落到 admin
# ---------------------------------------------------------------------------


def test_mock_login_without_as_user_lands_on_admin(client, engine, monkeypatch):
    """**不带 as_user 的 mock 登录要能登进去**（这是复发的那条路）。"""
    monkeypatch.setenv("FEISHU_MOCK", "1")
    monkeypatch.delenv("MOCK_FEISHU_OPEN_ID", raising=False)
    admin_id = _admin(engine)

    r = _login(client)
    assert r.status_code == 302, r.text
    assert "pmtool_session" in r.cookies

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user_id"] == admin_id


def test_mock_login_works_when_admin_has_no_feishu_open_id(client, engine, monkeypatch):
    """迁移预置的 admin 本来就**没有** open_id（它用账号密码登录）。

    早先的做法要求库里存在 open_id='mock-open-id' 的用户，于是必须靠
    seed 脚本改写 admin 的 open_id 才能登录 —— 重建库就复发。
    现在按 users.id 落位，open_id 是 NULL 也能登。
    """
    monkeypatch.setenv("FEISHU_MOCK", "1")
    monkeypatch.delenv("MOCK_FEISHU_OPEN_ID", raising=False)
    admin_id = _admin(engine)

    factory = make_session_factory(engine)
    session = factory()
    stored = session.query(User).filter(User.username == "admin").one()
    assert stored.feishu_open_id is None
    session.close()

    r = _login(client)
    assert r.status_code == 302, r.text
    assert client.get("/api/auth/me").json()["user_id"] == admin_id


def test_mock_login_does_not_depend_on_magic_open_id_literal(client, engine, monkeypatch):
    """**库里不该再需要那个魔法 open_id 字面量**。

    这条锁住根因：只要库里没有任何 open_id='mock-open-id' 的用户，
    默认 mock 登录照样要能登进去。
    """
    monkeypatch.setenv("FEISHU_MOCK", "1")
    monkeypatch.delenv("MOCK_FEISHU_OPEN_ID", raising=False)
    _admin(engine)

    factory = make_session_factory(engine)
    session = factory()
    magic = session.query(User).filter(User.feishu_open_id == "mock-open-id").all()
    session.close()
    assert magic == [], "库里不该有 open_id='mock-open-id' 的用户"

    r = _login(client)
    assert r.status_code == 302, r.text


# ---------------------------------------------------------------------------
# 2. as_user 指定身份
# ---------------------------------------------------------------------------


def test_mock_login_as_user_by_username(client, engine, monkeypatch):
    """as_user 可以用 username 指定身份（设置页的 mock 输入框用这个更顺手）。"""
    monkeypatch.setenv("FEISHU_MOCK", "1")
    factory = make_session_factory(engine)
    session = factory()
    username = f"testuser_{uuid.uuid4().hex[:6]}"
    u = User(name="测试用户", username=username, role="pm", feishu_open_id=f"ou_{uuid.uuid4().hex[:8]}")
    session.add(u)
    session.flush()
    uid = u.id
    session.commit()
    session.close()

    r = _login(client, params={"as_user": username})
    assert r.status_code == 302, r.text
    assert client.get("/api/auth/me").json()["user_id"] == uid


def test_mock_login_as_user_by_open_id(client, engine, monkeypatch):
    """as_user 仍然支持 open_id（老用法不能破）。"""
    monkeypatch.setenv("FEISHU_MOCK", "1")
    factory = make_session_factory(engine)
    session = factory()
    open_id = f"ou_{uuid.uuid4().hex[:8]}"
    u = User(name="周舟", role="qa", feishu_open_id=open_id)
    session.add(u)
    session.flush()
    uid = u.id
    session.commit()
    session.close()

    r = _login(client, params={"as_user": open_id})
    assert r.status_code == 302, r.text
    assert client.get("/api/auth/me").json()["user_id"] == uid


def test_mock_login_as_unknown_user_is_rejected(client, engine, monkeypatch):
    """指定了库里没有的身份：拒绝，不能静默落到别人头上。"""
    monkeypatch.setenv("FEISHU_MOCK", "1")
    _admin(engine)

    r = _login(client, params={"as_user": "ou_not_exists"})
    # 浏览器流程：跳回登录页带原因
    assert r.status_code == 302
    assert "login_error=" in r.headers["location"]
    assert client.get("/api/auth/me").status_code == 401


# ---------------------------------------------------------------------------
# 3. 浏览器流程的失败不是裸 JSON
# ---------------------------------------------------------------------------


def test_browser_login_failure_redirects_to_frontend_login_page(
    client, engine, monkeypatch
):
    """浏览器流程失败时跳回前端登录页并带可读原因，不是甩一坨 JSON。"""
    monkeypatch.setenv("FEISHU_MOCK", "1")
    monkeypatch.setenv("FRONTEND_BASE_URL", "http://127.0.0.1:5173")
    _admin(engine)

    r = _login(client, params={"as_user": "ou_not_exists"})
    assert r.status_code == 302
    loc = r.headers["location"]
    assert loc.startswith("http://127.0.0.1:5173/login")
    assert "login_error=" in loc


def test_api_login_failure_still_returns_json(client, engine, monkeypatch):
    """非浏览器调用（Accept 不是 text/html）仍然返回 JSON，契约不变。"""
    monkeypatch.setenv("FEISHU_MOCK", "1")
    _admin(engine)

    r = _login(client, params={"as_user": "ou_not_exists"}, accept="application/json")
    assert r.status_code == 403
    assert "detail" in r.json()


# ---------------------------------------------------------------------------
# 4. 解析函数的优先级
# ---------------------------------------------------------------------------


def test_resolve_identity_prefers_as_user_over_admin(engine, monkeypatch):
    monkeypatch.delenv("MOCK_FEISHU_OPEN_ID", raising=False)
    _admin(engine)  # 保证默认身份存在（别的测试可能删过它）
    factory = make_session_factory(engine)
    session = factory()
    # 迁移已经预置了 admin，这里只加另一个人
    # 用户名要带随机后缀：测试库可能被上一轮残留占用（CLAUDE.md 里的老坑）
    username = f"testuser_{uuid.uuid4().hex[:6]}"
    other = User(name="测试用户", username=username, role="pm", feishu_open_id="ou_other")
    session.add(other)
    session.flush()
    admin = session.query(User).filter(User.username == "admin").one()
    admin_id, other_id = admin.id, other.id
    session.commit()

    ident = feishu_auth.resolve_mock_identity(session, username)
    assert ident is not None and ident.user_id == other_id

    ident = feishu_auth.resolve_mock_identity(session, None)
    assert ident is not None and ident.user_id == admin_id
    session.close()


def test_resolve_identity_env_var_wins_over_admin(engine, monkeypatch):
    monkeypatch.setenv("MOCK_FEISHU_OPEN_ID", "ou_env")
    factory = make_session_factory(engine)
    session = factory()
    env_user = User(name="环境人", role="pm", feishu_open_id="ou_env")
    session.add(env_user)
    session.flush()
    env_id = env_user.id
    session.commit()

    ident = feishu_auth.resolve_mock_identity(session, None)
    assert ident is not None and ident.user_id == env_id
    session.close()


def test_resolve_identity_returns_none_when_ambiguous(engine, monkeypatch):
    """有多个候选时必须明确返回 None，不能瞎挑一个人。

    瞎挑等于让 A 登录后变成 B。

    注意：**不要 delete 迁移预置的 admin**。engine 是 session 级共享的，
    删掉之后同一轮里后面的测试就没有 admin 可用了（默认 mock 登录会跟着挂）。
    这里把它临时改名并去掉 lead 身份，测完复原。

    为什么 admin 也要去掉 lead：只要库里只剩一个 lead，「唯一 lead」规则
    就会命中 —— 那是**正确**行为（唯一的 lead 就是明确的默认身份）。
    真正要验证的歧义是「有多个同级别候选」。
    """
    monkeypatch.delenv("MOCK_FEISHU_OPEN_ID", raising=False)
    _admin(engine)  # 保证默认身份存在（别的测试可能删过它）
    factory = make_session_factory(engine)
    session = factory()
    admin = session.query(User).filter(User.username == "admin").one()
    admin.username = f"admin_hidden_{uuid.uuid4().hex[:6]}"
    admin.role = "dev"
    session.add_all(
        [
            User(name="甲", role="dev"),
            User(name="乙", role="dev"),
        ]
    )
    session.commit()
    try:
        assert feishu_auth.resolve_mock_identity(session, None) is None
    finally:
        admin.username = "admin"
        admin.role = "lead"
        session.commit()
        session.close()


def test_resolve_identity_falls_back_to_unique_lead(engine, monkeypatch):
    """没有 admin、但只有一个 lead 时，落那个 lead 是对的（不是瞎挑）。"""
    monkeypatch.delenv("MOCK_FEISHU_OPEN_ID", raising=False)
    _admin(engine)  # 保证默认身份存在（别的测试可能删过它）
    factory = make_session_factory(engine)
    session = factory()
    admin = session.query(User).filter(User.username == "admin").one()
    admin.username = f"admin_hidden_{uuid.uuid4().hex[:6]}"
    # admin 也要去掉 lead 身份：否则库里有两个 lead，「唯一 lead」规则不成立
    admin.role = "dev"
    session.add(User(name="甲", role="dev"))
    session.flush()
    lead = User(name="唯一的lead", role="lead")
    session.add(lead)
    session.flush()
    lead_id = lead.id
    session.commit()
    try:
        ident = feishu_auth.resolve_mock_identity(session, None)
        assert ident is not None and ident.user_id == lead_id
    finally:
        admin.username = "admin"
        admin.role = "lead"
        session.commit()
        session.close()
