"""UI 回归共用的小工具：断言记账、会话登录、接口直连。

单独放一个文件是因为 ui_full_regression.py 已经 500+ 行，
再往里堆 helper 会越过工作守则的 500 行上限。

**登录只有一种：账号密码。**
X-User-Id 旁路已经删掉了（那个头是客户端自报的身份，任何人改一下就能变成别人）。
所以这里的 api() / as_user() / switch_to() 全部走真实登录：
- api()  先 POST /api/auth/login 拿 token，再带 Authorization 调业务接口
- as_user() / switch_to() 在浏览器里填账号密码表单，点「登录」
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

# 端口可覆盖：本机可能同时有别的验证在跑（另起一套 UI + API），
# 硬写端口会让两套互相串（或者撞上正在重启的服务）。
UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5173")
API = os.environ.get("PMTOOL_API", "http://127.0.0.1:18000")

passed: list[str] = []
failed: list[str] = []


def ok(cond: bool, msg: str) -> None:
    if cond:
        passed.append(msg)
        print(f"  ✅ {msg}")
    else:
        failed.append(msg)
        print(f"  ❌ {msg}")


# ---------------------------------------------------------------------------
# 账号
# ---------------------------------------------------------------------------
# 默认账号表：脚本可以在开始时调 set_accounts() 换成自己种子里的账号
_default_accounts: dict | None = None


def set_accounts(accounts: dict) -> None:
    """指定全局默认账号表（用自己种子文件的脚本要调）。"""
    global _default_accounts
    _default_accounts = accounts
    _tokens.clear()


# 管理员账号的别名：不同种子给管理员起的键不一样
# （ui_full_seed 有 "admin" 和 "lead" 两个管理员账号，ui_seed 只有 "lead"，
#  ui_zero_seed 只有 "admin"）。所以按「优先级列表」找，找不到就报错 ——
#  静默用错账号会让脚本以 403 失败，而 403 在脚本里看不出是「账号不对」。
_ADMIN_ALIASES = ("admin", "lead")


def admin_alias(accounts: dict | None = None) -> str:
    """账号表里管理员账号的别名。

    为什么需要这个函数：
        2026-12-24 角色改造后，「建项目 / 指派研发 / 管空间」只有管理员能做，
        脚本里这些调用必须用管理员账号。但不同种子脚本给的别名不一样
        （有的叫 admin、有的叫 lead），写死一个会在换种子时静默 403。
        这里按优先级找，找不到就明确报错 —— 「没有管理员账号」比「403」好排查。
    """
    accounts = accounts or load_accounts()
    for key in _ADMIN_ALIASES:
        if key in accounts:
            return key
    raise RuntimeError(
        f"账号表里没有管理员账号（找过 {', '.join(_ADMIN_ALIASES)}）："
        f"实际有 {', '.join(sorted(accounts))}"
    )


def seed_path() -> str:
    """种子文件路径。

    默认 `backups/ui_full_seed.json`；用 `PMTOOL_SEED_FILE` 覆盖，
    本机可能有别的验证同时跑，共用同一个种子文件会互相踩
    （表现为「刚跑完就找不到数据」「open_id 不在白名单」）。
    """
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    return os.environ.get(
        "PMTOOL_SEED_FILE", os.path.join(root, "backups", "ui_full_seed.json")
    )


def load_accounts(seed_file: str | None = None) -> dict:
    """读种子里的账号表（username / password）。

    默认读 ui_full 的种子；用 ui_seed 的脚本传自己的路径。
    """
    if seed_file is None and _default_accounts is not None:
        return _default_accounts
    path = seed_file or seed_path()
    with open(path) as f:
        return json.load(f)["accounts"]


# token 缓存：username -> token
_tokens: dict[str, str] = {}


def login_token(username: str, password: str) -> str:
    """POST /api/auth/login 换 token（同一次运行里缓存，避免重复算 PBKDF2）。"""
    if username in _tokens:
        return _tokens[username]
    body = json.dumps({"username": username, "password": password}).encode()
    req = urllib.request.Request(
        f"{API}/api/auth/login", data=body, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            payload = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"登录失败 {username}: {e.code} {e.read()[:200]!r}") from e
    _tokens[username] = payload["token"]
    return _tokens[username]


def api(path: str, who: str, method: str = "GET", body=None, accounts: dict | None = None):
    """直连后端读回数据，用于确认界面操作真的落库（不只看界面变没变）。

    who 是**账号名**（不是 user id）：内部用它登录拿 token。
    accounts 是账号表；不给就用默认的 ui_full 种子。
    """
    accounts = accounts or load_accounts()
    acc = accounts[who]
    token = login_token(acc["username"], acc["password"])
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{API}{path}", data=data, method=method,
        headers={"Authorization": f"Bearer {token}"},
    )
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def api_status(path: str, who: str, method: str = "GET", body=None, accounts: dict | None = None):
    """跟 api() 一样，但**不抛异常**：返回 (HTTP 状态码, 错误文案)。

    用来验证「应该被拒」的路径（越权、重复建卡、非法输入）——
    api() 遇到 4xx 会直接抛 HTTPError，测不了「它确实被拒了」。
    """
    import urllib.error

    accounts = accounts or load_accounts()
    acc = accounts[who]
    token = login_token(acc["username"], acc["password"])
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{API}{path}", data=data, method=method,
        headers={"Authorization": f"Bearer {token}"},
    )
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        raw = e.read()
        detail = ""
        try:
            detail = json.loads(raw).get("detail", "") or ""
        except Exception:
            detail = raw.decode("utf-8", "replace")[:200]
        return e.code, detail


# ---------------------------------------------------------------------------
# 浏览器里切身份：走真实的账号密码登录
# ---------------------------------------------------------------------------
def expand_password_form(page) -> None:
    """账号密码折叠着就先展开（默认登录方式是飞书，密码是备用的）。

    登录页有两种形态：账号密码直接可见（旧版），或折叠在
    「改用账号密码登录」开关后面（新版）。输入框存在但不可见时点开开关。

    要等 Vue 挂载完再判断：登录页 onMounted 里还要问一次 /api/auth/me，
    刚 goto 过去时输入框可能还没渲染出来，这时 count()==0，
    直接返回就会漏掉展开那一步。
    """
    username_input = page.locator("#login-username")
    try:
        username_input.wait_for(state="attached", timeout=10000)
    except Exception:
        return
    if username_input.is_visible():
        return
    toggle = page.locator(".login-alt-toggle")
    if toggle.count():
        toggle.click()
        # 等表单真的展开（v-show 切 display）
        try:
            username_input.wait_for(state="visible", timeout=5000)
        except Exception:
            page.wait_for_timeout(400)


def _login_probe_for(page) -> dict:
    """拿到（并在首次调用时挂上）这个页面的登录响应探针。

    探针是一个共享 dict：每次登录前清空，登录响应到达时填 status/body。
    监听器只挂一次 —— 挂在 page 上，按 url 过滤。
    """
    probe = getattr(page, "_pmtool_login_probe", None)
    if probe is None:
        probe = {}
        page._pmtool_login_probe = probe

        def _on_response(resp):
            if "/api/auth/login" not in resp.url:
                return
            try:
                body = resp.text()[:200]
            except Exception:
                body = "<读不出响应体>"
            probe.clear()
            probe.update({"status": resp.status, "body": body})

        page.on("response", _on_response)
    return probe


def wait_leave_login(page, timeout_ms: int = 15000, login_probe: dict | None = None) -> None:
    """等登录页跳走（URL 不再含 /login）。

    为什么不用 page.wait_for_url：登录成功后是 **SPA 路由跳转**
    （Login.vue 里 router.replace），不产生整页导航。Playwright 的
    wait_for_url 等的是导航事件，同文档跳转不发那个事件 —— 于是它
    只在「跳转发生在注册之前、URL 已经变了」时才立即通过；一旦
    跳转发生在注册之后，就一直等到超时。

    实测：登录接口 200、URL 已经是 /projects，wait_for_url 仍超时
    15 秒（注册与跳转的先后决定成败，间歇性失败）。

    wait_for_function 在页面上下文里轮询 location，不依赖导航事件，
    没有这个竞态（实测 0.13s 通过）。

    超时时把现场留下来：URL、登录错误提示、输入框里有没有字。
    否则只知道「等超时了」，不知道是登录接口失败、还是接口成功但没跳转、
    还是页面整个卡住 —— 三种病因三种修法，光看超时没法定案。
    （Chromium 全量回归里偶发过一次，日志里只有 login 200 + 无后续请求，
    靠事后翻 API 日志猜不出是哪一种。）
    """
    try:
        page.wait_for_function(
            "() => !window.location.pathname.includes('/login')",
            timeout=timeout_ms,
        )
    except Exception:
        probe = login_probe if login_probe is not None else {}
        resp = (
            f"登录接口 响应码={probe.get('status')} 响应体={probe.get('body')}"
            if probe
            else "登录接口 **没有任何响应**（请求没发出去或网络层断了）"
        )
        raise RuntimeError(
            f"登录后 {timeout_ms}ms 仍停在登录页："
            f"url={page.url}；"
            f"{resp}；"
            f"错误提示={page.locator('.login-error').inner_text() if page.locator('.login-error').count() else '无'}；"
            f"用户名框内容={page.locator('#login-username').input_value() if page.locator('#login-username').count() else '框不存在'}；"
            f"提交按钮 disabled={page.locator('#login-password-submit').is_disabled() if page.locator('#login-password-submit').count() else '按钮不存在'}"
        ) from None


def logout(page) -> None:
    """登出当前会话，连接被服务端半关闭时重试一次。

    `page.request.post` 用的是 Playwright 的 APIRequestContext，它与浏览器页面
    **共享同一个 HTTP 连接池**。串行回归里上一个脚本刚收摊、后端 uvicorn
    正在关连接时，池里那个 socket 会被服务端半关闭 —— 下一次 post 拿到
    ECONNRESET（"socket hang up"），脚本在这一步就死了，跟被测页面无关。

    隔离单跑不会碰上（后端一直是热的），只有连续跑 40 个脚本时偶发。
    所以这里重试一次：第一次失败多半是拿到了刚被关掉的旧连接，
    重试会新建一条连接。
    """
    for attempt in range(2):
        try:
            page.request.post(f"{API}/api/auth/logout", timeout=5000)
            return
        except Exception as exc:
            if attempt == 1:
                raise
            # 连接被重置这类是网络层的偶发，不是业务错误，重试一次即可
            print(f"  ↻ 登出请求失败（{exc.__class__.__name__}），重试一次")
            try:
                page.context.clear_cookies()
            except Exception:
                pass


def _login_in_page(page, username: str, password: str) -> None:
    """在浏览器里填账号密码表单并点「登录」，等到进业务页。

    先登出：**已登录时 /login 会自己跳回业务页**（Login.vue 的 onMounted 会
    resolveAuth 一次，拿到用户就 router.replace），所以直接填表会找不到输入框。

    兼容两种登录页形态：
      - 账号密码直接可见（旧版）
      - 默认走飞书、账号密码折叠在「改用账号密码登录」开关后面（新版）
    后者时输入框存在但不可见（v-show），必须先展开才能 fill。

    **登出后必须等登录表单真的出现**（wait_for_selector），不能 goto 完就填：
    这里有个竞态 —— `page.request.post(logout)` 与页面 onMounted 里的
    `resolveAuth(true)` 谁先落地是不确定的。logout 先落地时，
    resolveAuth 拿不到用户，表单正常渲染；logout 后落地时，
    resolveAuth 拿到的是**旧会话**，Login.vue 直接 `router.replace` 弹去
    业务页，表单根本没渲染出来（实测报 "#login-username 等待超时"，
    表现为「偶发」：同一份代码一次过一次挂）。

    顺带清 cookie：会话凭证是 httponly Cookie，localStorage.clear() 清不掉它。
    """
    # 记录最近一次 /api/auth/login 的响应（状态码 + 响应体前 200 字）。
    #
    # 为什么记：登录卡住时，页面上的错误提示未必能区分
    # 「接口返回了错误」和「接口压根没发出去」——
    # 后者前端 catch 的是网络异常，提示文案也可能是空的。
    # 有响应码就能一眼分清：200 = 后端收到了但页面没跳走；
    # 没有响应 = 请求没发出去或网络层断了。
    #
    # 监听器只挂一次（挂在 page 上复用）：每次登录都挂一个会越积越多，
    # 同一页几十次登录后每个响应都要过几十个回调。
    probe = _login_probe_for(page)
    probe.clear()

    logout(page)
    # 回归脚本测的是页面本身，不需要新手引导插一脚：
    # 写「已看过」标记，登录后就不会自动弹出（脚本自己测引导时别调这里）。
    suppress_onboarding(page)
    # 登出后 cookie 可能还在（httponly 清不掉），显式删一次
    try:
        page.context.clear_cookies()
    except Exception:
        pass
    # 清理会话键要**在导航到 /login 之前**做，不能「导航 → evaluate → 再导航」：
    # 第二次导航会打断第一次导航尚未完成的页面，WebKit 会把那个窗口里
    # Login.vue onMounted 发出的 fetch('/api/auth/mode') 按不透明来源处理，
    # 报 "SecurityDomain: ... due to access control checks"。
    # Chromium / Firefox 对这个窗口宽容，所以只有 WebKit 炸 ——
    # 实测同一份脚本：双 goto 报错 1 条，单 goto 0 条。
    #
    # localStorage 是**按 origin 共享**的，所以在当前页（业务页，同一个 origin）
    # 清理，对 /login 同样生效 —— 不需要多一次导航。
    # 只删 pmtool_*：localStorage.clear() 会把主题偏好（youzi.theme）一起抹掉，
    # 于是登录后主题回到「跟随系统」（在亮色机器上就是亮色），
    # 深色模式的回归就靠这个偏好走深色 —— 实测踩过：
    # 一切换身份，后续所有页面的底色都变回亮色，断言集体变红。
    # 也不能删 pmtool_onboarding_seen：新手引导标记要留着。
    try:
        page.evaluate(CLEAR_SESSION_KEYS_JS)
    except Exception:
        # 当前页可能还没加载完（首次登录时在空白页上），清不掉也无妨：
        # 那时 localStorage 本来就是空的。
        pass
    page.goto(f"{UI}/login")
    # 等表单真的在：登录页渲染完、且没有被 resolveAuth 弹走
    #
    # 下面注释说的竞态会偶发「#login-username 等待超时」——
    # 旧会话晚到一步，Login.vue 直接 router.replace 弹去业务页。
    # 这里重试一次：再登出、重新进 /login，第二次通常就干净了。
    # 竞态不是我的改动引入的，但它让回归随机红，得在这里兜住。
    for attempt in range(2):
        try:
            page.wait_for_selector("#login-username", state="attached", timeout=15000)
            break
        except Exception:
            if attempt == 1:
                raise
            try:
                logout(page)
                page.context.clear_cookies()
            except Exception:
                pass
            page.goto(f"{UI}/login")
    page.wait_for_timeout(400)

    # 输入框不可见 = 折叠着，先点开备用登录入口
    expand_password_form(page)

    page.locator("#login-username").fill(username)
    page.locator("#login-password").fill(password)
    # 精确点账号密码那个提交按钮：页面上还有「用飞书登录」也是 primary，
    # 点错会走 OAuth 而不是提交表单。
    page.locator("#login-password-submit").click()
    wait_leave_login(page, login_probe=probe)
    page.wait_for_timeout(700)


def as_user(page, who: str, path: str = "/projects", accounts: dict | None = None) -> None:
    """带上身份打开页面（真实登录）。

    不能直接 goto 业务页再写登录态：未登录会先被路由守卫送去 /login，
    所以先落到公开的 /login 登录，再进目标页。
    """
    accounts = accounts or load_accounts()
    acc = accounts[who]
    _login_in_page(page, acc["username"], acc["password"])
    if path:
        page.goto(f"{UI}{path}")
        # 原来这里紧跟一个 page.reload()，没有注释说明理由（switch_to 也没有）。
        # 它在 WebKit 下会打断 goto 正在拉取的模块图（路由组件是动态 import），
        # 报 "TypeError: Importing a module script failed." ——
        # 同一段代码 Chromium / Firefox 没事，是 WebKit 对被中断的模块加载更严格。
        #
        # 不用 reload 的理由：goto 已经是完整导航，页面会重新挂载路由组件，
        # 数据由各自的接口重新拉。实测去掉 reload 后缺陷页、跟进弹窗在
        # 三个引擎下都干净，且业务断言一项不少。
        page.wait_for_timeout(1200)


def switch_to(page, who: str, accounts: dict | None = None) -> None:
    """切身份并回到当前页（权限不同：判打回要 qa/lead，开始处理要被指派研发）。

    登录成功后前端会跳回默认页（/projects），所以要显式回到原地址，
    否则切完身份就丢了当前上下文。
    """
    accounts = accounts or load_accounts()
    acc = accounts[who]
    current = page.url
    _login_in_page(page, acc["username"], acc["password"])
    if current and "/login" not in current:
        page.goto(current)
        page.wait_for_timeout(1200)


def toast_text(page) -> str:
    """读当前所有吐司的文本。

    2026-12-30：naive-ui 的 `.n-message` 换成 Reka Toast 的 `li.yz-toast`
    （ToastRoot 默认渲染成 <li>，class 是 yz-toast yz-toast--{status}）。
    """
    return " | ".join(
        m.inner_text().replace("\n", " ") for m in page.locator("li.yz-toast").all()
    )


# ---------------------------------------------------------------------------
# 重建库
# ---------------------------------------------------------------------------
def reset_db(timeout_s: int = 40) -> None:
    """重建库并等后端健康检查通过（回归脚本会消耗种子数据）。

    必须把端口/库名传下去给 scripts/ui_full_reset.sh：不传的话它会退回
    默认值 18000/5173，跟标准栈撞上 —— 表现为标准栈的前端被这个脚本的
    kill_port 杀掉、又在同端口上另起一套（开发中的前端莫名换了进程）。

    端口从 PMTOOL_API / PMTOOL_UI 的 URL 里取（隔离验证导出的就是这两个），
    取不到就退回 18000/5173。库名/种子文件直接沿用环境变量。
    """
    import subprocess

    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    env = dict(os.environ)
    for var, base in (("PMTOOL_API_PORT", API), ("PMTOOL_UI_PORT", UI)):
        if var in env:
            continue
        port = base.rsplit(":", 1)[-1]
        if port.isdigit():
            env[var] = port
    subprocess.run(
        ["bash", os.path.join(root, "scripts", "ui_full_reset.sh")],
        env=env,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            urllib.request.urlopen(f"{API}/api/health", timeout=2).read()
            return
        except (urllib.error.URLError, OSError):
            if time.monotonic() >= deadline:
                raise RuntimeError(f"后端 {API} 起不来")
            time.sleep(1)


# ---------------------------------------------------------------------------
# 新手引导：回归脚本默认不弹
# ---------------------------------------------------------------------------
ONBOARDING_SEEN_JS = (
    "try { localStorage.setItem('pmtool_onboarding_seen', '1'); } catch (e) {}"
)

# 登录前清会话键（保留主题偏好等其它偏好）。在页面加载前/后执行都可以，
# 因为 localStorage 按 origin 共享 —— 在业务页清，对 /login 同样生效。
#
# 只删 pmtool_session：
#  - localStorage.clear() 会把主题偏好（youzi.theme）一起抹掉，于是登录后
#    主题回到「跟随系统」（在亮色机器上就是亮色）——深色模式的回归就靠这个
#    偏好走深色，实测踩过：一切换身份，后续页面的底色都变回亮色，
#    断言集体变红。
#  - pmtool_onboarding_seen 是新手引导标记，要留着（它由 suppress_onboarding
#    单独写）。
CLEAR_SESSION_KEYS_JS = """(() => {
  try {
    window.localStorage.removeItem('pmtool_session');
    window.sessionStorage.clear();
  } catch (e) {}
})()"""


def suppress_onboarding(target) -> None:
    """让新手引导别在回归里自动弹出（page 或 browser context 都行）。

    新手引导在第一次登录后会自动出现；它会盖住页面并拦点击，
    不关掉的话每个 UI 脚本都会在登录后被它挡住。这里用 init script
    在每个页面里写「已看过」标记 —— 脚本中途 localStorage.clear()
    之后，下一次导航也会再写上，不会漏。
    """
    target.add_init_script(ONBOARDING_SEEN_JS)


# ---------------------------------------------------------------------------
# 界面文案别名：断言不要绑死某一句文案
# ---------------------------------------------------------------------------
# 界面文案会被去术语化重写（术语 → 白话），例如：
#   「纠错」      → 「改记录」
#   「未关 P0/P1」 → 「高优先级问题没关」
#   「逾期里程碑」 → 「里程碑逾期」
#   「个人事实清单」→ 「个人记录」
# 脚本一旦硬编码整句文案，文案一改就整段红，而功能其实没坏。
#
# 下面按**概念**给别名：断言时任一别名命中即可。
# 关键词要挑语义锚点（P0 / 里程碑 / 接手），不要挑整句文案。
WORDING_ALIASES: dict[str, tuple[str, ...]] = {
    "纠错": ("纠错", "改记录", "修改记录"),
    "未关高优先级": ("未关 P0/P1", "高优先级问题没关", "高优先级"),
    "逾期里程碑": ("逾期里程碑", "里程碑逾期", "逾期"),
    "停滞": ("停滞", "没动静", "停留"),
    "个人事实清单": ("个人事实清单", "个人记录"),
    "归属打回明细": ("归属打回明细", "归属打回", "打回明细"),
    "接手记录": ("接手记录", "接手过哪些项目"),
    "口径说明": ("口径说明", "用法说明", "说明"),
    "全部": ("全部",),
    # 以下是去术语化重写后新出现的说法，也给别名：
    # 「责任归属」→「该谁负责」；「被打回次数」→「被退回过几次」；
    # 「事件时间线」→「处理记录」；「泳道」→「分组方式」。
    "责任归属": ("责任归属", "该谁负责", "问题出在谁身上"),
    "被打回次数": ("被打回次数", "被退回过几次"),
    "事件时间线": ("事件时间线", "处理记录"),
    "分组方式": ("泳道", "分组方式"),
    "改时间": ("纠时间", "改时间", "改打回时间", "修改打回时间"),
    "改这条": ("纠错", "改这条", "改记录", "修改记录"),
}


def has_wording(text: str, concept: str) -> bool:
    """文本里是否出现该概念的任何一种说法。"""
    aliases = WORDING_ALIASES.get(concept, (concept,))
    return any(a in text for a in aliases)


def label_has(page, selector: str, concept: str) -> bool:
    """读元素文本，判断是否含该概念（按别名，不绑死文案）。"""
    try:
        text = page.locator(selector).inner_text()
    except Exception:
        return False
    return has_wording(text, concept)


def click_option(page, concept: str, last: bool = True) -> str:
    """在下拉里点某个概念对应的选项，返回命中的别名。

    2026-12-30：naive-ui 的 `.n-base-select-option` 换成 Reka 的
    `[role='option']`（YzSelect 的选项根元素就是 role=option）。

    找不到就抛 AssertionError —— 明确失败比静默点错选项好。
    """
    for alias in WORDING_ALIASES.get(concept, (concept,)):
        loc = page.locator(f'[role="option"]:has-text("{alias}")')
        if loc.count() > 0:
            (loc.last if last else loc.first).click()
            return alias
    raise AssertionError(f"下拉里找不到「{concept}」的任何一种说法")


# ---------------------------------------------------------------------------
# 滚动位置还原
# ---------------------------------------------------------------------------
# 2026-12-30：新外壳里 `[data-scroll-container]` 本身就是带 overflow:auto 的那个
# （`.yz-shell__scroll`），不再有 naive-ui 的 `.n-layout-scroll-container` 内层。
SCROLL_CONTAINER = "[data-scroll-container]"


def scroll_top_text(page) -> str | None:
    """取滚动容器视口顶部那条内容的文字（用来判断「看到的是不是同一批内容」）。

    为什么不能只看 scrollTop：内容在视口**上方**加载时会变高，
    浏览器为保持视口里的内容不动，把 scrollTop 同步抬高（实测 240 → 268，
    正好是内容增长的那 28px）。这时用户看到的仍是同一批内容 ——
    位置是对的，数值变了。

    所以判断「位置还原了没有」要看视口顶部的内容，不能只看数值。

    2026-12-30：新原语里大量内联 SVG（图标、select 箭头）都是**无文字的叶子
    节点**，且比文字更靠上 —— 原实现把 `<path>` 当成「视口顶行」，返回空串，
    断言 `top_before != ""` 直接挂。所以现在跳过 SVG 命名空间、只认
    有非空文字的叶子元素。
    """
    try:
        return page.evaluate(
            """(s)=>{
              const e=document.querySelector(s);
              if(!e) return null;
              const top=e.getBoundingClientRect().top;
              let best=null,bestD=Infinity;
              const SVG_NS='http://www.w3.org/2000/svg';
              for(const n of e.querySelectorAll('*')){
                if(n.namespaceURI===SVG_NS) continue;   // 图标不是「内容」
                const r=n.getBoundingClientRect();
                if(r.height===0||r.width===0) continue;
                if(n.children.length) continue;          // 只看叶子节点
                const txt=(n.textContent||'').replace(/\\s+/g,' ').trim();
                if(!txt) continue;                       // 空文字的叶子不算内容
                const d=r.top-top;
                if(d>=-2&&d<bestD){bestD=d;best=n;}
              }
              return best?best.textContent.replace(/\\s+/g,' ').trim():null;
            }""",
            SCROLL_CONTAINER,
        )
    except Exception:
        return None


def scroll_restore(page, target: int, timeout_ms: int = 6000) -> tuple[bool, int]:
    """等「返回后滚动位置还原」到位，返回 (是否还原, 最终 scrollTop)。

    **这个判据是像素，只适用于「按像素还原」的旧实现。**

    router.js 现在按**锚点**还原（把「同一条内容」放回视口顶），内容高度变了
    的话像素会差几像素，但用户看到的仍是同一批内容 —— 拿像素判会误报。
    判「位置还原了没有」请用 `wait_scroll_top`（比视口顶行内容）。

    为什么不能采样一次就断言：还原是异步的，router.js 的 afterEach 里
    用 requestAnimationFrame 轮询，等子组件首屏数据到位、容器能滚了才写
    scrollTop（内容区在 n-layout-content 里，不是 window，scrollBehavior 拿不到）。
    实测隔离下平均 0.22s 就能还原，但整套回归跑到这一步时前后台都忙，
    偶尔还没写完就被采样，读到 0。

    所以这里轮询到超时为止，而不是「等一个固定时长再采一次」，
    后者要么太慢，要么还是在跟竞态赌。
    """
    deadline = time.monotonic() + timeout_ms / 1000
    last = 0
    while True:
        last = page.evaluate(
            "() => { const el = document.querySelector('%s');"
            " return el ? el.scrollTop : -1; }" % SCROLL_CONTAINER
        )
        if abs(last - target) <= 5:
            return True, last
        if time.monotonic() >= deadline:
            return False, last
        page.wait_for_timeout(200)


def wait_scroll_top(page, want: str | None, timeout_ms: int = 8000) -> tuple[int, str | None]:
    """等「视口顶部那条内容」变成 want，返回 (最终 scrollTop, 视口顶行文字)。

    为什么按内容等而不是按像素等：router.js 按**锚点**还原 —— 把「同一条内容」
    放回视口顶，不受内容高度影响。所以「位置还原了没有」的唯一可靠判据是
    视口顶行的内容；scrollTop 数值会差几像素（内容上方长高时浏览器还会
    主动抬高 scrollTop 保持视口不动），拿它判会误报「没还原」。

    轮询而不是采样一次：还原是异步的（router.js 用 rAF 轮询到能滚到目标位置），
    子组件首屏数据还没到时容器高度是 0，滚不动。
    """
    deadline = time.monotonic() + timeout_ms / 1000
    while True:
        top = scroll_top_text(page)
        scroll_top = page.evaluate(
            "() => { const el = document.querySelector('%s');"
            " return el ? el.scrollTop : -1; }" % SCROLL_CONTAINER
        )
        if want is None or top == want:
            return scroll_top, top
        if time.monotonic() >= deadline:
            return scroll_top, top
        page.wait_for_timeout(200)



# ---------------------------------------------------------------------------
# 日期选择（2026-12-30：n-date-picker 的 input 没了）
# ---------------------------------------------------------------------------
# YzDatePicker 的触发器是 <button class="yz-date__trigger">，面板是 Reka 日历
# （Portal 里），**没有可 fill 的文本输入框** —— 旧脚本里
# `.ov-ms-date input` / `.corr-datetime input` / `.fu-due input` 这类断言全部失效。
# 日格上有 `data-value` 与 `data-reka-calendar-cell-trigger`。
# **data-value 的格式随模式变**：date 模式是 'YYYY-MM-DD'，datetime 模式是
# 'YYYY-MM-DDTHH:mm:ss'（带当前时分秒）。所以定位一律用**前缀匹配**
# `[data-value^="YYYY-MM-DD"]`，精确匹配在 datetime 模式下必然落空
# （实测踩过：报「日历里找不到 2026-12-18 这一格」）。
# 月份标题是 `.yz-cal__heading`（形如「2026年12月」），
# 翻月按钮是 `.yz-cal__nav`（aria-label 上一月 / 下一月）。
def pick_date(page, trigger, ymd: str, *, timeout_ms: int = 6000) -> None:
    """打开 trigger 指向的日期选择器，翻到 ymd 所在月并点那一天。

    trigger 是 Playwright Locator（指向 .yz-date__trigger 或包着它的元素）。
    ymd 形如 '2026-12-31'。

    翻月而不是直接点：Reka 的 CalendarRoot 默认不显示其它月份的日期
    （`disableDaysOutsideCurrentView`），跨月必须先翻。
    最多翻 24 次 —— 超出就是选错了元素或日期写错了，明确失败比死等好。
    """
    trigger.first.click()
    page.wait_for_selector(".yz-cal__heading", timeout=timeout_ms)
    year, month, day = (int(x) for x in ymd.split("-"))
    want = f"{year}年{month}月"

    for _ in range(24):
        heading = page.locator(".yz-cal__heading").first.inner_text().replace(" ", "")
        if heading == want:
            break
        # heading 形如「2026年12月」；比较年月大小决定翻哪个方向
        cur_y = int(heading.split("年")[0])
        cur_m = int(heading.split("年")[1].rstrip("月"))
        forward = (cur_y, cur_m) < (year, month)
        page.locator(
            '.yz-cal__nav[aria-label="下一月"]' if forward else '.yz-cal__nav[aria-label="上一月"]'
        ).first.click()
        page.wait_for_timeout(150)
    else:
        raise AssertionError(f"翻了 24 个月还没到 {want}（当前 {heading}）")

    cell = page.locator(
        f'[data-reka-calendar-cell-trigger][data-value^="{ymd}"]:not([data-outside-view])'
    )
    if not cell.count():
        raise AssertionError(f"日历里找不到 {ymd} 这一格")
    cell.first.click()
    page.wait_for_timeout(250)
    # 面板不一定自动收（datetime 模式要等「确定」），按 Esc 收掉，
    # 免得它盖住后面的按钮。
    page.keyboard.press("Escape")
    page.wait_for_timeout(150)


def date_trigger_text(page, selector: str) -> str:
    """读日期选择器触发器上显示的文字（判断当前选中的日期）。"""
    return page.locator(selector).first.inner_text().strip()


def pick_datetime(page, trigger, ymd_hm: str, *, timeout_ms: int = 6000) -> None:
    """datetime 模式：点 trigger → 选日期 → 填时分 → 点「确定」。

    ymd_hm 形如 '2026-12-18 09:15'。`pick_date` 末尾会按 Esc 收面板，
    但 datetime 模式的时间是**在面板里填的**，所以这里不用它，
    自己点完日格后填 `.yz-date__time-input`（第一个是小时，第二个是分钟）
    再点 `.yz-date__time-apply`。
    """
    ymd, hm = ymd_hm.split(" ")
    hour, minute = hm.split(":")
    trigger.first.click()
    page.wait_for_selector(".yz-cal__heading", timeout=timeout_ms)
    # 面板必须收在**它所在的那个弹窗**里（嵌套弹窗要认最近的那个，
    # 不能用 page.locator('.yz-modal').first —— 那可能拿到外层弹窗）。
    # 弹窗里的日历是就地展开的（position: static，撑开弹窗内容区），
    # 所以底边可以超过弹窗底 —— 那是内容区在滚，不是面板伸出去。
    # 真正要挡的是「面板跑到弹窗外面去」和「日历被裁掉」。
    geom = page.evaluate(
        """() => {
  const panel = document.querySelector('.yz-date__pop');
  if (!panel) return null;
  const host = panel.closest('.yz-modal');
  if (!host) return { host: false };
  const pr = panel.getBoundingClientRect();
  const hr = host.getBoundingClientRect();
  const cal = panel.querySelector('.yz-cal');
  const wrapper = panel.closest('[data-reka-popper-content-wrapper]');
  return {
    host: true,
    position: wrapper ? getComputedStyle(wrapper).position : null,
    panelTop: Math.round(pr.top),
    panelBottom: Math.round(pr.bottom),
    hostTop: Math.round(hr.top),
    hostBottom: Math.round(hr.bottom),
    calScrollH: cal ? cal.scrollHeight : null,
    calClientH: cal ? Math.round(cal.clientHeight) : null,
    dayCount: panel.querySelectorAll('[data-reka-calendar-cell-trigger]').length,
  };
}"""
    )
    if geom and geom.get("host"):
        assert geom["panelTop"] >= geom["hostTop"] - 2, (
            f"日期面板跑到弹窗外了（面板顶 {geom['panelTop']} < 弹窗顶 {geom['hostTop']}）"
        )
        if geom.get("position") != "static":
            # 浮层形态要完全收在弹窗里；就地展开时内容区会滚，不受这条约束。
            assert geom["panelBottom"] <= geom["hostBottom"] + 2, (
                f"日期面板伸出弹窗了（面板底 {geom['panelBottom']} > 弹窗底 {geom['hostBottom']}）"
            )
    year, month, day = (int(x) for x in ymd.split("-"))
    want = f"{year}年{month}月"

    for _ in range(24):
        heading = page.locator(".yz-cal__heading").first.inner_text().replace(" ", "")
        if heading == want:
            break
        cur_y = int(heading.split("年")[0])
        cur_m = int(heading.split("年")[1].rstrip("月"))
        forward = (cur_y, cur_m) < (year, month)
        page.locator(
            '.yz-cal__nav[aria-label="下一月"]' if forward else '.yz-cal__nav[aria-label="上一月"]'
        ).first.click()
        page.wait_for_timeout(150)
    else:
        raise AssertionError(f"翻了 24 个月还没到 {want}（当前 {heading}）")

    cell = page.locator(
        f'[data-reka-calendar-cell-trigger][data-value^="{ymd}"]:not([data-outside-view])'
    )
    if not cell.count():
        raise AssertionError(f"日历里找不到 {ymd} 这一格")
    cell.first.click()
    page.wait_for_timeout(200)

    # 时间输入框在面板底部（CalendarRoot 之后），点完日格才会渲染出来
    inputs = page.locator(".yz-date__time-input")
    if inputs.count() >= 2:
        inputs.nth(0).fill(str(int(hour)))
        inputs.nth(1).fill(str(int(minute)))
        page.locator(".yz-date__time-apply").first.click()
    page.wait_for_timeout(250)
    page.keyboard.press("Escape")
    page.wait_for_timeout(150)


# ---------------------------------------------------------------------------
# 读下拉触发器上的文字（2026-12-30：filterable 的触发器是 <input>）
# ---------------------------------------------------------------------------
# YzSelect 有两条渲染路径，触发器元素不同：
#   - 不可筛选：`<button role="combobox" class="yz-select__trigger">`，
#     选中项文字在 innerText（`.yz-select__label`）。
#   - 可筛选（filterable）：`<input role="combobox" class="yz-select__search">`，
#     选中值在 **value 属性**里；`innerText` 对 <input> 恒为空。
# 所以不能一律 `inner_text()` —— filterable 的下拉会读到空串。
def select_text(locator) -> str:
    """读一个 YzSelect 触发器当前显示的文字（两种渲染路径都认）。"""
    return locator.first.evaluate(
        """el => {
            if (el.tagName === 'INPUT') return (el.value || '').trim()
            return (el.innerText || '').trim()
        }"""
    )


# ---------------------------------------------------------------------------
# 在表格行里找操作按钮（2026-12-31：表格的操作列用了 fixed="right"）
# ---------------------------------------------------------------------------
# vxe 的固定列会**把行渲染两份**：主表一份（没有固定列的单元格）、
# 固定区一份（只有固定列的单元格）。两份行带**同一个 rowid**。
#
# 所以 `.vxe-body--row` + has_text=标题 只会命中主表那份 ——
# 那份里没有「编辑」按钮（按钮在固定区那份里）。
# 直觉写法 row.locator("button", has_text="编辑") 会一直等到超时。
def row_action(page, text: str, action: str = "编辑", timeout_ms: int = 10000):
    """找到「文字含 text 的那一行」对应的操作按钮。

    先按文字定位主表的行 → 取它的 rowid → 再在固定区里按同一 rowid 找按钮。
    没有固定列的表（普通表）直接就在那一行里，按钮照样能取到。
    """
    row = page.locator(".vxe-body--row", has_text=text).first
    row.wait_for(state="visible", timeout=timeout_ms)
    rowid = row.get_attribute("rowid")
    if not rowid:
        # 没有 rowid（不是 vxe 的表）：按钮就在这一行里
        return row.locator("button", has_text=action).first
    # 固定区那份行：同一个 rowid，只含固定列的单元格
    fixed = page.locator(f'.vxe-body--row[rowid="{rowid}"]').last
    btn = fixed.locator("button", has_text=action).first
    if btn.count() == 0:
        # 没有固定列的表：按钮就在主表那一行里
        btn = row.locator("button", has_text=action).first
    btn.wait_for(state="visible", timeout=timeout_ms)
    return btn


def row_count(page) -> int:
    """表格的数据行数（按 rowid 去重）。

    用了 fixed="right" 的表，vxe 会把行渲染两份（主表 + 固定区，同一个 rowid），
    直接 `.vxe-body--row` 计数会翻倍 —— 「>= 2」变成假绿（1 行也算 2 行），
    「== 2」会误红。按 rowid 去重才是真的行数。
    """
    rows = page.locator(".vxe-body--row")
    seen: set[str] = set()
    for i in range(rows.count()):
        key = rows.nth(i).get_attribute("rowid") or f"#{i}"
        seen.add(key)
    return len(seen)


