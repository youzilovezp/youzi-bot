#!/usr/bin/env python3
"""快速跟进弹窗的浏览器验证（Plane 风格落地后的真实点击）。

覆盖：
  看板表格视图：点行 → 弹窗打开 → 字段与事件时间线可见 → 状态流转按钮可用
  看板卡片视图：点卡片标题 → 弹窗打开
  判打回弹窗：重做后的样式与结构还在
  Plane 样式落地：Inter 字体加载、控件 28px、强调色 #006b9e

（项目详情页的「快速跟进」Tab 已下线，工单只在 /board 一个入口。）

用法：python3 scripts/ui_followup_modal_test.py
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import expand_password_form, UI, ok, failed, passed, suppress_onboarding  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
# 种子文件可覆盖（隔离验证跑在自己的库上，id 与共享库不同）
SEED = os.environ.get(
    "PMTOOL_SEED_FILE", os.path.join(ROOT, "backups", "ui_full_seed.json")
)

seed = json.load(open(SEED))
ACCOUNTS = seed["accounts"]
LEAD = seed["lead"]
PROJECT = seed["project"]
FU_PENDING = seed["followups"]["pending"]
FU_CLOSED = seed["followups"]["closed"]


def login(page, username: str, password: str) -> None:
    """账号密码登录（现在的登录方式；旧的 localStorage 身份已作废）。

    已登录时直接跳过：重复登录会让页面在点击瞬间跳走，按钮被卸载。
    """
    page.goto(f"{UI}/login")
    page.wait_for_timeout(600)
    if "/login" not in page.url:
        return
    expand_password_form(page)
    page.locator("#login-username").fill(username)
    page.locator("#login-password").fill(password)
    page.locator("#login-password-submit").click()
    page.wait_for_timeout(1500)


def as_user(page, uid: str, path: str) -> None:
    """以 lead 身份打开页面。

    登录后服务端种 httponly Cookie，前端优先用它；localStorage 里那个
    旧身份 id 反而会让请求带上过期身份。所以这里只清掉它，不重设。
    """
    login(page, ACCOUNTS["lead"]["username"], ACCOUNTS["lead"]["password"])
    page.evaluate("() => localStorage.removeItem('pmtool_user_id')")
    page.goto(f"{UI}{path}")
    # 不再紧跟 reload：它会打断 goto 正在拉取的模块图（路由组件是动态 import），
    # WebKit 下报 "TypeError: Importing a module script failed."，
    # Chromium / Firefox 没事。goto 本身已是完整导航。
    page.wait_for_timeout(1500)


def modal(page):
    return page.locator('[role=dialog]').first


def click_row(page):
    """点一行工单（`.bl-row` 整行可点，回车也能开）。

    先等行出来：工单是异步拉的，页面结构先渲染、行后到，
    直接找会扑空。
    """
    page.wait_for_selector(".bl-row", timeout=15000)
    page.locator(".bl-row").first.click()


def main() -> None:
    with sync_playwright() as p:
        b = launch_browser(p)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        suppress_onboarding(ctx)
        page = ctx.new_page()
        cerr: list[str] = []
        # 登录页自己会打一条 401（未登录探测），只统计登录之后的错误
        page.on(
            "console",
            lambda m: cerr.append(m.text[:200])
            if m.type == "error" and "401" not in m.text
            else None,
        )
        page.on("pageerror", lambda e: cerr.append(f"pageerror: {e}"))

        # ---------- 看板表格视图（单项目范围） ----------
        as_user(page, LEAD, f"/board?project={PROJECT}&view=table")
        rows = page.locator(".bl-row")
        ok(rows.count() >= 1, f"看板表格视图有 {rows.count()} 行工单")

        click_row(page)
        page.wait_for_timeout(900)
        ok(modal(page).count() == 1, "表格视图点工单行打开详情弹窗")
        text = modal(page).inner_text() if modal(page).count() else ""
        ok("事件时间线" in text or "处理记录" in text, "弹窗里有处理记录")
        ok("严重度" in text and ("责任归属" in text or "该谁负责" in text), "弹窗里有工单字段")
        ok("被打回次数" in text or "被退回过几次" in text, "弹窗里有被打回次数")

        # Plane 样式：强调色与控件高度
        # 先让按钮失焦并挪开鼠标：naive-ui 的 :focus 用 --n-color-focus
        # （我设成了 hover 色），否则读到的是聚焦态而不是静息色
        page.evaluate(
            """() => {
              const btn = document.querySelector('[role="dialog"] .yz-btn--primary');
              if (btn) btn.blur();
              document.activeElement?.blur?.();
            }"""
        )
        page.mouse.move(5, 5)
        page.wait_for_timeout(400)
        # 断言「主按钮走 --yz-accent 这个 token」，不是某个具体色值：
        # 塞探针元素读 var(--yz-accent) 的计算色再比。
        # 2026-12-29 视觉重做把强调色从 #006b9e 换成 azure，写死 rgb 会误报；
        # 要抓的错（主按钮硬编码别的色、主题覆盖没生效）照样抓得住。
        accent = page.evaluate(
            """() => {
              const btn = document.querySelector('[role="dialog"] .yz-btn--primary');
              if (!btn) return null;
              const probe = document.createElement('span');
              probe.style.color = 'var(--yz-accent)';
              document.body.appendChild(probe);
              const want = getComputedStyle(probe).color;
              probe.remove();
              return { got: getComputedStyle(btn).backgroundColor, want };
            }"""
        )
        ok(
            accent is not None and accent["got"] == accent["want"],
            f"主按钮走 --yz-accent（实得 {accent['got'] if accent else '弹窗里没有主按钮'}"
            f"，token 是 {accent['want'] if accent else '—'}）",
        )
        h = page.evaluate(
            """() => {
              const el = document.querySelector('[role="dialog"] .yz-btn');
              return el ? el.getBoundingClientRect().height : null;
            }"""
        )
        ok(h is not None and 26 <= h <= 30, f"弹窗控件高 {h}px（Plane 主力 28px）")

        # Geist 字体确实生效
        fam = page.evaluate(
            """() => {
              const el = document.querySelector('[role="dialog"] .fu-title');
              return el ? getComputedStyle(el).fontFamily : null;
            }"""
        )
        ok("Geist" in (fam or ""), f"弹窗标题用 Geist（实得 {fam}）")

        # 圆角：面板走 --yz-radius-panel（1rem = 16px）。用 token 值比对而非写死数字
        br = page.evaluate(
            """() => {
              const el = document.querySelector('[role="dialog"]');
              const probe = document.createElement('span');
              probe.style.borderRadius = 'var(--yz-radius-panel)';
              document.body.appendChild(probe);
              const want = getComputedStyle(probe).borderRadius;
              probe.remove();
              return el ? { got: getComputedStyle(el).borderRadius, want } : null;
            }"""
        )
        ok(br is not None and br["got"] == br["want"],
           f"弹窗圆角走 --yz-radius-panel（实得 {br['got'] if br else '—'}，token 是 {br['want'] if br else '—'}）")

        # 待处理 → 有「开始处理」，且它是主按钮
        ok("开始处理" in text, "待处理工单有「开始处理」动作")
        ok(
            page.locator('[role=dialog] .yz-btn--primary').count() == 1,
            "待处理工单只有一个主按钮",
        )

        # 关闭
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)
        ok(modal(page).count() == 0, "Esc 关闭弹窗")

        # ---------- 全范围看板：表格视图 ----------
        # 显式带 ?view=table：看板默认是看板视图，这个脚本要测的是表格行点开弹窗。
        as_user(page, LEAD, "/board?view=table")
        ok(
            page.locator(".bl-row").count() >= 1,
            "看板表格有数据",
        )
        click_row(page)
        page.wait_for_timeout(900)
        ok(modal(page).count() == 1, "看板表格点行打开弹窗")
        if modal(page).count():
            t2 = modal(page).inner_text()
            ok("事件时间线" in t2 or "处理记录" in t2, "看板弹窗里有处理记录")
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)

        # ---------- 终态工单：没有可用的状态流转 ----------
        page.locator(".bl-row", has_text="已关闭").first.click()
        page.wait_for_timeout(900)
        if modal(page).count():
            t_closed = modal(page).inner_text()
            ok("已到终态" in t_closed or "已结束，不能再改" in t_closed, "终态工单提示没有可用的状态流转")
            ok(
                page.locator('[role=dialog] .yz-btn--primary').count() == 0,
                "终态工单没有主操作按钮",
            )
        else:
            ok(False, "终态工单弹窗没打开")
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)

        # ---------- 看板卡片视图 ----------
        page.goto(f"{UI}/board?view=board")
        # 同上：不紧跟 reload，否则 WebKit 会报模块脚本加载失败。
        page.wait_for_timeout(1600)
        cards = page.locator(".bl-card")
        ok(cards.count() >= 1, f"看板有 {cards.count()} 张卡片")
        if cards.count():
            # 点标题按钮打开详情（卡片上其余位置在拖拽容器里）
            page.locator(".bl-card .bl-card-title").first.click()
            page.wait_for_timeout(900)
            ok(modal(page).count() == 1, "看板点卡片打开弹窗")
            page.keyboard.press("Escape")
            page.wait_for_timeout(600)

        # ---------- 判打回弹窗（重做样式后结构还在） ----------
        as_user(page, LEAD, "/acceptance")
        rows = page.locator(".vxe-body--row")
        if rows.count():
            btn = page.get_by_role("button", name="判打回")
            if btn.count():
                btn.first.click()
                page.wait_for_timeout(900)
                ok(modal(page).count() == 1, "判打回弹窗仍能打开")
                t3 = modal(page).inner_text() if modal(page).count() else ""
                ok("本操作会通知" in t3, "判打回弹窗仍写明通知对象")
                # 判打回标题走 --yz-text-page（1.125rem = 18px），用 token 比对不写死数字。
                # 这个标题在 RejectRoundModal.vue 里（`.rej-title`），不是
                # RejectFollowUpModal —— 两个弹窗都叫「判打回/打回」，容易认错。
                rej = page.evaluate(
                    """() => {
                      const el = document.querySelector('[role="dialog"] .rej-title');
                      if (!el) return null;
                      const probe = document.createElement('span');
                      probe.style.fontSize = 'var(--yz-text-page)';
                      document.body.appendChild(probe);
                      const want = getComputedStyle(probe).fontSize;
                      probe.remove();
                      return { got: getComputedStyle(el).fontSize, want };
                    }"""
                )
                ok(
                    rej is not None and rej["got"] == rej["want"],
                    f"判打回标题走 --yz-text-page（实得 {rej['got'] if rej else '—'}"
                    f"，token 是 {rej['want'] if rej else '—'}）",
                )
                page.keyboard.press("Escape")
                page.wait_for_timeout(500)

        # 只统计登录之后的控制台错误：登录页自己会打一条 401（未登录探测）
        ok(not cerr, f"没有控制台错误（实得 {len(cerr)} 条）")
        if cerr:
            for c in cerr[:5]:
                print(f"    console: {c}")

        b.close()

    print()
    print(f"✅ 通过 {len(passed)}")
    if failed:
        print(f"❌ 失败 {len(failed)}")
        for f in failed:
            print(f"   - {f}")
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
