"""T3 API 层与飞书登录测试（mock 验证）。"""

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
from pmtool.db import make_engine, make_session_factory  # noqa: E402
from pmtool.models import DevAssignment, Project, User  # noqa: E402
from pmtool.services import feishu_auth  # noqa: E402

TEST_DSN = "postgresql+psycopg://postgres:postgres@127.0.0.1:55432/pmtool_test"


def _uid() -> str:
    return str(uuid.uuid4())


def _login(client, open_id: str):
    """走完整 mock 登录流程：拿一次性 code → 回调。返回回调响应。

    mock 的 code 现在是一次性随机串（不再直接拿 open_id 当 code，
    否则同一个 open_id 第二次登录会报「code 已使用过」）。
    """
    from urllib.parse import parse_qs, urlparse

    st = client.get("/api/auth/feishu/login", params={"as_user": open_id}).json()
    code = parse_qs(urlparse(st["authorize_url"]).query)["code"][0]
    return client.get(
        "/api/auth/feishu/callback", params={"code": code, "state": st["state"]}
    )


@pytest.fixture()
def app_and_world(engine):
    factory = make_session_factory(engine)
    session = factory()
    # 造人（open_id 白名单）
    pm = User(feishu_open_id=f"ou_pm_{uuid.uuid4().hex[:6]}", name="张敏", role="pm")
    dev = User(feishu_open_id=f"ou_dev_{uuid.uuid4().hex[:6]}", name="张三", role="dev")
    qa = User(feishu_open_id=f"ou_qa_{uuid.uuid4().hex[:6]}", name="王芳", role="qa")
    session.add_all([pm, dev, qa])
    session.flush()

    proj = Project(name="API 测试项目", pm_id=pm.id)
    session.add(proj)
    session.flush()
    asg = DevAssignment(project_id=proj.id, dev_id=dev.id, role="主责")
    session.add(asg)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    try:
        yield client, {
            "pm": pm,
            "dev": dev,
            "qa": qa,
            "project": proj,
            "assignment": asg,
            "session": session,
        }
    finally:
        # 清理本用例写入的数据，避免污染后续单测（单测用事务回滚，看不到别人提交的行）
        session.rollback()
        with engine.begin() as conn:
            for t in (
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
# 路由契约
# ---------------------------------------------------------------------------
def test_no_generic_update_route():
    """业绩字段不可通用改：以下资源不存在 PUT/PATCH/DELETE 路由。

    saved-views 是用户自己的视图保存（非业绩字段），允许 DELETE。
    """
    app = create_app(
        session_factory=make_session_factory(make_engine(TEST_DSN)),
        backend=feishu_auth.MockAuthBackend(),
    )
    paths = app.openapi()["paths"]
    perf_resources = (
        "/api/follow-ups",
        "/api/projects",
        "/api/audit",
        "/api/commands",
    )
    for path, methods in paths.items():
        if not any(path.startswith(r) for r in perf_resources):
            continue
        for m in ("put", "patch", "delete"):
            assert m not in methods, f"业绩字段资源不应存在 {m.upper()} {path}"

    # 全局也不允许出现任何 PUT / PATCH（改现有行只能走命令）
    for path, methods in paths.items():
        for m in ("put", "patch"):
            assert m not in methods, f"不应存在 {m.upper()} {path}"


def test_health_open():
    app = create_app(
        session_factory=make_session_factory(make_engine(TEST_DSN)),
        backend=feishu_auth.MockAuthBackend(),
    )
    r = TestClient(app).get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


# ---------------------------------------------------------------------------
# 命令端点
# ---------------------------------------------------------------------------
def test_submit_acceptance_endpoint(app_and_world):
    client, w = app_and_world
    r = client.post(
        "/api/commands/submit-acceptance",
        headers={"X-User-Id": w["dev"].id},
        json={
            "project_id": w["project"].id,
            "assignment_id": w["assignment"].id,
            "doc_version": "v1.0",
        },
    )
    assert r.status_code == 201
    assert r.json()["round_no"] == 1


def test_submit_denied_for_qa(app_and_world):
    client, w = app_and_world
    r = client.post(
        "/api/commands/submit-acceptance",
        headers={"X-User-Id": w["qa"].id},
        json={"project_id": w["project"].id, "assignment_id": w["assignment"].id},
    )
    assert r.status_code == 403


def test_reject_endpoint_full(app_and_world):
    client, w = app_and_world
    r1 = client.post(
        "/api/commands/submit-acceptance",
        headers={"X-User-Id": w["dev"].id},
        json={"project_id": w["project"].id, "assignment_id": w["assignment"].id},
    )
    round_id = r1.json()["round_id"]

    r2 = client.post(
        f"/api/commands/reject-round?round_id={round_id}",
        headers={"X-User-Id": w["qa"].id},
        json={
            "issues": [
                {"title": "按钮错位", "severity": "P1", "responsibility": "研发",
                 "assignee_id": w["dev"].id},
                {"title": "需求缺口", "severity": "P2", "responsibility": "需求"},
            ],
            "reason_category": "功能缺陷",
            "summary": "首轮打回",
        },
    )
    assert r2.status_code == 201
    body = r2.json()
    assert len(body["follow_up_ids"]) == 2

    # 复核查询：follow-up 列表带派生 reopen_count
    r3 = client.get("/api/follow-ups", headers={"X-User-Id": w["qa"].id})
    assert r3.status_code == 200
    got = r3.json()
    assert len(got) == 2
    assert all("reopen_count" in item for item in got)


def test_event_and_audit_endpoints(app_and_world):
    client, w = app_and_world
    r1 = client.post(
        "/api/commands/submit-acceptance",
        headers={"X-User-Id": w["dev"].id},
        json={"project_id": w["project"].id, "assignment_id": w["assignment"].id},
    )
    rid = r1.json()["round_id"]
    r2 = client.post(
        f"/api/commands/reject-round?round_id={rid}",
        headers={"X-User-Id": w["qa"].id},
        json={"issues": [{"title": "问题", "assignee_id": w["dev"].id}]},
    )
    fid = r2.json()["follow_up_ids"][0]

    ev = client.get(f"/api/follow-ups/{fid}/events", headers={"X-User-Id": w["qa"].id}).json()
    assert len(ev) >= 1

    au = client.get(
        f"/api/audit?entity=test_round&entity_id={rid}", headers={"X-User-Id": w["qa"].id}
    ).json()
    assert any(item["field"] == "result" for item in au)


# ---------------------------------------------------------------------------
# 飞书登录（mock）
# ---------------------------------------------------------------------------
def test_feishu_login_start_returns_state(app_and_world):
    client, w = app_and_world
    r = client.get("/api/auth/feishu/login")
    assert r.status_code == 200
    body = r.json()
    assert body["state"]
    assert "accounts.feishu.cn" in body["authorize_url"] or "callback" in body["authorize_url"]


def test_feishu_login_state_mismatch_rejected():
    """state 不匹配必须拒绝（防 CSRF）。"""
    backend = feishu_auth.MockAuthBackend()
    session = make_session_factory(make_engine(TEST_DSN))()
    try:
        with pytest.raises(feishu_auth.StateMismatch):
            feishu_auth.complete_login(session, backend, "code", "/cb", "wrong", "right")
    finally:
        session.close()


def test_feishu_login_whitelist_allows_existing_open_id(engine):
    factory = make_session_factory(engine)
    session = factory()
    user = User(feishu_open_id="ou_whitelisted_1", name="在册用户", role="dev")
    session.add(user)
    session.commit()

    backend = feishu_auth.MockAuthBackend()
    # mock 的 code 是一次性的：先从 authorize_url 拿 code
    from urllib.parse import parse_qs, urlparse

    url = backend.authorize_url("s1", "/cb", "ou_whitelisted_1")
    code = parse_qs(urlparse(url).query)["code"][0]
    got = feishu_auth.complete_login(session, backend, code, "/cb", "s1", "s1")
    assert got.id == user.id
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


def test_feishu_login_whitelist_rejects_unknown(engine):
    factory = make_session_factory(engine)
    session = factory()
    backend = feishu_auth.MockAuthBackend()
    from urllib.parse import parse_qs, urlparse

    url = backend.authorize_url("s2", "/cb", "ou_not_in_list")
    code = parse_qs(urlparse(url).query)["code"][0]
    with pytest.raises(feishu_auth.NotWhitelisted):
        feishu_auth.complete_login(session, backend, code, "/cb", "s2", "s2")
    session.close()


def test_feishu_code_single_use(engine):
    """官方文档：code 只能使用一次。"""
    factory = make_session_factory(engine)
    session = factory()
    backend = feishu_auth.MockAuthBackend()
    from urllib.parse import parse_qs, urlparse

    url = backend.authorize_url("s", "/cb", "ou_someone")
    code = parse_qs(urlparse(url).query)["code"][0]
    backend.exchange_code(code, "/cb")
    with pytest.raises(feishu_auth.LoginError):
        backend.exchange_code(code, "/cb")
    session.close()


def test_commit_visible_before_response_sent(app_and_world):
    """回归：resolve 后紧接着 verify 必须看到「待确认」（commit 在响应前完成）。

    FastAPI 默认 scope="request" 时 commit 在响应之后，客户端下一请求会读到旧数据。
    """
    client, w = app_and_world
    r1 = client.post(
        "/api/commands/submit-acceptance",
        headers={"X-User-Id": w["dev"].id},
        json={"project_id": w["project"].id, "assignment_id": w["assignment"].id},
    )
    rid = r1.json()["round_id"]
    rej = client.post(
        f"/api/commands/reject-round?round_id={rid}",
        headers={"X-User-Id": w["qa"].id},
        json={"issues": [{"title": "问题", "assignee_id": w["dev"].id}]},
    ).json()
    fid = rej["follow_up_ids"][0]

    # 连续两个请求：中间没有等待
    seq = client.post(
        f"/api/commands/resolve-follow-up/{fid}",
        headers={"X-User-Id": w["dev"].id},
        json={},
    )
    assert seq.json()["status"] == "待确认"
    ver = client.post(
        f"/api/commands/verify-follow-up/{fid}",
        headers={"X-User-Id": w["qa"].id},
        json={"passed": False},
    )
    assert ver.status_code == 200, ver.json()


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
    user = User(feishu_open_id="ou_cookie_user", name="Cookie 用户", role="pm")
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
    user = User(feishu_open_id="ou_me_pm", name="张敏", role="pm")
    session.add(user)
    session.commit()

    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)

    st = client.get("/api/auth/feishu/login", params={"as_user": "ou_me_pm"}).json()
    assert "code=" in st["authorize_url"], st["authorize_url"]

    cb = _login(client, "ou_me_pm")
    assert cb.status_code == 200, cb.text
    assert cb.json()["name"] == "张敏"

    session.execute(text("DELETE FROM user_sessions WHERE user_id = :i"), {"i": user.id})
    session.execute(text("DELETE FROM users WHERE id = :i"), {"i": user.id})
    session.commit()
    session.close()


def test_mock_login_without_as_user_uses_mock_code(engine):
    """不带 as_user 时 mock 仍发固定 code（对不上白名单 → 403，语义正确）。"""
    factory = make_session_factory(engine)
    session = factory()
    app = create_app(session_factory=factory, backend=feishu_auth.MockAuthBackend())
    client = TestClient(app)
    st = client.get("/api/auth/feishu/login").json()
    from urllib.parse import parse_qs, urlparse

    code = parse_qs(urlparse(st["authorize_url"]).query)["code"][0]
    cb = client.get("/api/auth/feishu/callback", params={"code": code, "state": st["state"]})
    assert cb.status_code == 403
    session.close()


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
