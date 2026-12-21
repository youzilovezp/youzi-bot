"""mock 飞书登录的端到端验证（不依赖浏览器）。

为什么用 HTTP 而不是 Playwright：本仓库的 UI 回归已经在浏览器层面覆盖了
「点按钮 → 跳授权 → 回工作台」，这里专门盯**认证契约**，用纯 HTTP 更稳、
不受浏览器/沙箱影响，也能在 CI 上跑。

覆盖三件事：
1. 不带 as_user 的 mock 登录落到 admin —— 早先的 bug：mock 后端硬编码
   `mock-open-id`，而库里 admin 的 open_id 是别的值，回调按 open_id 查
   白名单必然 403。修法是按**用户 id** 落位，不再依赖任何 open_id 字面量。
2. 登录失败不再吐裸 JSON —— 浏览器看到 `{"detail": "..."}` 只会懵，
   现在 302 到 /login?login_error=...，由前端渲染。
3. 前端 Login.vue 会读取并渲染 login_error。

用法：需要先起一个后端（默认 127.0.0.1:18000），再跑：
    .venv/bin/python scripts/ui_login_flow_test.py
环境变量 PMTOOL_LOGIN_API 可覆盖后端地址。
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar

API = os.environ.get("PMTOOL_LOGIN_API", "http://127.0.0.1:18000").rstrip("/")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36"
)

failures = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        failures.append(name)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """不跟随重定向 —— 我们要检查 Location 头本身。"""

    def redirect_request(self, *args, **kwargs):
        return None


def request(url, *, headers=None, redirect=True, opener=None):
    req = urllib.request.Request(url, headers=headers or {})
    if opener is not None:
        op = opener
    elif redirect:
        op = urllib.request.build_opener()
    else:
        op = urllib.request.build_opener(NoRedirect)
    try:
        with op.open(req, timeout=15) as resp:
            return resp.status, resp.headers, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read().decode("utf-8", "replace")


def main():
    print("[1] mock 飞书登录落到 admin（原来 403）")
    jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    mode_status, _, mode_body = request(f"{API}/api/auth/mode")
    is_mock = False
    if mode_status == 200:
        try:
            is_mock = bool(json.loads(mode_body).get("mock"))
        except json.JSONDecodeError:
            pass
    print(f"    后端模式：{'mock' if is_mock else '真实飞书'}")
    if not is_mock:
        # 真实飞书模式下 authorize_url 指向 accounts.feishu.cn，浏览器跳转后
        # 由飞书回传 code —— 这里拿不到 code，mock 契约无法验证。
        # 这不是失败，是模式不同：只跑与模式无关的两项通用契约。
        print("    跳过 mock 契约断言（真实飞书模式），只验证 [2][3] 两项通用契约")
        return check_common_contract()

    status, _, body = request(
        f"{API}/api/auth/feishu/login",
        headers={"Referer": "http://localhost:5173/login", "Accept": "application/json"},
        opener=opener,
    )
    check("login 端点返回 200 JSON", status == 200, f"status={status} body={body[:80]}")
    if status != 200:
        return 1
    payload = json.loads(body)
    authorize_url = payload.get("authorize_url", "")
    state = payload.get("state", "")
    check("authorize_url 指向 mock callback", "callback" in authorize_url, authorize_url)
    check("带回 state", bool(state), state)

    qs = urllib.parse.parse_qs(urllib.parse.urlparse(authorize_url).query)
    code = (qs.get("code") or [""])[0]
    check("authorize_url 带回 code", bool(code), authorize_url)
    if not code or not state:
        return 1

    status, headers, text = request(
        f"{API}/api/auth/feishu/callback?code={urllib.parse.quote(code)}"
        f"&state={urllib.parse.quote(state)}",
        headers={"Accept": "text/html", "User-Agent": BROWSER_UA},
        redirect=False,
        opener=opener,
    )
    check("callback 不再 403", status in (200, 302, 303), f"status={status} body={text[:100]}")
    if status in (302, 303):
        target = headers.get("Location", "")
        check("callback 302 回前端", "localhost:5173" in target or "/projects" in target, target)
        check("成功时不带 login_error", "login_error" not in target, target)

    s2, _, me = request(f"{API}/api/auth/me", opener=opener)
    check(
        "会话已建立（/api/auth/me 返回姓名与角色）",
        s2 == 200 and '"name"' in me and '"role"' in me,
        me[:160],
    )

    # 第 [2][3] 组（失败重定向契约 + 前端渲染 login_error）与登录模式无关，
    # mock 模式也要跑。之前这里只打了一行请求就结束，check_common_contract()
    # 从没被调用 —— 于是「登录失败不再吐裸 JSON」这条契约在 mock 模式下
    # 一次都没被执行过（真实飞书模式才会跑），缺口就一直没人看见。
    return check_common_contract()


def check_common_contract():
    """与登录模式无关的两项：错误不吐裸 JSON、前端渲染 login_error。"""
    print("\n[2] 登录失败不再吐裸 JSON")
    # Referer 要带飞书授权页的域名：真实浏览器从 accounts.feishu.cn 回跳到
    # 回调接口时，Referer 就是飞书授权页。少了这个头，后端就拿不到
    # 「误把飞书官网当前端 origin」的触发条件，测不出那个 bug。
    status, headers, text = request(
        f"{API}/api/auth/feishu/callback?code=bogus-never-issued&state=bogus-state",
        headers={
            "Accept": "text/html",
            "User-Agent": BROWSER_UA,
            "Referer": "https://accounts.feishu.cn/open-apis/authen/v1/index",
        },
        redirect=False,
    )
    if status in (302, 303):
        target = headers.get("Location", "")
        check("失败重定向到 /login?login_error=", "login_error=" in target, target)
        msg = urllib.parse.parse_qs(urllib.parse.urlparse(target).query).get("login_error", [""])[0]
        check("错误原因通过 query 传递", bool(msg), msg)
        # 重定向必须落在**自家** origin 上。之前用回调请求的 Referer 推断 origin，
        # 而回调的 Referer 是飞书授权页（accounts.feishu.cn）—— 于是用户被送到
        # 飞书官网的 /login?login_error=...，在别人的网站上看到「登录状态已失效」。
        # 只查 "login_error=" 是抓不到的：飞书官网那个 URL 也带这个参数。
        host = urllib.parse.urlparse(target).netloc
        own = urllib.parse.urlparse(API).netloc
        check(
            "失败重定向留在自家 origin（不是飞书官网）",
            host in ("", own),
            f"跳到了 {host or '(相对路径)'}，自家是 {own}",
        )
    elif status == 200:
        check("失败返回可读页面而非裸 JSON", "<html" in text.lower(), text[:80])
    else:
        check("失败是重定向或可读页面", False, f"status={status} body={text[:100]}")

    print("\n[3] 前端 Login.vue 渲染 login_error")
    src = open(os.path.join(ROOT, "frontend", "src", "views", "Login.vue"), encoding="utf-8").read()
    check("Login.vue 读取 login_error 参数", "login_error" in src)
    check("有错误提示元素", "login-error" in src)

    print()
    if failures:
        print(f"✗ 失败 {len(failures)} 项：" + "、".join(failures))
        return 1
    print("✓ 登录流程验证通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
