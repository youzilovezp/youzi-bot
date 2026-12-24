"""应用装配：FastAPI app + 登录路由（飞书 OAuth）+ outbox 定时消费。"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from pmtool.api.routes import get_current_user, get_session, router as pm_router
from pmtool.api.routes_dashboard import router as dashboard_router
from pmtool.api.routes_corrections import router as corrections_router
from pmtool.api.routes_defects import router as defects_router
from pmtool.api.routes_requirements import router as requirements_router
from pmtool.api.routes_ledger import router as ledger_router
from pmtool.api.routes_notifications import router as notifications_router
from pmtool.api.routes_spaces import router as spaces_router
from pmtool.api.routes_test_runs import router as test_runs_router
from pmtool.api.routes_undo import router as undo_router
from pmtool.api.routes_users import router as users_router
from pmtool.config import load_env
from pmtool.db import make_engine, make_session_factory
from pmtool.services import feishu_auth, outbox_worker, sessions as sessions_svc
from pmtool.services import password_auth
from pydantic import BaseModel

# 仓库根的 .env 必须在**装配应用时**读，不能只在某个入口脚本里读：
# 入口有若干条（python -m pmtool / uvicorn pmtool.api.app:app / 部署脚本），
# 装配只有一处。以前只在 __main__ 里读，于是 uvicorn 那条路读不到 .env，
# FEISHU_MOCK 拿默认值 → 明明配了真实飞书却跑 mock。
# 真实环境变量优先（override=False），CI 注入的变量不会被 .env 盖掉。
load_env()


class LoginIn(BaseModel):
    """账号密码登录请求体。"""

    username: str
    password: str


def _cookie_kwargs(sess) -> dict:
    """会话 Cookie 参数（httponly + samesite=lax + 按过期时间失效）。"""
    return {
        "key": sessions_svc.COOKIE_NAME,
        "value": sess.token,
        "httponly": True,
        "samesite": "lax",
        "path": "/",
        "max_age": int((sess.expires_at - sess.created_at).total_seconds()),
    }

# 飞书后台登记的重定向 URL 必须是绝对地址（docs/09）。
# 可用 FEISHU_REDIRECT_URI 覆盖；未设置时用本服务地址拼出绝对地址。
def _redirect_uri(request: Request) -> str:
    env = os.environ.get("FEISHU_REDIRECT_URI", "").strip()
    if env:
        return env
    base = os.environ.get("PUBLIC_BASE_URL", "").strip()
    if base:
        return f"{base.rstrip('/')}/api/auth/feishu/callback"
    return str(request.base_url).rstrip("/") + "/api/auth/feishu/callback"


# 兼容旧引用（绝对地址改由 _redirect_uri 运行时拼）
REDIRECT_URI = "/api/auth/feishu/callback"


def _frontend_origin(request: Request) -> str:
    """前端 origin 是哪个。

    OAuth 回调落在**后端** origin 上（开发模式 18000、生产由 nginx 反代同源），
    登录成功后要跳回前端 —— 相对路径 `/settings?login=ok` 单独用会跳到后端
    那个 origin 上（开发模式就没有 SPA，是白屏）。

    前端 origin 从哪来？
    - `FRONTEND_BASE_URL` 显式配（最稳，跨域部署时必须配）；
    - 否则用发起登录那个请求的 **Referer**（那时 Referer 才是前端页面）；
    - 拿不到就返回空串 —— 回调时同源部署（nginx 反代）相对路径就是对的。
    """
    base = os.environ.get("FRONTEND_BASE_URL", "").strip().rstrip("/")
    if base:
        return base
    referer = request.headers.get("referer", "")
    if referer:
        parsed = urlparse(referer)
        # 只认 http/https：javascript: 之类不是 origin
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    return ""


def _login_success_target(frontend_origin: str) -> str:
    """登录成功后 302 到哪。

    `LOGIN_SUCCESS_REDIRECT` 配了绝对地址就用它；否则是相对路径，
    要拼上**发起登录时记下的前端 origin**（回调时拿不到，见 _frontend_origin）。
    """
    target = os.environ.get("LOGIN_SUCCESS_REDIRECT", "/settings?login=ok").strip()
    if target.startswith(("http://", "https://")):
        return target  # 配了绝对地址就用它
    if not frontend_origin:
        return target  # 同源部署时相对路径就是对的
    return frontend_origin + target


def _callback_frontend_origin(request: Request) -> str:
    """**回调场景**下前端 origin 是哪个。

    为什么要单独一个函数：`_frontend_origin` 用 Referer 推断，而回调请求的
    Referer 是飞书授权页（accounts.feishu.cn），不是前端页面。拿它当 origin
    会把用户 302 到飞书官网的 /login —— 用户在别人的网站上看到
    「登录状态已失效」，完全不知道要回哪个系统。

    回调时能拿到的可靠信息只有两个：
    - `FRONTEND_BASE_URL`：显式配了最稳；
    - 本服务的 origin（`request.base_url`）：同源部署（nginx 反代）时，
      前端页面和回调在同一个 origin，相对路径就是对的。

    发起登录时记进 `pending_states` 的 origin 最准，但失败发生在查表**之前**
    （state 未知 / 回调缺参数）就取不到它了 —— 那两种情况只能退回上面两个来源。
    """
    base = os.environ.get("FRONTEND_BASE_URL", "").strip().rstrip("/")
    if base:
        return base
    return str(request.base_url).rstrip("/")


def _login_error_redirect(
    request: Request, detail: str, frontend_origin: str
):
    """登录失败时把浏览器送回前端登录页，并带上可读原因。

    之前这里直接抛 HTTPException，浏览器整页跳到回调后看到的是
    `{"detail": "open_id ... 不在白名单"}` —— 一坨 JSON，用户不知道
    下一步该做什么。浏览器流程（Accept: text/html）改成 302 回登录页，
    把原因带在 query 上，由前端渲染成可读提示。

    API 调用（非浏览器）不走这里，仍然返回 JSON。
    """
    from urllib.parse import quote

    from fastapi.responses import RedirectResponse

    target = "/login"
    if frontend_origin:
        target = frontend_origin + target
    target = f"{target}?login_error={quote(detail)}"
    return RedirectResponse(url=target, status_code=302)


def create_app(session_factory=None, backend: feishu_auth.FeishuAuthBackend | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # 定时消费 outbox；测试环境用 OUTBOX_AUTOSTART=0 关掉
        if os.environ.get("OUTBOX_AUTOSTART", "1") == "1":
            outbox_worker.start(app.state.session_factory)
        yield
        outbox_worker.shutdown()

    app = FastAPI(title="pmtool", version="0.1.0", lifespan=lifespan)
    # 命令层的业务错误统一转 400（各路由不必逐个 catch，也不会漏成 500）
    from fastapi.responses import JSONResponse

    from pmtool.services.commands import CommandError

    @app.exception_handler(CommandError)
    async def _command_error_handler(request: Request, exc: CommandError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    # 状态转移非法（含对已作废行操作）统一 409
    from pmtool.state_machines import IllegalTransition

    @app.exception_handler(IllegalTransition)
    async def _illegal_transition_handler(request: Request, exc: IllegalTransition):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    app.add_middleware(
        CORSMiddleware,
        allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(","),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if session_factory is None:
        session_factory = make_session_factory(make_engine())
    app.state.session_factory = session_factory

    def _resolve_mock_identity(
        as_user: str | None,
    ) -> feishu_auth.MockIdentity | None:
        """从库里解析本地 mock 登录该落到哪个用户。

        mock backend 需要访问 DB，所以在这里注入（backend 本身无状态，
        session 每次现开现关）。
        """
        with session_factory() as s:
            return feishu_auth.resolve_mock_identity(s, as_user)

    if backend is None:
        backend = feishu_auth.build_backend(resolve_identity=_resolve_mock_identity)
    elif isinstance(backend, feishu_auth.MockAuthBackend) and backend.resolve_identity is None:
        # 外部传进来的 mock backend（测试里常见）：若它还没有库内解析器，补上，
        # 否则「不带 as_user 的登录」找不到身份 —— 那正是本 bug 的表现。
        backend.resolve_identity = _resolve_mock_identity
    app.state.feishu_backend = backend
    # 简单内存态 state 存储（单机 MVP；多实例部署要换 Redis）
    app.state.pending_states = {}

    app.include_router(pm_router)
    app.include_router(dashboard_router)
    app.include_router(ledger_router)
    app.include_router(users_router)
    app.include_router(test_runs_router)
    app.include_router(notifications_router)
    app.include_router(corrections_router)
    app.include_router(undo_router)
    app.include_router(spaces_router)
    app.include_router(defects_router)
    app.include_router(requirements_router)

    # ------------------------------------------------------------------
    # 飞书 OAuth 登录
    # ------------------------------------------------------------------
    @app.get("/api/auth/feishu/login")
    def auth_login(request: Request, as_user: str | None = None):
        """发起登录。

        mock 模式下可用 `?as=<feishu_open_id>` 指定以谁的身份登录
        （否则 mock 会发固定 code，对不上白名单）。

        **这里要记住前端 origin**：回调时拿不到它 —— 回调的 Referer 是飞书授权页
        （accounts.feishu.cn），不是前端页面。所以发起时（这个请求的 Referer
        才是前端）就把 origin 存进 pending_states，回调时取出来用。
        """
        redirect_uri = _redirect_uri(request)
        url, state = feishu_auth.start_login(
            app.state.feishu_backend, redirect_uri, as_user
        )
        app.state.pending_states[state] = _frontend_origin(request)
        return {"authorize_url": url, "state": state, "redirect_uri": redirect_uri}

    @app.get("/api/auth/feishu/callback")
    def auth_callback(
        request: Request,
        response: Response,
        code: str | None = None,
        state: str | None = None,
        session: Session = Depends(get_session),
    ):
        if not code or not state:
            detail = "缺少 code 或 state（登录回调不完整，请重新发起登录）"
            if "text/html" in (request.headers.get("accept") or ""):
                return _login_error_redirect(
                    request, detail, _callback_frontend_origin(request)
                )
            raise HTTPException(status_code=400, detail=detail)
        if state not in app.state.pending_states:
            # state 未知/已用：回调重复打开、链接过期、或根本没走我们的登录入口。
            # 浏览器看到裸 JSON 只会懵，这里给一个能点回登录页的页面。
            detail = "登录状态已失效或已使用过，请重新发起登录"
            if "text/html" in (request.headers.get("accept") or ""):
                return _login_error_redirect(
                    request, detail, _callback_frontend_origin(request)
                )
            raise HTTPException(status_code=400, detail=detail)
        # 发起登录时记下的前端 origin（回调时拿不到，见 _frontend_origin）
        # 拿不到就是空串 —— 此时重定向用相对路径：同源部署（nginx 反代）下
        # 相对路径就是对的，跨域部署靠 FRONTEND_BASE_URL 兜（见 _frontend_origin）。
        frontend_origin = app.state.pending_states.pop(state, "") or ""
        try:
            user = feishu_auth.complete_login(
                session,
                app.state.feishu_backend,
                code,
                _redirect_uri(request),
                state,
                state,
            )
        except feishu_auth.NotWhitelisted as e:
            if "text/html" in (request.headers.get("accept") or ""):
                return _login_error_redirect(
                    request, str(e), frontend_origin or _callback_frontend_origin(request)
                )
            raise HTTPException(status_code=403, detail=str(e)) from e
        except feishu_auth.LoginError as e:
            if "text/html" in (request.headers.get("accept") or ""):
                return _login_error_redirect(
                    request, str(e), frontend_origin or _callback_frontend_origin(request)
                )
            raise HTTPException(status_code=401, detail=str(e)) from e

        # 登录成功：签发本系统自己的会话（不持有飞书 token）
        sess = sessions_svc.issue(session, user)
        session.commit()
        cookie_kwargs = _cookie_kwargs(sess)

        # 浏览器流程：授权后是整页跳回本接口，所以直接 302 回前端。
        # Cookie 必须种在「返回的那个响应」上（种在注入的 response 上会被 302 丢掉）。
        if "text/html" in (request.headers.get("accept") or ""):
            from fastapi.responses import RedirectResponse

            target = _login_success_target(frontend_origin)
            redirect = RedirectResponse(url=target, status_code=302)
            redirect.set_cookie(**cookie_kwargs)
            return redirect

        response.set_cookie(**cookie_kwargs)

        return {
            "user_id": user.id,
            "name": user.name,
            "role": user.role,
            "token": sess.token,
            "expires_at": sess.expires_at.isoformat(),
        }

    @app.post("/api/auth/logout")
    def auth_logout(
        request: Request, response: Response, session: Session = Depends(get_session)
    ):
        """登出：吊销当前会话（并清 cookie）。"""
        token = None
        auth = request.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        if not token:
            token = request.cookies.get(sessions_svc.COOKIE_NAME)
        revoked = sessions_svc.revoke(session, token) if token else False
        session.commit()
        response.delete_cookie(sessions_svc.COOKIE_NAME, path="/")
        return {"revoked": revoked}

    @app.post("/api/auth/login")
    def auth_login_password(
        body: LoginIn,
        request: Request,
        response: Response,
        session: Session = Depends(get_session),
    ):
        """账号密码登录：签发本系统自己的会话（不持有任何第三方 token）。"""
        try:
            sess = password_auth.login(session, body.username, body.password)
        except password_auth.LoginError as e:
            raise HTTPException(status_code=401, detail=str(e)) from e
        session.commit()
        response.set_cookie(**_cookie_kwargs(sess))
        return {
            "user_id": sess.user_id,
            "token": sess.token,
            "expires_at": sess.expires_at.isoformat(),
        }

    @app.get("/api/auth/mode")
    def auth_mode():
        """登录页要知道两件事：

        - `mock`：是不是 mock 模式（本地开发用，要显示 open_id 输入框）；
        - `feishu_ready`：飞书 OAuth 能不能真用 —— 凭据齐了才为 true。
          登录页据此决定「飞书登录」是不是主路径。凭据没配时不能假装能用，
          否则用户点了只会被 400 挡回来。
        """
        configured = bool(
            os.environ.get("FEISHU_APP_ID", "").strip()
            and os.environ.get("FEISHU_APP_SECRET", "").strip()
        )
        mock = os.environ.get("FEISHU_MOCK", "1") == "1"
        return {
            "mock": mock,
            # mock 模式下 OAuth 也能走（本地拿假 code 换身份），算就绪
            "feishu_ready": mock or configured,
        }

    @app.get("/api/auth/me")
    def auth_me(request: Request, session: Session = Depends(get_session)):
        """当前登录人（前端用 cookie 拉一次）。

        **只认会话凭证。** 曾经这里还接受 `X-User-Id` 头作为「本地验证兼容」，
        那个头是客户端自报的 user id，改一下就能变成别人。
        """
        token = None
        auth = request.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        if not token:
            token = request.cookies.get(sessions_svc.COOKIE_NAME)
        user = sessions_svc.resolve(session, token) if token else None
        if user is None:
            raise HTTPException(status_code=401, detail="未登录")
        return {
            "user_id": user.id,
            "name": user.name,
            "role": user.role,
            # 管理员标记：role='admin' 或 users.is_admin（任何角色都能被设为管理员）
            "is_admin": user.role == "admin" or bool(user.is_admin),
            "via": "session",
        }

    return app


app = create_app() if os.environ.get("PMTOOL_SKIP_APP_BOOTSTRAP") != "1" else None
