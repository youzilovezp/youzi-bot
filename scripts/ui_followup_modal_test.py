#!/usr/bin/env python3
"""快速跟进弹窗的浏览器验证（Plane 风格落地后的真实点击）。

覆盖：
  项目详情页：点工单行 → 弹窗打开 → 字段与事件时间线可见 → 状态流转按钮可用
  全局快速跟进页：表格行点开 → 弹窗打开；看板卡片点开 → 弹窗打开
  判打回弹窗：重做后的样式与结构还在
  Plane 样式落地：Inter 字体加载、控件 28px、强调色 #006b9e

用法：python3 scripts/ui_followup_modal_test.py
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
from ui_testkit import expand_password_form, UI, ok, failed, passed  # noqa: E402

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
    page.reload()
    page.wait_for_timeout(1500)


def modal(page):
    return page.locator(".n-modal").first


def click_title_cell(page):
    """点第一行的标题格。

    vxe-table 会同时渲染固定列的副本（一份隐藏），所以不能用
    `.vxe-body--row` 的第一个 td，那可能落在隐藏副本上。
    按可见性挑：标题是第一条可见的非操作列。

    先等表格真的有数据：工单是异步拉的，页面结构先渲染、
    行后到，直接找会扑空（报「找不到可见的标题单元格」）。
    """
    page.wait_for_function(
        """() => [...document.querySelectorAll('.vxe-body--row td')].some((el) => {
             const r = el.getBoundingClientRect();
             if (r.width <= 0 || r.height <= 0) return false;
             const txt = el.innerText.trim();
             return txt && txt !== '开始处理' && txt !== '提交复验'
               && txt !== '通过' && txt !== '不通过';
           })""",
        timeout=15000,
    )
    page.evaluate(
        """() => {
      const td = [...document.querySelectorAll('.vxe-body--row td')].find((el) => {
        const r = el.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) return false;
        const txt = el.innerText.trim();
        return txt && txt !== '开始处理' && txt !== '提交复验'
          && txt !== '通过' && txt !== '不通过';
      });
      if (!td) throw new Error('找不到可见的标题单元格');
      td.click();
    }"""
    )


def main() -> None:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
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

        # ---------- 项目详情页 ----------
        as_user(page, LEAD, f"/projects/{PROJECT}?tab=followups")
        rows = page.locator(".vxe-body--row")
        ok(rows.count() >= 1, f"项目详情页有 {rows.count()} 行工单")

        # 点第一行的标题格（不是操作列）
        click_title_cell(page)
        page.wait_for_timeout(900)
        ok(modal(page).count() == 1, "项目详情页点工单行打开详情弹窗")
        text = modal(page).inner_text() if modal(page).count() else ""
        ok("事件时间线" in text or "处理记录" in text, "弹窗里有处理记录")
        ok("严重度" in text and ("责任归属" in text or "该谁负责" in text), "弹窗里有工单字段")
        ok("被打回次数" in text or "被退回过几次" in text, "弹窗里有被打回次数")

        # Plane 样式：强调色与控件高度
        # 先让按钮失焦并挪开鼠标：naive-ui 的 :focus 用 --n-color-focus
        # （我设成了 hover 色），否则读到的是聚焦态而不是静息色
        page.evaluate(
            """() => {
              const btn = document.querySelector('.n-modal .n-button--primary-type');
              if (btn) btn.blur();
              document.activeElement?.blur?.();
            }"""
        )
        page.mouse.move(5, 5)
        page.wait_for_timeout(400)
        accent = page.evaluate(
            """() => {
              const btn = document.querySelector('.n-modal .n-button--primary-type');
              return btn ? getComputedStyle(btn).backgroundColor : null;
            }"""
        )
        ok(
            accent == "rgb(0, 107, 158)",
            f"主按钮是 Plane 强调色 #006b9e（实得 {accent}）",
        )
        h = page.evaluate(
            """() => {
              const el = document.querySelector('.n-modal .n-button');
              return el ? el.getBoundingClientRect().height : null;
            }"""
        )
        ok(h is not None and 26 <= h <= 30, f"弹窗控件高 {h}px（Plane 主力 28px）")

        # Inter 字体确实生效
        fam = page.evaluate(
            """() => {
              const el = document.querySelector('.n-modal .fu-title');
              return el ? getComputedStyle(el).fontFamily : null;
            }"""
        )
        ok("Inter" in (fam or ""), f"弹窗标题用 Inter（实得 {fam}）")

        # 圆角：面板 8px
        br = page.evaluate(
            """() => {
              const el = document.querySelector('.n-modal');
              return el ? getComputedStyle(el).borderRadius : null;
            }"""
        )
        ok(br == "8px", f"弹窗圆角 8px（实得 {br}）")

        # 待处理 → 有「开始处理」，且它是主按钮
        ok("开始处理" in text, "待处理工单有「开始处理」动作")
        ok(
            page.locator(".n-modal .n-button--primary-type").count() == 1,
            "待处理工单只有一个主按钮",
        )

        # 关闭
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)
        ok(modal(page).count() == 0, "Esc 关闭弹窗")

        # ---------- 全局快速跟进页：表格 ----------
        # 显式带 ?view=table：快速跟进默认是看板（2026-12-20 定的），
        # 这个脚本要测的是表格行点开弹窗。
        as_user(page, LEAD, "/follow-ups?view=table")
        ok(
            page.locator(".vxe-body--row").count() >= 1,
            "快速跟进表格有数据",
        )
        click_title_cell(page)
        page.wait_for_timeout(900)
        ok(modal(page).count() == 1, "快速跟进表格点行打开弹窗")
        if modal(page).count():
            t2 = modal(page).inner_text()
            ok("事件时间线" in t2 or "处理记录" in t2, "快速跟进弹窗里有处理记录")
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)

        # ---------- 终态工单：没有可用的状态流转 ----------
        page.evaluate(
            """(id) => {
              const rows = [...document.querySelectorAll('.vxe-body--row')];
              const row = rows.find((r) => r.innerText.includes('已关闭'));
              if (!row) throw new Error('找不到已关闭的工单行');
              const td = [...row.querySelectorAll('td')].find((el) => {
                const rect = el.getBoundingClientRect();
                return rect.width > 0 && rect.height > 0 && el.innerText.trim() === 'P1';
              });
              if (!td) throw new Error('找不到已关闭工单的行单元格');
              td.click();
            }""",
            FU_CLOSED,
        )
        page.wait_for_timeout(900)
        if modal(page).count():
            t_closed = modal(page).inner_text()
            ok("已到终态" in t_closed or "已结束，不能再改" in t_closed, "终态工单提示没有可用的状态流转")
            ok(
                page.locator(".n-modal .n-button--primary-type").count() == 0,
                "终态工单没有主操作按钮",
            )
        else:
            ok(False, "终态工单弹窗没打开")
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)

        # ---------- 全局快速跟进页：看板 ----------
        page.goto(f"{UI}/follow-ups?view=board")
        page.reload()
        page.wait_for_timeout(1600)
        cards = page.locator(".card")
        ok(cards.count() >= 1, f"看板有 {cards.count()} 张卡片")
        if cards.count():
            # 点标题而不是卡片中心：卡片右下角是「改状态…」按钮
            page.locator(".card .card-title").first.click()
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
                rej = page.evaluate(
                    """() => {
                      const el = document.querySelector('.n-modal .rej-title');
                      return el ? getComputedStyle(el).fontSize : null;
                    }"""
                )
                ok(rej == "18px", f"判打回标题 18px（实得 {rej}）")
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
