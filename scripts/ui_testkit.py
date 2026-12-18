"""UI 全功能回归共用的小工具：断言记账、接口直连、身份切换。

单独放一个文件是因为 ui_full_regression.py 已经 500+ 行，
再往里堆 helper 会越过工作守则的 500 行上限。
"""

from __future__ import annotations

import json
import urllib.request

UI = "http://127.0.0.1:5173"
API = "http://127.0.0.1:18000"

passed: list[str] = []
failed: list[str] = []


def ok(cond: bool, msg: str) -> None:
    if cond:
        passed.append(msg)
        print(f"  \u2705 {msg}")
    else:
        failed.append(msg)
        print(f"  \u274c {msg}")


def api(path: str, uid: str, method: str = "GET", body=None):
    """直连后端读回数据，用于确认界面操作真的落库（不只看界面变没变）。"""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{API}{path}", data=data, method=method, headers={"X-User-Id": uid}
    )
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def as_user(page, uid: str, path: str = "/projects") -> None:
    """带上身份打开页面。

    不能直接 goto 业务页再写 localStorage：未登录会先被路由守卫送去 /login，
    所以先落到公开的 /login 写身份，再进目标页。
    """
    page.goto(f"{UI}/login")
    page.evaluate("(u) => localStorage.setItem('pmtool_user_id', u)", uid)
    page.goto(f"{UI}{path}")
    page.reload()
    page.wait_for_timeout(1300)


def switch_to(page, uid: str) -> None:
    """切身份并重载当前页（权限不同：判打回要 qa/lead，开始处理要被指派研发）。"""
    page.evaluate("(u) => localStorage.setItem('pmtool_user_id', u)", uid)
    page.reload()
    page.wait_for_timeout(1300)


def toast_text(page) -> str:
    return " | ".join(
        m.inner_text().replace("\n", " ") for m in page.locator(".n-message").all()
    )
