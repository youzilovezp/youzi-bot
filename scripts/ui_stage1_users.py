#!/usr/bin/env python3
"""阶段 1 验证：人员管理（建号 / 改角色 / 停用启用 / 重置密码 / 人员列表）。

对应 stage1-users 的契约：
    后端 5 个新接口有 pytest 覆盖；前端 Users.vue 能建号、改角色、停用、
    重置密码；浏览器实测点完能在列表看到。

验证方式：真实 Chromium 点界面 → 直连后端查库确认落库。
登录走**真实账号密码**（不是 X-User-Id 旁路）。
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_testkit import expand_password_form, reset_db as reset_db_shared, seed_path, suppress_onboarding  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402
from ui_browser import launch_browser  # noqa: E402

# 端口可覆盖：本机可能有别的验证占着 18000/5173，抢端口会让它把自己的后端
# 顶掉（表现为 401 / 「open_id 不在白名单」）。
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


def api(path: str, cookie: str | None = None, method: str = "GET", body=None):
    """直连后端读回数据，确认界面操作真的落库。"""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(f"{API}{path}", data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def session_cookie(page) -> str:
    """从浏览器里取会话 Cookie，拼成请求头用的字符串。"""
    return "; ".join(f"{c['name']}={c['value']}" for c in page.context.cookies())


def login(page, username: str, password: str) -> None:
    suppress_onboarding(page)
    page.goto(f"{UI}/login")
    expand_password_form(page)
    page.locator("#login-username").fill(username)
    page.locator("#login-password").fill(password)
    page.locator("#login-password-submit").click()
    # 等真的离开登录页，而不是固定睡 1200ms：串行回归里机器忙的时候
    # 登录跳转没走完，下一句「登录成功」就误判成失败（实测偶发）。
    # 但**登录失败也要能返回**（脚本后面故意用停用账号/旧密码登录，断言「登录被拒」），
    # 所以两个条件谁先到算谁：跳走 = 成功，页面上出现错误提示 = 失败。
    page.wait_for_function(
        """() => !location.pathname.startsWith('/login')
                 || !!document.querySelector('.login-error, .yz-input--error')""",
        timeout=20000,
    )


def toast_text(page) -> str:
    return " | ".join(
        m.inner_text().replace("\n", " ") for m in page.locator("li.yz-toast").all()
    )


def close_modals(page) -> None:
    """关掉可能残留的 modal（遮罩会拦截点击）。"""
    for _ in range(4):
        if page.locator(".yz-modal").count() == 0:
            return
        # 先试 Escape（n-modal 的 mask-closable=false 时 Escape 仍然有效）
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        if page.locator(".yz-modal").count() == 0:
            return
        # 不行就点「取消」按钮
        cancel = page.locator(".yz-modal button", has_text="取消")
        if cancel.count():
            cancel.first.click()
        else:
            page.locator(".yz-modal").first.click(
                position={"x": 5, "y": 5}, force=True
            )
        page.wait_for_timeout(400)


def reset_db() -> None:
    """重建数据库 + 重启服务（用 ui_full 的种子：账号都有密码）。

    ui_seed.py 的种子用户没有密码（只能飞书 mock 登录），本脚本要测
    真实账号密码链路，所以必须用 ui_full 的种子。
    """
    reset_db_shared()


def main() -> int:
    reset_db()
    seed_file = seed_path()
    with open(seed_file) as f:
        seed = json.load(f)
    accounts = seed["accounts"]

    new_username = f"t12_u{int(time.time()) % 100000}"
    new_password = "newuser123"
    new_feishu = f"ou_t12_{int(time.time()) % 100000}"

    with sync_playwright() as p:
        browser = launch_browser(p)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---------------------------------------------------------------
        print("\n[1] lead 登录并进入人员页")
        login(page, accounts["lead"]["username"], accounts["lead"]["password"])
        ok("/login" not in page.url, f"lead 登录成功（{page.url}）")

        page.goto(f"{UI}/users")
        page.wait_for_timeout(1200)
        ok("/users" in page.url, "能打开 /users")
        ok(page.locator("h2", has_text="人员").count() >= 1, "人员页有标题")
        # 菜单里也有入口
        ok(
            page.locator(".yz-nav-item", has_text="人员").count() >= 1,
            "主导航有「人员」入口",
        )

        # ---------------------------------------------------------------
        print("\n[2] 建号")
        close_modals(page)
        page.locator("button", has_text="新建账号").first.click()
        page.wait_for_timeout(400)
        page.locator("#new-name").fill("测试新人")
        page.locator("#new-username").fill(new_username)
        page.locator("#new-password").fill(new_password)
        page.locator("#new-feishu").fill(new_feishu)
        # 角色选 qa（角色文案 2026-12-24 改造后是「测试」，旧文案「验收」已不存在）
        page.locator('[aria-label="新建角色"]').click()
        page.wait_for_timeout(300)
        page.locator('[role=option]', has_text="测试").first.click()
        page.wait_for_timeout(200)
        page.locator('[role=dialog] button', has_text="开好账号").first.click()
        page.wait_for_timeout(1200)

        ok("已建好账号" in toast_text(page), f"建号成功提示（{toast_text(page)}）")
        ok(
            page.locator("td", has_text=new_username).count() >= 1,
            "列表里能看到新账号",
        )

        # 落库确认
        cookie = session_cookie(page)
        rows = api("/api/admin/users?include_inactive=true", cookie)
        found = next((r for r in rows if r["username"] == new_username), None)
        ok(found is not None, "后端能查到新建的账号")
        ok(found and found["role"] == "qa", f"角色存成 qa（实际 {found and found['role']}）")
        ok(found and found["name"] == "测试新人", "姓名存对")
        ok(
            found and found.get("feishu_open_id") == new_feishu,
            f"建号时填的飞书 open_id 落库了（实际 {found and found.get('feishu_open_id')}）",
        )
        ok(
            page.locator("tr", has=page.locator("td", has_text=new_username))
            .first.locator("td", has_text="已绑定").count() >= 1,
            "人员表「飞书」列显示已绑定",
        )

        # ---------------------------------------------------------------
        print("\n[3] 新账号能用密码登录")
        ctx2 = browser.new_context(viewport={"width": 1280, "height": 800})
        page2 = ctx2.new_page()
        login(page2, new_username, new_password)
        ok("/login" not in page2.url, f"新建的号能登录（{page2.url}）")
        me = api("/api/auth/me", session_cookie(page2))
        ok(me and me.get("name") == "测试新人", f"登录的是新建的号（{me}）")
        ctx2.close()

        # ---------------------------------------------------------------
        print("\n[4] 改角色")
        close_modals(page)
        row = page.locator("tr", has=page.locator("td", has_text=new_username)).first
        row.locator("button", has_text="改信息").click()
        page.wait_for_timeout(400)
        page.locator('[aria-label="修改角色"]').click()
        page.wait_for_timeout(300)
        page.locator('[role=option]', has_text="研发").first.click()
        page.wait_for_timeout(200)
        page.locator('[role=dialog] button', has_text="保存").first.click()
        page.wait_for_timeout(1200)

        ok("已保存" in toast_text(page), f"改角色成功提示（{toast_text(page)}）")
        rows = api("/api/admin/users?include_inactive=true", cookie)
        found = next((r for r in rows if r["username"] == new_username), None)
        ok(found and found["role"] == "dev", f"角色已改成 dev（实际 {found and found['role']}）")

        # ---------------------------------------------------------------
        print("\n[4b] 绑定 / 解绑飞书 open_id")
        close_modals(page)
        row = page.locator("tr", has=page.locator("td", has_text=new_username)).first
        row.locator("button", has_text="改信息").click()
        page.wait_for_timeout(400)
        prefill = page.locator("#edit-feishu").input_value()
        ok(prefill == new_feishu, f"改信息弹窗预填了当前 open_id（{prefill}）")
        # 清空 = 解绑
        page.locator("#edit-feishu").fill("")
        page.locator('[role=dialog] button', has_text="保存").first.click()
        page.wait_for_timeout(1200)
        rows = api("/api/admin/users?include_inactive=true", cookie)
        found = next((r for r in rows if r["username"] == new_username), None)
        ok(
            found and not found.get("feishu_open_id"),
            f"清空后 open_id 从库里解绑（实际 {found and found.get('feishu_open_id')}）",
        )
        row = page.locator("tr", has=page.locator("td", has_text=new_username)).first
        ok(
            row.locator("td", has_text="未绑定").count() >= 1,
            "人员表「飞书」列显示未绑定",
        )

        # 再绑回去
        close_modals(page)
        row.locator("button", has_text="改信息").click()
        page.wait_for_timeout(400)
        page.locator("#edit-feishu").fill(new_feishu)
        page.locator('[role=dialog] button', has_text="保存").first.click()
        page.wait_for_timeout(1200)
        rows = api("/api/admin/users?include_inactive=true", cookie)
        found = next((r for r in rows if r["username"] == new_username), None)
        ok(
            found and found.get("feishu_open_id") == new_feishu,
            f"改信息能重新绑定 open_id（实际 {found and found.get('feishu_open_id')}）",
        )

        # ---------------------------------------------------------------
        print("\n[5] 停用")
        close_modals(page)
        row = page.locator("tr", has=page.locator("td", has_text=new_username)).first
        row.locator("button", has_text="停用").click()
        page.wait_for_timeout(500)
        # 确认弹窗
        ok(page.locator('[role=alertdialog]').count() >= 1, "停用有确认弹窗")
        page.locator('[role=alertdialog] button', has_text="停用").last.click()
        page.wait_for_timeout(1200)

        rows = api("/api/admin/users?include_inactive=true", cookie)
        found = next((r for r in rows if r["username"] == new_username), None)
        ok(found and found["active"] is False, "后端已停用")

        # 停用后无法登录
        ctx3 = browser.new_context(viewport={"width": 1280, "height": 800})
        page3 = ctx3.new_page()
        login(page3, new_username, new_password)
        ok("/login" in page3.url, "停用后登录被拒")
        ctx3.close()

        # 默认列表不含停用的人
        rows_active = api("/api/admin/users", cookie)
        ok(
            all(r["username"] != new_username for r in rows_active),
            "默认列表不含停用的人",
        )
        # 勾上「显示已停用」后能看到
        close_modals(page)
        page.locator('[aria-label="显示已停用"]').click()
        page.wait_for_timeout(1000)
        ok(
            page.locator("td", has_text=new_username).count() >= 1,
            "勾了「显示已停用」后列表能看到",
        )

        # ---------------------------------------------------------------
        print("\n[6] 启用")
        close_modals(page)
        row = page.locator("tr", has=page.locator("td", has_text=new_username)).first
        row.locator("button", has_text="启用").click()
        page.wait_for_timeout(500)
        page.locator('[role=alertdialog] button', has_text="启用").last.click()
        page.wait_for_timeout(1200)

        rows = api("/api/admin/users?include_inactive=true", cookie)
        found = next((r for r in rows if r["username"] == new_username), None)
        ok(found and found["active"] is True, "后端已启用")

        # ---------------------------------------------------------------
        print("\n[7] 重置密码")
        close_modals(page)
        row = page.locator("tr", has=page.locator("td", has_text=new_username)).first
        row.locator("button", has_text="重置密码").click()
        page.wait_for_timeout(400)
        page.locator("#reset-password").fill("resetpass456")
        page.locator('[role=dialog] button', has_text="重置密码").first.click()
        page.wait_for_timeout(1200)

        ok("已重置" in toast_text(page), f"重置密码成功提示（{toast_text(page)}）")
        ctx4 = browser.new_context(viewport={"width": 1280, "height": 800})
        page4 = ctx4.new_page()
        login(page4, new_username, "resetpass456")
        ok("/login" not in page4.url, "新密码能登录")
        ctx4.close()
        ctx5 = browser.new_context(viewport={"width": 1280, "height": 800})
        page5 = ctx5.new_page()
        login(page5, new_username, new_password)
        ok("/login" in page5.url, "旧密码不能登录")
        ctx5.close()

        # ---------------------------------------------------------------
        print("\n[8] 非 lead 看不到管理能力（菜单入口与页面都挡住）")
        ctx6 = browser.new_context(viewport={"width": 1280, "height": 800})
        page6 = ctx6.new_page()
        login(page6, accounts["pm"]["username"], accounts["pm"]["password"])
        pm_cookie = session_cookie(page6)
        # 菜单里不该有「人员」入口
        page6.goto(f"{UI}/projects")
        page6.wait_for_timeout(1200)
        menu_items = [t.strip() for t in page6.locator(".yz-nav-item").all_inner_texts()]
        ok("人员" not in menu_items, f"PM 侧栏没有「人员」入口（{menu_items}）")
        # 直接敲地址进页面，也只看到权限提示，看不到「新建账号」
        page6.goto(f"{UI}/users")
        page6.wait_for_timeout(1200)
        body6 = page6.locator("body").inner_text()
        ok(
            "只有管理员" in body6 or "没有这个权限" in body6,
            "PM 进人员页被告知没有权限",
        )
        ok(
            page6.locator("button", has_text="新建账号").count() == 0,
            "PM 在人员页看不到「新建账号」按钮",
        )
        # 后端写接口仍然拒（绕过界面直接调也要被拒）。
        # session_cookie 返回的已经是完整的 Cookie 头，不能再加
        # pmtool_session= 前缀，否则变成 pmtool_session=pmtool_session=...，
        # 后端认不出会话，测到的是 401 而不是这里要验的 403。
        try:
            api(
                "/api/admin/users",
                pm_cookie,
                "POST",
                {
                    "name": "PM建号",
                    "username": "pm_made_user",
                    "password": "pmmade123",
                    "role": "qa",
                },
            )
            ok(False, "PM 建号后端应该 403，实际放行了")
        except urllib.error.HTTPError as e:
            ok(e.code == 403, f"PM 直接调建号接口被拒（实际 {e.code}）")
        # 没落库
        rows = api("/api/admin/users?include_inactive=true", pm_cookie)
        ok(
            all(r["username"] != "pm_made_user" for r in rows),
            "PM 建号没落库",
        )
        ctx6.close()

        # ---------------------------------------------------------------
        print("\n[9] 无 JS 报错")
        ok(not errors, f"页面无 JS 异常（{errors[:3]}）")

        browser.close()

    print(f"\n通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  ❌ {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
