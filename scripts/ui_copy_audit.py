#!/usr/bin/env python3
"""人话改写后的浏览器取证：逐页截图 + 术语残留扫描。

为什么要有这个脚本：
界面文案改成白话之后，光看代码看不出「界面上到底还剩多少黑话」，
也不知道改完有没有把页面改坏。这个脚本对着真浏览器：
  1. 逐页截图，人工过一眼；
  2. 把整页可见文本抓出来，扫术语残留（口径 / 派生 / lead / 字段名 / 文档编号）；
  3. 顺带查横向溢出与控制台错误。

用法（对着已在跑的栈）：
    PMTOOL_UI=http://127.0.0.1:5173 PMTOOL_API=http://127.0.0.1:18000 \
        python3 scripts/ui_copy_audit.py
"""
from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import suppress_onboarding  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5173")
OUT = os.environ.get("PMTOOL_SHOT_DIR", "/tmp/pmtool_copy_shots")

# 不该出现在界面上的东西。
# 每条都给理由：术语 / 字段名 / 文档编号 / 开发者口吻。
BANNED = [
    ("口径", "内部术语：数据口径"),
    ("派生", "内部术语：派生值"),
    ("业绩字段", "内部术语"),
    ("终态", "状态机术语"),
    ("泳道", "敏捷黑话"),
    ("lead", "角色代码，界面上应写「管理员」"),
    ("Lead", "角色代码，界面上应写「管理员」"),
    ("查看事实清单", "内部术语：个人层事实清单"),
    ("建号", "内部叫法：界面上说「新建账号」"),
    ("事实清单", "内部术语：个人层事实清单"),
    ("resolved_at", "数据库字段名"),
    ("verified_at", "数据库字段名"),
    ("origin_assignment_id", "数据库字段名"),
    ("rejection_id", "数据库字段名"),
    ("follow_up", "数据库字段名"),
    ("round_no", "数据库字段名"),
    ("severity", "数据库字段名"),
    ("docs/", "内部文档路径"),
    ("§", "内部文档章节号"),
    ("无权", "开发者口吻：权限错误"),
    ("已到终态", "状态机术语"),
    ("事实清单", "内部术语：个人层事实清单"),
]

PAGES = [
    ("/projects", "项目"),
    ("/defects", "缺陷"),
    ("/board", "看板"),
    ("/metrics", "度量"),
    # 2026-12-24：「改记录」没有独立页了（纠错在工单详情弹窗里）
    ("/notifications", "通知"),
    ("/users", "人员"),
    ("/settings", "设置"),
]


def login(page) -> None:
    page.goto(f"{UI}/login")
    page.wait_for_timeout(800)
    # 账号密码表单默认收起，先展开
    toggle = page.locator("button", has_text="账号密码登录")
    if toggle.count() and toggle.first.is_visible():
        toggle.first.click()
        page.wait_for_timeout(400)
    page.locator("#login-username").fill("admin")
    page.locator("#login-password").fill("admin")
    page.locator("#login-password-submit").click()
    page.wait_for_timeout(1500)


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    findings: list[str] = []
    errors: list[str] = []

    with sync_playwright() as p:
        browser = launch_browser(p)
        ctx = browser.new_context(viewport={"width": 1440, "height": 950})
        suppress_onboarding(ctx)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        def _on_console(m):
            # 未登录探测 /api/auth/me 会回 401，前端靠它判断登录态 ——
            # 这是预期行为，不是错误。全仓「无 console error」的检查不该
            # 被这个挡下来，否则每次跑都红。
            if m.type != "error":
                return
            text = m.text[:160]
            if "401" in text and "Unauthorized" in text:
                return
            errors.append(f"console: {text}")

        page.on("console", _on_console)

        login(page)

        for path, name in PAGES:
            page.goto(f"{UI}{path}")
            page.wait_for_timeout(1600)
            text = page.locator("body").inner_text()
            page.screenshot(path=f"{OUT}/{name}.png", full_page=False)

            for bad, why in BANNED:
                if bad in text:
                    findings.append(f"{path}: 出现「{bad}」（{why}）")

            overflow = page.evaluate(
                "() => ({doc: document.documentElement.scrollWidth,"
                " win: window.innerWidth})"
            )
            if overflow["doc"] > overflow["win"] + 1:
                findings.append(
                    f"{path}: 横向溢出 {overflow['doc']} > {overflow['win']}"
                )

            print(f"  ✓ {path:14s} 截图 {name}.png  文本 {len(text)} 字")

        browser.close()

    print("\n=== 术语残留 ===")
    if findings:
        for f in findings:
            print(f"  ❌ {f}")
    else:
        print("  ✅ 没有术语残留、没有横向溢出")

    print("\n=== 控制台错误 ===")
    if errors:
        for e in errors[:10]:
            print(f"  ❌ {e}")
    else:
        print("  ✅ 无控制台错误")

    with open(f"{OUT}/report.json", "w") as f:
        json.dump({"findings": findings, "errors": errors}, f, ensure_ascii=False, indent=2)

    return 1 if (findings or errors) else 0


if __name__ == "__main__":
    sys.exit(main())
