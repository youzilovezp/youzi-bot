#!/usr/bin/env python3
"""新手引导回归：自动弹出 / 5 步走完 / 跳过 / 设置里开关与重播 / 窄屏回退。

对着已起好、已播种的栈跑（隔离启动器会做好）：
    bash scripts/ui_verify_isolated.sh ui_onboarding_test.py

覆盖：
  - 第一次登录自动弹出，欢迎页有可访问的 dialog 语义、焦点落在卡片里
  - 5 步顺序：欢迎 → 导航 → 当前页面 → 用法说明/设置 → 完成
  - 第 2 步高亮侧栏，第 3 步高亮页面标题（聚光圈真的框住目标）
  - 上一步 / 跳过引导 / Esc / ← → 键盘翻页
  - 看完或跳过后刷新不再自动弹（localStorage 记下「已看过」）
  - 设置页「新手引导」开关：非管理员也能看到；关掉后不再自动弹；
    重开时立刻播放；「重新播放引导」随时可重播
  - 管理员同样能看到这个开关
  - 窄屏（侧栏收起）时目标不可见 → 卡片居中、流程照走、不抛错
  - 引导文案不带内部术语
"""

from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import UI, expand_password_form, failed, load_accounts, ok, passed  # noqa: E402

BANNED = ("口径", "派生", "终态", "泳道", "lead", "Lead", "业绩字段")

SEEN = "pmtool_onboarding_seen"
ENABLED = "pmtool_onboarding_enabled"


def login_fresh(ctx, account: dict):
    """新浏览器上下文里用账号密码登录，并清掉本地引导偏好（模拟第一次来）。"""
    page = ctx.new_page()
    errors: list[str] = []
    page.on(
        "console",
        lambda m: errors.append(m.text[:160])
        if m.type == "error" and "401" not in m.text
        else None,
    )
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.goto(f"{UI}/login")
    page.wait_for_timeout(500)
    page.evaluate(
        """() => {
            localStorage.removeItem('pmtool_onboarding_seen');
            localStorage.removeItem('pmtool_onboarding_enabled');
        }"""
    )
    expand_password_form(page)
    page.locator("#login-username").fill(account["username"])
    page.locator("#login-password").fill(account["password"])
    page.locator("#login-password-submit").click()
    page.wait_for_function("() => !location.pathname.includes('/login')", timeout=15000)
    return page, errors


def wait_tour(page) -> None:
    page.wait_for_selector(".tour-card--shown", state="visible", timeout=8000)
    page.wait_for_timeout(150)


def step_text(page) -> str:
    return page.locator(".tour-step").inner_text().strip()


def title_text(page) -> str:
    return page.locator("#tour-title").inner_text().strip()


def body_text(page) -> str:
    return page.locator("#tour-body").inner_text().strip()


def click_primary(page) -> None:
    page.locator(".tour-card .n-button--primary-type").first.click()
    page.wait_for_timeout(250)


def check_desktop_flow(browser, accounts) -> None:
    print("\n### 1. 非管理员首次登录：自动弹出 → 5 步走完 → 跳过/已看过")
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page, errors = login_fresh(ctx, accounts["pm"])
    wait_tour(page)

    ok(step_text(page) == "第 1 步，共 5 步", f"自动从第 1 步开始（{step_text(page)}）")
    ok(title_text(page) == "欢迎使用 you.zi", f"欢迎页标题（{title_text(page)}）")
    ok("工单" in body_text(page) and "项目" in body_text(page), "欢迎页说明提到工单与项目")
    ok(
        page.locator('.tour-card[role="dialog"][aria-modal="true"]').count() == 1,
        "引导卡片有 dialog / aria-modal 语义",
    )
    focused_in_card = page.evaluate(
        "() => !!document.querySelector('.tour-card')?.contains(document.activeElement)"
    )
    ok(focused_in_card, "打开后焦点落在引导卡片里")

    seen_texts = [title_text(page), body_text(page)]

    # 第 2 步：高亮侧栏
    click_primary(page)
    ok(title_text(page) == "左边是导航", f"第 2 步讲导航（{title_text(page)}）")
    ok(page.locator(".tour-ring").count() >= 1, "第 2 步有聚光高亮圈")
    ring_ok = page.evaluate(
        """() => {
            const r = document.querySelector('.tour-ring').getBoundingClientRect();
            const t = document.querySelector('.app-sider').getBoundingClientRect();
            return r.top <= t.top + 1 && r.bottom >= t.bottom - 1;
        }"""
    )
    ok(ring_ok, "第 2 步高亮圈框住了侧栏")
    seen_texts += [title_text(page), body_text(page)]

    # 第 3 步：高亮页面标题
    click_primary(page)
    ok(title_text(page) == "这里是当前页面", f"第 3 步讲当前页面（{title_text(page)}）")
    contains_title = page.evaluate(
        """() => {
            const r = document.querySelector('.tour-ring').getBoundingClientRect();
            const t = document.querySelector('#page-title').getBoundingClientRect();
            return r.top <= t.top && r.bottom >= t.bottom && r.left <= t.left && r.right >= t.right;
        }"""
    )
    ok(contains_title, "第 3 步高亮圈框住了页面标题")
    seen_texts += [title_text(page), body_text(page)]

    # 第 4 步：左下角用法说明
    click_primary(page)
    ok(title_text(page) == "有不懂的随时查", f"第 4 步讲用法说明（{title_text(page)}）")
    seen_texts += [title_text(page), body_text(page)]

    # 第 5 步：完成页；最后一页没有「跳过引导」
    click_primary(page)
    ok(title_text(page) == "可以开始了", f"第 5 步是结束页（{title_text(page)}）")
    ok(page.locator(".tour-skip").count() == 0, "最后一页不显示「跳过引导」")
    ok(
        page.locator(".tour-card .n-button--primary-type").inner_text().strip() == "开始使用",
        "最后一页主按钮是「开始使用」",
    )
    seen_texts += [title_text(page), body_text(page)]
    joined = " ".join(seen_texts)
    bad = [w for w in BANNED if w in joined]
    ok(not bad, f"引导文案不带内部术语（命中 {bad}）")

    # 上一步
    page.locator(".tour-card button", has_text="上一步").click()
    page.wait_for_timeout(250)
    ok(step_text(page) == "第 4 步，共 5 步", f"「上一步」回到第 4 步（{step_text(page)}）")

    # 跳过引导 → 关闭并记已看过
    page.locator(".tour-skip").click()
    page.wait_for_timeout(300)
    ok(page.locator(".tour-card").count() == 0, "点「跳过引导」后引导关闭")
    ok(
        page.evaluate("() => localStorage.getItem('pmtool_onboarding_seen')") == "1",
        "跳过也算看过（localStorage 记 seen=1）",
    )

    page.reload()
    page.wait_for_timeout(1400)
    ok(page.locator(".tour-card").count() == 0, "刷新后不再自动弹出")

    # 设置页：非管理员也能看到「新手引导」开关
    print("\n### 2. 设置页：非管理员也有开关，能重播 / 关闭 / 再打开")
    page.goto(f"{UI}/settings")
    page.wait_for_timeout(1200)
    body = page.locator("body").inner_text()
    ok("新手引导" in body, "设置页有「新手引导」卡片")
    ok("已开启" in body, "默认显示「已开启」")
    sw = page.locator('[role="switch"][aria-label="新手引导"]')
    ok(sw.count() == 1, "有可访问名称为「新手引导」的开关")
    ok(sw.get_attribute("aria-checked") == "true", "开关默认打开")

    # 重新播放引导
    page.locator("button", has_text="重新播放引导").click()
    wait_tour(page)
    ok(title_text(page) == "欢迎使用 you.zi", "点「重新播放引导」能重播")
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    ok(page.locator(".tour-card").count() == 0, "Esc 关闭引导")

    # 关闭开关
    sw.click()
    page.wait_for_timeout(300)
    ok(sw.get_attribute("aria-checked") == "false", "点开关后变成关闭态")
    ok("已关闭" in page.locator("body").inner_text(), "文案同步为「已关闭」")
    ok(
        page.evaluate("() => localStorage.getItem('pmtool_onboarding_enabled')") == "0",
        "关闭状态写进 localStorage",
    )

    # 关掉之后即使没看过也不再自动弹
    page.evaluate("() => localStorage.removeItem('pmtool_onboarding_seen')")
    page.reload()
    page.wait_for_timeout(1400)
    ok(page.locator(".tour-card").count() == 0, "关闭开关后即使没看过也不会自动弹")
    ok(sw.get_attribute("aria-checked") == "false", "刷新后开关仍是关闭态")

    # 重新打开：立刻放一遍引导
    sw.click()
    wait_tour(page)
    ok(sw.get_attribute("aria-checked") == "true", "重新打开后开关是开启态")
    ok(title_text(page) == "欢迎使用 you.zi", "重新打开开关时马上放一遍引导")
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    ok(
        page.evaluate("() => localStorage.getItem('pmtool_onboarding_enabled')") == "1",
        "开启状态写进 localStorage",
    )
    ok(not errors, f"全程无 JS 异常（{errors[:3]}）")
    ctx.close()


def check_admin_sees_toggle(browser, accounts) -> None:
    print("\n### 3. 管理员同样能看到新手引导开关（不区分角色）")
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page, errors = login_fresh(ctx, accounts["admin"])
    wait_tour(page)
    ok(title_text(page) == "欢迎使用 you.zi", "管理员首次登录也会看到引导")
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    page.goto(f"{UI}/settings")
    page.wait_for_timeout(1200)
    body = page.locator("body").inner_text()
    ok("新手引导" in body, "管理员的设置页也有「新手引导」卡片")
    ok(
        page.locator('[role="switch"][aria-label="新手引导"]').count() == 1,
        "管理员也有同一个开关",
    )
    ok(
        page.locator("button", has_text="重新播放引导").count() == 1,
        "管理员也有「重新播放引导」",
    )
    ok(not errors, f"管理员流程无 JS 异常（{errors[:3]}）")
    ctx.close()


def check_mobile_fallback(browser, accounts) -> None:
    print("\n### 4. 窄屏：侧栏收起时退回居中卡片，流程照走")
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page, errors = login_fresh(ctx, accounts["dev"])
    wait_tour(page)
    click_primary(page)
    ok(title_text(page) == "左边是导航", f"窄屏第 2 步文案仍在（{title_text(page)}）")
    ok(page.locator(".tour-ring").count() == 0, "侧栏不可见时不画聚光圈")
    box = page.locator(".tour-card").bounding_box()
    ok(
        box is not None and box["x"] >= 0 and box["x"] + box["width"] <= 391,
        f"卡片在窄屏内完整可见（{box}）",
    )

    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(300)
    ok(step_text(page) == "第 3 步，共 5 步", "→ 键翻到下一步")
    ok(page.locator(".tour-ring").count() >= 1, "页面标题可见，恢复聚光圈")
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(300)
    ok(step_text(page) == "第 2 步，共 5 步", "← 键回到上一步")
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    ok(page.locator(".tour-card").count() == 0, "Esc 在窄屏也能关掉引导")
    ok(not errors, f"窄屏流程无 JS 异常（{errors[:3]}）")
    ctx.close()


def main() -> int:
    accounts = load_accounts()
    with sync_playwright() as p:
        # 每个场景单开一个浏览器：上下文彼此隔离，互不影响
        for check in (check_desktop_flow, check_admin_sees_toggle, check_mobile_fallback):
            browser = launch_browser(p)
            try:
                check(browser, accounts)
            finally:
                browser.close()
    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
