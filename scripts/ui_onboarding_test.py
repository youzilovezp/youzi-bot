#!/usr/bin/env python3
"""新手引导回归：自动弹出 / 四步走完 / 跳过 / 设置里开关与重播 / 窄屏回退。

2026-12-31 引导重做后同步重写：旧脚本断言的是「5 步 + 聚光侧栏 + 聚光页面标题」
与三句固定文案，那是旧版「界面地图」引导的形状。新版讲的是协作流程
（全局模型 → 工单流转 → 你的角色 → 入口），所以断言换成新流程的实质：

- 四步，顺序与每步的内容形态（流程图 / 状态链 / 任务清单 / 入口）
- 第 4 步聚光到导航项（不是整块侧栏）
- 任务清单随角色变（不同账号看到不同内容）
- 入口列表来自真实菜单（角色看得到的都在那儿）

其余（自动弹出、焦点落在卡片内、跳过、设置里的开关与重播、窄屏回退）
与旧版一致，断言原样保留。
"""

from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import UI, expand_password_form, failed, load_accounts, ok, passed  # noqa: E402

# 内部术语不进用户可见文案：这些是实现与口径层的词，用户看不懂
BANNED = ("口径", "派生", "终态", "泳道", "lead", "Lead", "业绩字段", "状态机")

SEEN = "pmtool_onboarding_seen"
ENABLED = "pmtool_onboarding_enabled"

TOTAL_STEPS = 4


def login_fresh(ctx, account: dict):
    """新浏览器上下文里用账号密码登录，并清掉本地引导偏好（模拟第一次来）。

    清完偏好后**直接调 `startOnboarding()`**，不靠「清标记 → reload → 等自动弹出」。
    自动弹出要等 `currentUser` 就绪再加 500ms 延迟，全量回归时机器负载高，
    这段时间可能超过断言的等待窗口 —— 那是时序脆弱，不是功能坏了。
    直接调导出函数不依赖任何时序。
    """
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{UI}/login")
    page.wait_for_selector(".login-alt-toggle", timeout=15000)
    # 等入场动画落定：元素在动的时候 Playwright 认为它「不稳定」，点击会失败
    page.wait_for_timeout(1200)
    expand_password_form(page)
    page.fill("#login-username", account["username"])
    page.fill("#login-password", account["password"])
    page.click("#login-password-submit")
    page.wait_for_timeout(2200)
    page.evaluate(
        f"() => {{ localStorage.removeItem('{SEEN}'); localStorage.removeItem('{ENABLED}'); }}"
    )
    # 动态 import 引导模块，直接开引导（vite dev server 会转译这个 ESM 路径）。
    # 走模块里的导出函数，所以「开关是开的」这个前置条件仍然成立 ——
    # 用 setOnboardingEnabled(true) 打开开关，再 startOnboarding() 强制放一遍。
    # 为什么不靠「清标记 → reload → 等自动弹出」：自动弹出要等 currentUser
    # 就绪再加 500ms 延迟，全量回归时机器负载高，这段时间可能超过断言的等待窗口
    # —— 那是时序脆弱，不是功能坏了。
    page.evaluate(
        """async () => {
            const m = await import('/src/onboarding.js');
            m.setOnboardingEnabled(true);
            m.startOnboarding();
        }"""
    )
    page.wait_for_timeout(600)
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
    page.locator(".tour-card .yz-btn--primary").first.click()
    page.wait_for_timeout(300)


def check_desktop_flow(browser, accounts) -> None:
    print("\n### 1. 首次登录：自动弹出 → 四步走完 → 跳过/已看过")
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page, errors = login_fresh(ctx, accounts["pm"])
    wait_tour(page)

    ok(
        step_text(page) == f"第 1 步，共 {TOTAL_STEPS} 步",
        f"自动从第 1 步开始（{step_text(page)}）",
    )
    ok(
        title_text(page) == "一件事在 you.zi 里怎么走",
        f"第 1 步讲全局模型（{title_text(page)}）",
    )
    ok(
        page.locator(".tour-model__item").count() == 6,
        f"第 1 步列出六个环节（实际 {page.locator('.tour-model__item').count()}）",
    )
    ok(
        page.locator('.tour-card[role="dialog"][aria-modal="true"]').count() == 1,
        "引导卡片有 dialog / aria-modal 语义",
    )
    focused_in_card = page.evaluate(
        "() => !!document.querySelector('.tour-card')?.contains(document.activeElement)"
    )
    ok(focused_in_card, "打开后焦点落在引导卡片里")

    seen_texts = [title_text(page), body_text(page)]
    model_text = page.locator(".tour-model").inner_text()
    for keyword in ("项目", "验收轮次", "快速跟进", "度量"):
        ok(keyword in model_text, f"全局模型里提到「{keyword}」")

    # 第 2 步：工单四态
    click_primary(page)
    ok(
        step_text(page) == f"第 2 步，共 {TOTAL_STEPS} 步",
        f"走到第 2 步（{step_text(page)}）",
    )
    ok(
        title_text(page) == "一张工单怎么流转",
        f"第 2 步讲工单流转（{title_text(page)}）",
    )
    ok(
        page.locator(".tour-state").count() == 4,
        f"工单有四个状态（实际 {page.locator('.tour-state').count()}）",
    )
    states_text = page.locator(".tour-states").inner_text()
    for status in ("待处理", "处理中", "待确认", "已关闭"):
        ok(status in states_text, f"状态链里有「{status}」")
    seen_texts += [title_text(page), body_text(page)]

    # 第 3 步：角色任务
    click_primary(page)
    ok(
        step_text(page) == f"第 3 步，共 {TOTAL_STEPS} 步",
        f"走到第 3 步（{step_text(page)}）",
    )
    ok(title_text(page) == "你要做的事", f"第 3 步讲角色任务（{title_text(page)}）")
    badge = page.locator(".tour-role-badge").inner_text().strip()
    ok(bool(badge), f"第 3 步有角色徽章（{badge}）")
    ok(
        page.locator(".tour-task").count() >= 3,
        f"第 3 步至少列了三条任务（实际 {page.locator('.tour-task').count()}）",
    )
    seen_texts += [title_text(page), body_text(page)]

    # 第 4 步：入口 + 聚光到导航项
    click_primary(page)
    ok(
        step_text(page) == f"第 4 步，共 {TOTAL_STEPS} 步",
        f"走到第 4 步（{step_text(page)}）",
    )
    ok(
        title_text(page) == "这些活在哪儿干",
        f"第 4 步讲入口（{title_text(page)}）",
    )
    ok(page.locator(".tour-ring").count() >= 1, "第 4 步有聚光高亮圈")
    ring_ok = page.evaluate(
        """() => {
            const ring = document.querySelector('.tour-ring');
            const item = document.querySelector('.yz-nav-item');
            if (!ring || !item) return false;
            const r = ring.getBoundingClientRect();
            const t = item.getBoundingClientRect();
            return r.top <= t.top + 2 && r.bottom >= t.bottom - 2
                && r.left <= t.left + 2 && r.right >= t.right - 2;
        }"""
    )
    ok(ring_ok, "第 4 步高亮圈框住了一个导航项")
    entry_count = page.locator(".tour-entry").count()
    ok(entry_count >= 3, f"第 4 步列出该角色要先用的入口（实际 {entry_count}）")
    # 列出来的入口必须真的在这个角色的侧栏里 —— 写一个菜单里没有的入口，
    # 等于教用户去找一条死路。
    dead_ends = page.evaluate(
        """() => {
            const listed = [...document.querySelectorAll('.tour-entry__label')]
                .map(e => e.textContent.trim());
            const navLabels = [...document.querySelectorAll('.yz-nav-item')]
                .map(e => e.textContent.trim());
            return listed.filter(l => !navLabels.includes(l));
        }"""
    )
    ok(
        not dead_ends,
        f"第 4 步列出的入口都在侧栏里（死路 {dead_ends}）",
    )
    seen_texts += [title_text(page), body_text(page)]

    ok(page.locator(".tour-skip").count() == 0, "最后一页不显示「跳过引导」")
    ok(
        page.locator(".tour-card .yz-btn--primary").inner_text().strip() == "开始使用",
        "最后一页主按钮是「开始使用」",
    )
    joined = " ".join(seen_texts)
    bad = [w for w in BANNED if w in joined]
    ok(not bad, f"引导文案不带内部术语（命中 {bad}）")

    page.locator(".tour-card button", has_text="上一步").click()
    page.wait_for_timeout(300)
    ok(
        step_text(page) == f"第 3 步，共 {TOTAL_STEPS} 步",
        f"「上一步」回到第 3 步（{step_text(page)}）",
    )

    page.locator(".tour-skip").click()
    page.wait_for_timeout(300)
    ok(page.locator(".tour-card").count() == 0, "点「跳过引导」后引导关闭")
    ok(
        page.evaluate(f"() => localStorage.getItem('{SEEN}')") == "1",
        "跳过也算看过（localStorage 记 seen=1）",
    )

    page.reload()
    page.wait_for_timeout(1400)
    ok(page.locator(".tour-card").count() == 0, "刷新后不再自动弹出")

    print("\n### 2. 设置页：开关能重播 / 关闭 / 再打开")
    page.goto(f"{UI}/settings")
    page.wait_for_timeout(1200)
    body = page.locator("body").inner_text()
    ok("新手引导" in body, "设置页有「新手引导」卡片")
    ok("已开启" in body, "默认显示「已开启」")
    sw = page.locator('[role="switch"][aria-label="新手引导"]')
    ok(sw.count() == 1, "有可访问名称为「新手引导」的开关")
    ok(sw.get_attribute("aria-checked") == "true", "开关默认打开")

    page.locator("button", has_text="重新播放引导").click()
    wait_tour(page)
    ok(
        title_text(page) == "一件事在 you.zi 里怎么走",
        "点「重新播放引导」能重播",
    )
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    ok(page.locator(".tour-card").count() == 0, "Esc 关闭引导")

    sw.click()
    page.wait_for_timeout(300)
    ok(sw.get_attribute("aria-checked") == "false", "点开关后变成关闭态")
    ok("已关闭" in page.locator("body").inner_text(), "文案同步为「已关闭」")
    ok(
        page.evaluate(f"() => localStorage.getItem('{ENABLED}')") == "0",
        "关闭状态写进 localStorage",
    )

    page.evaluate(f"() => localStorage.removeItem('{SEEN}')")
    page.reload()
    page.wait_for_timeout(1400)
    ok(page.locator(".tour-card").count() == 0, "关闭开关后即使没看过也不会自动弹")
    ok(sw.get_attribute("aria-checked") == "false", "刷新后开关仍是关闭态")

    sw.click()
    wait_tour(page)
    ok(sw.get_attribute("aria-checked") == "true", "重新打开后开关是开启态")
    ok(
        title_text(page) == "一件事在 you.zi 里怎么走",
        "重新打开开关时马上放一遍引导",
    )
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    ok(
        page.evaluate(f"() => localStorage.getItem('{ENABLED}')") == "1",
        "开启状态写进 localStorage",
    )
    ok(not errors, f"全程无 JS 异常（{errors[:3]}）")
    ctx.close()


def check_role_content(browser, accounts) -> None:
    print("\n### 3. 角色不同，第 3 步的任务清单也不同")
    seen = {}

    for key in ("dev", "qa", "pm"):
        if key not in accounts:
            continue
        # 每个角色一个独立 context：同一个 context 里换账号时，
        # 上一个角色的会话还在，/login 会重定向到业务页，登录表单根本不会出现。
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page, _ = login_fresh(ctx, accounts[key])
        wait_tour(page)
        click_primary(page)
        click_primary(page)
        badge = page.locator(".tour-role-badge").inner_text().strip()
        tasks = tuple(t.strip() for t in page.locator(".tour-task__text").all_inner_texts())
        ok(bool(tasks), f"[{key}] 第 3 步有任务清单")
        seen[key] = (badge, tasks)
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        ctx.close()

    if len(seen) >= 2:
        badges = {v[0] for v in seen.values()}
        ok(len(badges) >= 2, f"不同角色看到不同徽章（{badges}）")
        task_sets = {v[1] for v in seen.values()}
        ok(len(task_sets) >= 2, "不同角色看到不同的任务清单")


def check_admin_sees_toggle(browser, accounts) -> None:
    print("\n### 4. 管理员同样能看到新手引导开关（不区分角色）")
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page, errors = login_fresh(ctx, accounts["admin"])
    wait_tour(page)
    ok(
        title_text(page) == "一件事在 you.zi 里怎么走",
        "管理员首次登录也会看到引导",
    )
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)
    page.goto(f"{UI}/settings")
    page.wait_for_timeout(1200)
    body = page.locator("body").inner_text()
    ok("新手引导" in body, "管理员的设置页也有「新手引导」卡片")
    ok(
        page.locator('[role="switch"][aria-label="新手引导"]').count() == 1,
        "管理员也能看到开关",
    )
    ok(not errors, f"全程无 JS 异常（{errors[:3]}）")
    ctx.close()


def check_mobile_fallback(browser, accounts) -> None:
    print("\n### 5. 窄屏：侧栏收起时退回居中卡片，流程照走")
    ctx = browser.new_context(viewport={"width": 390, "height": 780})
    page, errors = login_fresh(ctx, accounts["pm"])
    wait_tour(page)
    ok(page.locator(".tour-card").count() == 1, "窄屏下引导照样出现")

    click_primary(page)
    ok(page.locator(".tour-state").count() == 4, "窄屏下第 2 步的工单状态链完整")
    click_primary(page)
    ok(page.locator(".tour-task").count() >= 3, "窄屏下第 3 步的任务清单完整")
    click_primary(page)
    ok(page.locator(".tour-entry").count() >= 3, "窄屏下第 4 步的入口清单完整")
    ok(title_text(page) == "这些活在哪儿干", "窄屏下第 4 步标题照常（文案不丢）")
    ok(not errors, f"全程无 JS 异常（{errors[:3]}）")
    ctx.close()


def check_auto_popup(browser, accounts) -> None:
    """首次登录（没看过、开关开着）应当自动弹出引导。

    这一条走的是真实用户路径：登录 → 进业务页 → App.vue 的 watch 触发
    maybeAutoStartOnboarding()。其余各组为了稳定起见是直接调导出函数打开引导，
    那条路径由本组兜住 —— 自动弹出本身也要有人测。
    """
    print("\n### 0. 首次登录自动弹出（真实路径，不直接调导出函数）")
    if "pm" not in accounts:
        print("  （跳过：这份种子里没有 pm 账号）")
        return
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{UI}/login")
    page.wait_for_selector(".login-alt-toggle", timeout=15000)
    page.wait_for_timeout(1200)
    expand_password_form(page)
    page.fill("#login-username", accounts["pm"]["username"])
    page.fill("#login-password", accounts["pm"]["password"])
    page.click("#login-password-submit")
    # 登录后引导自动弹出要等 currentUser 就绪再加 500ms 延迟，
    # 这里给足时间（比断言的等待窗口宽）。
    page.wait_for_selector(".tour-card--shown", state="visible", timeout=20000)
    ok(True, "首次登录自动弹出引导")
    ok(
        title_text(page) == "一件事在 you.zi 里怎么走",
        f"自动弹出时讲的是全局模型（{title_text(page)}）",
    )
    ok(not errors, f"全程无 JS 异常（{errors[:3]}）")
    ctx.close()


def main() -> int:
    accounts = load_accounts()
    with sync_playwright() as p:
        browser = launch_browser(p)
        check_auto_popup(browser, accounts)
        check_desktop_flow(browser, accounts)
        check_role_content(browser, accounts)
        check_admin_sees_toggle(browser, accounts)
        check_mobile_fallback(browser, accounts)
        browser.close()
    print(f"\n通过 {passed} / 失败 {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
