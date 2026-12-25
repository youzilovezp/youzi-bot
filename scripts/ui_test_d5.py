#!/usr/bin/env python3
"""D5 实测：侧栏分组（业务/管理）+ 实体名 + catch-all 404 与 activeKey 不高亮。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright
from ui_browser import launch_browser  # noqa: E402

import ui_testkit as M

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")


def menu_groups(pg):
    return pg.evaluate(
        """() => [...document.querySelectorAll('.n-menu-item-group')].map(g => ({
            title: ((g.querySelector('.n-menu-item-group-title') || {}).innerText || '').trim(),
            items: [...g.querySelectorAll('.n-menu-item-content')].map(e => e.innerText.trim()),
        }))"""
    )


def selected(pg):
    return [
        e.inner_text().strip()
        for e in pg.locator(".n-menu-item-content--selected").all()
    ]


def main():
    with sync_playwright() as p:
        b = launch_browser(p)
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text[:120]) if m.type == "error" else None)

        M.as_user(pg, "admin", "/projects")

        # 1. 侧栏分成两组：业务 / 管理
        groups = menu_groups(pg)
        M.ok([g["title"] for g in groups] == ["业务", "管理"], f"侧栏两组（业务/管理）（{groups}）")
        biz = next((g for g in groups if g["title"] == "业务"), {"items": []})
        mng = next((g for g in groups if g["title"] == "管理"), {"items": []})
        # 2026-12-24 角色改造后管理员的侧栏：
        # 「验收」回到侧栏了（验收页恢复了），
        # 「缺陷」也一直有一个独立入口。
        M.ok(
            biz["items"] == ["看板", "项目", "验收", "缺陷"],
            f"管理员业务组：看板/项目/验收/缺陷（{biz['items']}）",
        )
        # 管理组（admin 视角）：度量 / 通知 / 人员 / 空间 / 设置
        M.ok(
            mng["items"] == ["度量", "通知", "人员", "空间", "设置"],
            f"管理组：度量/通知/人员/空间/设置（{mng['items']}）",
        )

        # 2. 页面标题用同一套实体名（导航与 h2 一致）
        M.as_user(pg, "admin", "/acceptance")
        # 侧栏入口叫「验收」，页面标题与 document.title 也用同一个词 ——
        # 导航与 h2 用词不一致的话，用户会以为是两个页面。
        M.ok(pg.locator("#page-title").inner_text().strip() == "验收", "验收页 h2 是「验收」")
        M.ok("验收" in pg.title(), f"document.title 用「验收」（{pg.title()}）")
        M.ok(selected(pg) == ["验收"], f"验收高亮（{selected(pg)}）")

        M.as_user(pg, "admin", "/board")
        M.ok(pg.locator("#page-title").inner_text().strip() == "看板", "看板页 h2 是「看板」")
        M.ok("看板" in pg.title(), f"document.title 用「看板」（{pg.title()}）")
        M.ok(selected(pg) == ["看板"], f"看板高亮（{selected(pg)}）")

        # 3. 未知路由：明确的「页面不存在」态，不是空壳
        pg.goto(f"{UI}/nonexistent-page")
        pg.wait_for_timeout(1200)
        main_txt = pg.locator("main").inner_text()
        M.ok("页面不存在" in main_txt, "未知路由渲染「页面不存在」态")
        M.ok(pg.locator("#page-title").inner_text().strip() == "页面不存在", "未知路由有页面标题")
        M.ok("页面不存在" in pg.title(), f"document.title 是页面不存在（{pg.title()}）")
        M.ok(pg.locator(".n-menu-item-content--selected").count() == 0, "未知路由侧栏不高亮任何项")

        # 4. 从「页面不存在」页能走回正常页面
        # 按钮在 NotFound 页上，回首页（首页 = /board）。
        pg.locator("button:has-text('回到看板')").first.click()
        pg.wait_for_timeout(800)
        M.ok(pg.url.endswith("/board"), f"点「回到看板」回到 /board（{pg.url}）")
        M.ok(selected(pg) == ["看板"], f"回到看板后高亮「看板」（{selected(pg)}）")

        # 5. 非 lead 的管理组没有改记录、也没有人员管理（都是管理员专属）
        M.as_user(pg, "dev", "/projects")
        dev_groups = menu_groups(pg)
        dev_mng = next((g for g in dev_groups if g["title"] == "管理"), {"items": []})
        M.ok(
            "纠错" not in dev_mng["items"] and "改记录" not in dev_mng["items"],
            f"非 lead 管理组没有改记录（{dev_mng['items']}）",
        )
        M.ok("人员" not in dev_mng["items"], f"非 lead 管理组没有人员（{dev_mng['items']}）")
        # 2026-12-24 角色改造后研发的侧栏：看板 / 项目 / 缺陷 / 设置 / 通知。
        # 研发没有「度量」菜单（度量只给产品与管理员），
        # 所以管理组只剩：通知 / 设置。
        M.ok(
            dev_mng["items"] == ["通知", "设置"],
            f"研发管理组只有通知/设置（{dev_mng['items']}）",
        )

        # 401 是登录前时序，不算运行时错误
        real = [e for e in errs if "401" not in e and "403" not in e]
        M.ok(not real, f"无控制台错误（{real[:2]}）")
        b.close()

    print(f"\n通过 {len(M.passed)} 项，失败 {len(M.failed)} 项")
    for x in M.failed:
        print("  -", x)
    sys.exit(1 if M.failed else 0)


if __name__ == "__main__":
    main()
