#!/usr/bin/env python3
"""第五轮回归：「我的工作」入口 + 筛选后空列压窄 + 拖拽落点仍在。

对应本轮改动（docs/14-ui-review.md 第五轮）：
1. 快速跟进页顶部按角色给一个「我的工作」一键入口（研发/验收人/管理员各不相同）；
2. 看板筛选后，空列压窄而不是隐藏 —— 隐藏会让拖拽失去落点；
3. 只剩一列有卡时，列里的卡片排成网格（首屏 4 张 → 12 张）；
4. 项目页顶部按角色给「我接手的」项目卡。

要点（每条都对应一个具体会坏的地方）：
- 空列必须**还在**（拖拽落点），只是变窄 —— 断言列数量不变；
- 空列压窄后不能造成横向溢出（实测过 260px 网格撑破 96px 窄条）；
- 「我的工作」计数为 0 时不显示入口（恒 0 的卡是摆设）；
- 筛选状态写进 URL（刷新/分享/后退都还在）。

用法：
    PMTOOL_UI=http://127.0.0.1:5273 PMTOOL_API=http://127.0.0.1:5800 \
        python3 scripts/ui_test_mywork.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright  # noqa: E402

import ui_testkit as M  # noqa: E402
from ui_testkit import api  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")
API = os.environ.get("PMTOOL_API", "http://127.0.0.1:5800")

# 种子里的账号（ui_full_seed / ui_scroll_seed 一致）
ACCOUNTS = {
    "admin": ("admin", "admin"),
    "dev": ("lisi", "dev123456"),
    "qa": ("wangfang", "qa123456"),
    "pm": ("zhangmin", "pm123456"),
}


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        errs: list[str] = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on(
            "console",
            lambda m: errs.append(m.text[:120]) if m.type == "error" else None,
        )

        # ------------------------------------------------------------------
        print("\n[1] 研发视角：跟进页有「我负责的」入口")
        M.as_user(pg, "dev", "/follow-ups")
        pg.wait_for_timeout(1500)
        btn = pg.locator(".fu-mywork-btn")
        M.ok(btn.count() == 1, "有「我的工作」入口")
        if btn.count():
            label = btn.first.inner_text().replace("\n", " ")
            M.ok("我负责的" in label, f"研发的入口叫「我负责的」（实际 {label!r}）")
            M.ok("还没做完" in (pg.locator(".fu-mywork-note").inner_text()), "入口旁说清范围")

            # 点一下：URL 写入 + 列表变少
            before = pg.locator(".wi-card").count()
            btn.first.click()
            pg.wait_for_timeout(1200)
            M.ok("mine=1" in pg.url, f"筛选写进 URL（{pg.url}）")
            after = pg.locator(".wi-card").count()
            M.ok(after <= before, f"点开后只留自己的（{before} → {after}）")

            # 再点一下取消
            pg.locator(".fu-mywork-btn").click()
            pg.wait_for_timeout(1000)
            M.ok("mine=1" not in pg.url, "再点一次取消筛选")

        # ------------------------------------------------------------------
        print("\n[2] 筛选后：空列压窄但保留（拖拽落点）+ 无横向溢出")
        M.as_user(pg, "dev", "/follow-ups?mine=1")
        pg.wait_for_timeout(1600)
        cols = pg.locator(".col")
        M.ok(cols.count() == 4, f"四个状态列都还在（实际 {cols.count()}）—— 隐藏会让拖拽没落点")

        widths = pg.evaluate(
            """() => [...document.querySelectorAll('.col')].map(c => ({
                key: c.getAttribute('data-col'),
                w: Math.round(c.getBoundingClientRect().width),
                empty: c.classList.contains('col--empty'),
                overflow: c.scrollWidth > c.clientWidth + 1
            }))"""
        )
        empty_cols = [c for c in widths if c["empty"]]
        M.ok(
            all(c["w"] <= 120 for c in empty_cols),
            f"空列压窄到 ≤120px（实际 {[c['w'] for c in empty_cols]}）",
        )
        M.ok(
            all(not c["overflow"] for c in widths),
            f"没有列内容溢出（{[c['key'] for c in widths if c['overflow']]}）",
        )

        board_overflow = pg.evaluate(
            """() => {
                const b = document.querySelector('.board');
                return b ? b.scrollWidth > b.clientWidth + 1 : false;
            }"""
        )
        M.ok(not board_overflow, "看板没有横向溢出")

        page_overflow = pg.evaluate(
            "() => document.documentElement.scrollWidth > window.innerWidth + 1"
        )
        M.ok(not page_overflow, "页面没有横向溢出")

        # ------------------------------------------------------------------
        print("\n[3] 只剩一列有卡时，卡片排成网格（首屏能看更多）")
        list_cols = pg.evaluate(
            """() => {
                const l = document.querySelector('.col:not(.col--empty) .list');
                if (!l) return null;
                return getComputedStyle(l).gridTemplateColumns.split(' ').length;
            }"""
        )
        M.ok(
            list_cols is None or list_cols >= 2,
            f"宽列里的卡片排成多列（{list_cols} 列）",
        )

        # ------------------------------------------------------------------
        print("\n[3b] 窄屏（1024）：有卡的那列要独占一行，不能被空窄条抢走宽度")
        pg.set_viewport_size({"width": 1024, "height": 900})
        pg.reload()
        pg.wait_for_timeout(1600)
        narrow = pg.evaluate(
            """() => {
                const col = document.querySelector('.col:not(.col--empty)');
                const board = document.querySelector('.board');
                if (!col) return null;
                const list = col.querySelector('.list');
                return {
                    colW: Math.round(col.getBoundingClientRect().width),
                    listCols: getComputedStyle(list).gridTemplateColumns.split(' ').length,
                    boardOverflow: board.scrollWidth > board.clientWidth + 1,
                };
            }"""
        )
        M.ok(narrow is not None, "窄屏下能取到有卡的列")
        if narrow:
            M.ok(
                narrow["colW"] >= 600,
                f"窄屏下有卡的列够宽（{narrow['colW']}px）",
            )
            M.ok(narrow["listCols"] >= 2, f"窄屏下卡片仍排成多列（{narrow['listCols']} 列）")
            M.ok(not narrow["boardOverflow"], "窄屏下看板没有横向溢出")
        pg.set_viewport_size({"width": 1440, "height": 900})
        pg.reload()
        pg.wait_for_timeout(1200)

        # ------------------------------------------------------------------
        print("\n[4] 验收人视角：入口叫「等我确认」")
        M.as_user(pg, "qa", "/follow-ups")
        pg.wait_for_timeout(1500)
        qa_btn = pg.locator(".fu-mywork-btn")
        # 入口按设计只在「有我的事」时出现（v-if="myWork"）：
        # 验收人没有待确认工单时，不该凭空给一个点进去是空的入口。
        # 所以先看接口里有没有待确认工单，再决定断言方向。
        qa_items = api("/api/follow-ups", "qa") or []
        # 验收人的「等我确认」= 所有待确认的工单（不限负责人，
        # 见 FollowUps.vue 的 myScopeSpec：qa 走 status=['待确认']）。
        qa_has = any(r.get("status") == "待确认" for r in qa_items)
        if qa_has:
            M.ok(qa_btn.count() == 1, "验收人有待确认工单时就有入口")
        else:
            M.ok(qa_btn.count() == 0, "验收人没有待确认工单时不给空入口")
        if qa_btn.count():
            label = qa_btn.first.inner_text().replace("\n", " ")
            M.ok("等我确认" in label, f"验收人的入口叫「等我确认」（实际 {label!r}）")

        # ------------------------------------------------------------------
        print("\n[5] 项目页：研发有「我接手的」卡")
        M.as_user(pg, "dev", "/projects")
        pg.wait_for_timeout(1600)
        mine_kpi = pg.locator(".kpi", has_text="我接手的")
        M.ok(mine_kpi.count() == 1, "项目页有「我接手的」卡")
        if mine_kpi.count():
            mine_kpi.first.click()
            pg.wait_for_timeout(1200)
            M.ok("mine=1" in pg.url, "点卡写进 URL")
            chip = pg.locator(".filter-chip", has_text="只看我接手的")
            M.ok(chip.count() == 1, "筛选条件有可见的 chip（用户知道自己被筛了什么）")

        # ------------------------------------------------------------------
        print("\n[6] 管理员：没接手项目就不显示那张卡")
        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(1600)
        M.ok(
            pg.locator(".kpi", has_text="我接手的").count() == 0,
            "管理员没接手项目时不显示「我接手的」（恒 0 的卡是摆设）",
        )

        # ------------------------------------------------------------------
        real = [e for e in errs if "401" not in e and "403" not in e]
        M.ok(not real, f"无控制台错误（{real[:2]}）")
        b.close()

    print(f"\n通过 {len(M.passed)} 项，失败 {len(M.failed)} 项")
    for x in M.failed:
        print("  -", x)
    return 1 if M.failed else 0


if __name__ == "__main__":
    sys.exit(main())
