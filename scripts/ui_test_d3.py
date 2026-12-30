#!/usr/bin/env python3
"""D3 实测：顶部说明逐条判定（删编号 / 收进帮助入口）+ .note 降 caption 档。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright
from ui_browser import launch_browser  # noqa: E402

import ui_testkit as M

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")


def main_text(pg):
    return pg.locator("main").inner_text()


def main():
    with sync_playwright() as p:
        b = launch_browser(p)
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text[:120]) if m.type == "error" else None)

        # ------------------------------------------------------------------
        # 1. 顶部说明已判定：引用文档编号的句子、移到帮助的句子不再占首屏
        # ------------------------------------------------------------------
        M.as_user(pg, "admin", "/projects")
        pg.wait_for_timeout(800)

        # 这些是**技术语言**（列的实现方式、口径术语）。文案重写成白话后
        # 它们不该再出现；但「页面上有说明」本身是对的，所以只断言
        # 技术语言消失，不断言整段说明消失。
        gone = {
            "/projects": ["健康度信号做成列", "派生"],
            "/acceptance": ["待我验收 / 全部轮次"],
            "/board": ["看板 + 表格双视图"],
            "/metrics": ["手算对账", "口径版本"],
            "/corrections": ["纠错改的是业绩口径"],
            "/notifications": ["我的订阅", "订阅你想收到的通知"],
            "/settings": ["默认用飞书登录（登录页）"],
        }
        for path, phrases in gone.items():
            M.as_user(pg, "admin", path)
            pg.wait_for_timeout(500)
            txt = main_text(pg)
            M.ok(
                all(x not in txt for x in phrases),
                f"{path} 顶部说明已收走（残留 {[x for x in phrases if x in txt]}）",
            )

        # 全局：可见文本里没有内部文档编号
        doc_refs = []
        for path in ["/projects", "/acceptance", "/board", "/metrics", "/settings"]:
            M.as_user(pg, "admin", path)
            pg.wait_for_timeout(300)
            txt = main_text(pg)
            for bad in ["06-ui-reference", "docs/01", "docs/11", "§"]:
                if bad in txt:
                    doc_refs.append(f"{path}:{bad}")
        M.ok(not doc_refs, f"可见文本里没有内部文档编号（{doc_refs[:4]}）")

        # 2. 权限类顶部说明（首次进入即知）仍留在顶部
        M.as_user(pg, "admin", "/users")
        pg.wait_for_timeout(600)
        utxt = main_text(pg)
        # 权限类说明保留，但用白话（不再用「lead」这种角色代码）
        M.ok(
            "只有" in utxt and ("管理" in utxt or "能管" in utxt),
            "人员页仍保留权限类顶部说明",
        )
        M.ok("建号、改角色、停用与重置密码" not in utxt, "人员页说明已精简（不再复述页面内容）")

        # 3. 度量页说清数的是什么（需求总数/已完成/到期/逾期）
        M.as_user(pg, "admin", "/metrics?tab=followups")
        pg.wait_for_timeout(600)
        mtxt = main_text(pg)
        M.ok(
            "需求总数" in mtxt and "已逾期" in mtxt,
            "度量页说清数的是什么（需求统计口径）",
        )

        # 4. .yz-note 降到 caption 档（12px），且颜色仍走 --yz-ink-ghost。
        # 断言 token 而不是具体色值：塞一个探针元素读 var(--yz-ink-ghost) 的计算色
        # 再与 .yz-note 比（2026-12-29 换色板后，写死 rgb 会误报）。
        note = pg.evaluate(
            """() => {
                const el = document.querySelector('.yz-note')
                if (!el) return null
                const s = getComputedStyle(el)
                const probe = document.createElement('span')
                probe.style.color = 'var(--yz-ink-ghost)'
                document.body.appendChild(probe)
                const want = getComputedStyle(probe).color
                probe.remove()
                return { fontSize: s.fontSize, color: s.color, want }
            }"""
        )
        M.ok(note and note["fontSize"] == "12px", f".yz-note 降到 caption 档 12px（{note}）")
        M.ok(
            note and note["color"] == note["want"],
            f".yz-note 走 --yz-ink-ghost（{note['color'] if note else None} / token {note['want'] if note else None}）",
        )

        # 5. 统一帮助入口：侧栏「用法说明」按钮 → 弹窗含全部口径
        # 侧栏底部有两个 .yz-sider__link（用法说明、退出登录），要按文字收窄
        link = pg.locator(".yz-sider__link").filter(has_text="用法说明")
        M.ok(
            link.count() == 1 and "用法说明" in link.inner_text(),
            "侧栏有「用法说明」入口",
        )
        link.click()
        pg.wait_for_timeout(400)
        # n-modal 没有预设容器时，n-card 自己就是 [role="dialog"]（同一个 div：
        # class="n-card n-card--bordered n-modal help-card"）。
        modal = pg.locator(".help-card")
        M.ok(modal.count() == 1, "口径说明弹窗已打开")
        secs = pg.locator(".help-card .help-sec").count()
        M.ok(secs >= 9, f"帮助弹窗列出全部口径条目（{secs} 条）")
        mt = pg.locator(".help-card").inner_text()
        # 帮助文案会被重写成白话，按语义锚点断言，不绑死整句。
        for key, anchors in [
            ("项目卡在哪", ("卡在哪", "高优先级")),
            ("团队层出比率、个人层只出事实清单", ("一次通过率", "不折算比率", "不排名")),
            ("纠错改的是业绩口径", ("之前登记错", "原记录不会消失", "修改原因")),
        ]:
            M.ok(any(a in mt for a in anchors), f"帮助弹窗含「{key}」")
        # 关闭按钮能关（2026-12-30 换成 Reka 弹窗后没有 .help-foot 了，按文字定位）
        pg.locator(".help-card button", has_text="关闭").first.click()
        pg.wait_for_timeout(400)
        M.ok(pg.locator(".help-card").count() == 0, "点关闭按钮后弹窗关闭")

        # 6. 项目详情：说明删净，tab 内说明也收进帮助
        M.as_user(pg, "admin", "/projects")
        pg.locator(".vxe-body--row").first.click()
        pg.wait_for_timeout(900)
        dtxt = main_text(pg)
        M.ok("5 个 Tab：" not in dtxt, "项目详情不再复述 Tab 清单")
        pg.locator(".yz-tabs__trigger:has-text('需求')").first.click()
        pg.wait_for_timeout(500)
        M.ok("正文在外部系统" not in main_text(pg), "需求 Tab 顶部说明已收走")
        # 「验收轮次」Tab 已随 7b8871f 移除（后端轮次表与指标口径保留），
        # 这里改成盯它没有回来，避免脚本留着旧断言红着。
        M.ok(
            pg.locator(".yz-tabs__trigger:has-text('验收轮次')").count() == 0,
            "验收轮次 Tab 已移除，没回来",
        )

        # 401/403 是首屏还没设 localStorage 的时序（登录前 /api/auth/me），不算运行时错误
        real = [e for e in errs if "401" not in e and "403" not in e]
        M.ok(not real, f"无控制台错误（{real[:2]}）")
        b.close()

    print(f"\n通过 {len(M.passed)} 项，失败 {len(M.failed)} 项")
    for x in M.failed:
        print("  -", x)
    sys.exit(1 if M.failed else 0)


if __name__ == "__main__":
    main()
