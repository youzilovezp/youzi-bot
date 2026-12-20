#!/usr/bin/env python3
"""D2 实测：间距刻度 token 生效 + 重复 token 删除后颜色仍正确。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright

import ui_testkit as M

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")


def cs(page, sel, props):
    return page.evaluate(
        """([sel, props]) => {
            const el = document.querySelector(sel);
            if (!el) return null;
            const s = getComputedStyle(el);
            const o = {};
            for (const p of props) o[p] = s.getPropertyValue(p);
            return o;
        }""",
        [sel, props],
    )


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        M.as_user(pg, "admin", "/follow-ups?view=board")

        # 1. 看板列不铺 padding（列头自带分割线），列间距 20、卡片内边距 14、
        #    meta gap 8（2026-12-20 改版间距刻度）
        col = cs(pg, ".board .col", ["padding-top", "padding-left"])
        M.ok(col and col["padding-top"] == "0px", f"看板列无内边距（{col}）")
        board = cs(pg, ".board", ["gap"])
        M.ok(board and board["gap"] == "20px", f"看板列 gap 20（{board}）")
        card = cs(pg, ".board .card", ["padding-top"])
        M.ok(card and card["padding-top"] == "14px", f"卡片 padding 14（{card}）")
        meta = cs(pg, ".board .card .wi-meta", ["gap"])
        M.ok(meta and meta["gap"] == "8px", f"卡片 meta gap 8（{meta}）")
        legend = cs(pg, ".state-legend", ["gap"])
        M.ok(legend is None, f"看板不再重复状态图例（{legend}）")

        # 2. 文字色 token 迁移后仍是最新值；旧 token 已删
        cnt = cs(pg, ".board .col h3 .count", ["color"])
        M.ok(cnt and cnt["color"] == "rgb(101, 106, 109)", f"列计数用 --pm-ink-ghost（{cnt}）")
        old = pg.evaluate(
            """() => { const s = getComputedStyle(document.documentElement);
                return ['--pm-text-muted','--pm-text-secondary','--pm-border','--pm-gap-xs'].map(k => [k, s.getPropertyValue(k).trim()]) }"""
        )
        M.ok(all(v == "" for _, v in old), f"旧 token 已删除（{old}）")

        # 3. .inline-form 共享类（度量页）margin-bottom 12
        M.as_user(pg, "admin", "/metrics")
        f = cs(pg, ".inline-form", ["margin-bottom", "gap"])
        M.ok(f and f["margin-bottom"] == "12px", f".inline-form margin-bottom 12（{f}）")
        M.ok(f and f["gap"] == "8px", f".inline-form gap 8（{f}）")
        lbl = cs(pg, ".field-label", ["color"])
        M.ok(lbl and lbl["color"] == "rgb(82, 86, 89)", f".field-label 用 --pm-ink-faint（{lbl}）")

        # 4. 项目详情 tab 里的 inline-form 也走共享类（原先 TestRunsTab margin 10）
        M.as_user(pg, "admin", "/projects")
        pg.locator(".vxe-body--row").first.click()
        pg.wait_for_timeout(800)
        tf = cs(pg, ".inline-form", ["margin-bottom"])
        M.ok(tf and tf["margin-bottom"] == "12px", f"详情页 inline-form margin-bottom 12（{tf}）")

        M.ok(not errs, f"无控制台错误（{errs[:2]}）")
        b.close()
    print(f"\n通过 {len(M.passed)} 项，失败 {len(M.failed)} 项")
    for x in M.failed:
        print("  -", x)
    sys.exit(1 if M.failed else 0)


if __name__ == "__main__":
    main()
