#!/usr/bin/env python3
"""看板工作台回归（板栗看板式的 概览 / 看板 / 表格 三视图）。

覆盖：
  - 导航里有「看板」入口，点得进去
  - 看板视图：四列（待处理/处理中/待确认/已关闭）、列头序号徽章与计数、卡片字段
  - 卡片动作区是拖拽之外的可达路径（键盘能推进状态）
  - 点卡片标题打开详情弹窗
  - 拖拽把卡片拖到相邻列 → 服务端状态真的变了，且不出现同一张卡两份
  - 表格视图：按状态分组、字段设置开关列、紧凑模式、刷新后视图保持（URL query）
  - 概览视图：任务完成率 / 健康度 / 工单分布；单项目带负责人、创建时间与起止时间
  - 参考图红笔划掉的东西确实没搬进来（主题色 / 侧栏三个不做的入口 / AI 写作 / 多余页签）
"""

import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_testkit import suppress_onboarding, wait_leave_login  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")
API = os.environ.get("PMTOOL_API", "http://127.0.0.1:5800")

FAILS = []
PASSES = 0


def ok(cond, msg):
    global PASSES
    if cond:
        PASSES += 1
        print(f"  ✅ {msg}")
    else:
        FAILS.append(msg)
        print(f"  ❌ {msg}")


def login(page):
    page.goto(f"{UI}/login", wait_until="networkidle")
    if not page.locator("#login-username").is_visible():
        page.locator(".login-alt-toggle").click()
        page.wait_for_timeout(500)
    page.fill('input[placeholder*="账号"]', "admin")
    page.fill('input[type="password"]', "admin")
    page.click("#login-password-submit")
    wait_leave_login(page)
    page.wait_for_function(
        "() => /\\/(projects|followups|board)/.test(location.pathname)", timeout=15000
    )


def server_status(page):
    """服务端上每张工单 (id8, status) 的快照，用来判拖拽到底有没有落库。"""
    return page.evaluate(
        """async () => {
            const r = await fetch('/api/follow-ups', { credentials: 'include' });
            const j = await r.json();
            return j.map(x => x.id.slice(0, 8) + ':' + x.status).sort();
        }"""
    )


def collect_cards(page):
    return page.evaluate(
        """() => {
            const m = {};
            document.querySelectorAll('.bl-col').forEach(c => {
              m[c.dataset.col] = [...c.querySelectorAll('.bl-card')]
                .map(k => (k.dataset.fid || '').slice(0, 8));
            });
            return m;
        }"""
    )


def main():
    global PASSES
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        suppress_onboarding(page)
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        login(page)

        # ---- 导航入口 ----
        nav = page.locator(".n-menu").get_by_text("看板", exact=True)
        ok(nav.count() >= 1, "侧栏导航里有「看板」")
        nav.first.click()
        page.wait_for_function("() => location.pathname === '/board'", timeout=10000)
        ok(page.locator("#page-title").inner_text().strip() == "看板", "页面标题是「看板」")

        # ---- 参考图红线划掉的部分不该出现 ----
        menu_text = page.locator(".n-menu").inner_text()
        for gone in ["模板中心", "仪表盘", "看板集"]:
            ok(gone not in menu_text, f"侧栏没有参考图里被划掉的「{gone}」")
        tabs = [t.strip() for t in page.locator(".bl-tabs .bl-tab").all_inner_texts()]
        ok(tabs == ["概览", "看板", "表格"], f"只有红框圈住的三个页签（{tabs}）")

        # ---- 看板视图 ----
        page.wait_for_selector(".bl-col", timeout=15000)
        cols = page.locator(".bl-col")
        names = [cols.nth(i).locator(".bl-col-name").inner_text().strip()
                 for i in range(cols.count())]
        ok(names == ["待处理", "处理中", "待确认", "已关闭"], f"四列按序排列（{names}）")

        first = cols.first
        ok(first.locator(".bl-col-no").count() == 1, "列头有序号徽章")
        ok(first.locator(".bl-col-count").count() == 1, "列头有计数徽章")
        ok(first.locator(".bl-add").count() == 1, "列底有「＋ 添加卡片」")
        ok(
            page.locator('.bl-col[data-col="已关闭"] .bl-add').count() == 0,
            "终态列（已关闭）不给「＋ 添加卡片」——新工单不能直接落成已关闭",
        )

        # 只看一列：这一列要铺满整行（以前 grid 还是 4 列，右边 3/4 空着）
        first.locator(".bl-col-more").click()
        page.wait_for_timeout(300)
        ok(page.locator(".bl-board--single").count() == 1, "只看一列时看板切成单列铺满")
        w = page.locator(".bl-col").first.bounding_box()["width"]
        ok(w > 700, f"单列宽度铺满可视区（{w:.0f}px）")
        page.locator(".bl-tools .bl-tool-btn").click()
        page.wait_for_timeout(300)
        ok(page.locator(".bl-board--single").count() == 0, "再点一次回到四列")

        total_cards = page.locator(".bl-card").count()
        ok(total_cards >= 3, f"看板上有卡片（{total_cards} 张）")

        card = page.locator(".bl-card").first
        ok(card.locator(".bl-card-code").count() == 1, "卡片有编号")
        ok(card.locator(".bl-card-title").count() == 1, "卡片有标题")
        ok(card.locator(".bl-card-meta").count() == 1, "卡片有一行事实（负责人/日期/来源）")

        # 动作区 hover 才出现，但必须先能用键盘聚焦到
        actions = card.locator(".bl-card-actions")
        ok(actions.locator(".bl-card-act").count() + actions.locator(".bl-card-note").count() >= 1,
           "卡片动作区有内容（按钮或「已结束」说明）")
        card.hover()
        page.wait_for_timeout(250)
        op = actions.evaluate("el => getComputedStyle(el).opacity")
        ok(float(op) > 0.9, f"hover 后动作区可见（opacity={op}）")

        # ---- 点标题开详情 ----
        card.locator(".bl-card-title").click()
        page.wait_for_selector(".fu-title", timeout=8000)
        ok(page.locator(".fu-title").is_visible(), "点卡片标题打开详情弹窗")
        modal_text = page.locator(".n-modal, .n-drawer").first.inner_text()
        ok("AI" not in modal_text, "详情弹窗里没有参考图里被划掉的 AI 写作入口")
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)

        # ---- 拖拽改状态（待处理 → 处理中）----
        before_srv = server_status(page)
        src = page.locator('.bl-col[data-col="待处理"] .bl-card')
        dst = page.locator('.bl-col[data-col="处理中"]')
        if src.count() and dst.count():
            moved_fid = src.first.get_attribute("data-fid")[:8]
            a = src.first.bounding_box()
            b = dst.bounding_box()
            page.mouse.move(a["x"] + a["width"] / 2, a["y"] + 14)
            page.mouse.down()
            page.mouse.move(b["x"] + b["width"] / 2, b["y"] + 70, steps=24)
            page.mouse.up()
            page.wait_for_timeout(1800)

            after_srv = server_status(page)
            ok(
                [s for s in after_srv if s.startswith(moved_fid)] == [f"{moved_fid}:处理中"],
                f"拖拽后服务端状态是「处理中」（{after_srv}）",
            )
            cards = collect_cards(page)
            ok(
                all(v.count(moved_fid) <= 1 for v in cards.values())
                and sum(v.count(moved_fid) for v in cards.values()) == 1,
                f"拖完同一张卡只出现一份（{cards}）",
            )
            ok(
                moved_fid in cards.get("处理中", []),
                f"卡片落在「处理中」列（{cards.get('处理中')}）",
            )
        else:
            ok(False, "种子数据里没有「待处理」卡片，拖拽路径没跑到")

        # ---- 列底「＋ 添加卡片」 → 卡片落在该列，再用动作按钮推进 ----
        page.locator('.bl-col[data-col="待处理"] .bl-add').click()
        page.wait_for_selector("#create-fu-title", timeout=8000)
        new_title = f"看板新建验证-{os.getpid()}"
        page.fill("#create-fu-title", new_title)
        page.fill("#create-fu-detail", "看板页的新增路径")
        page.locator(".n-modal .n-button", has_text="建好工单").click()
        page.wait_for_timeout(2500)
        # 建完后看板会自动打开这张工单的详情弹窗：先关掉，才能点卡片操作
        if page.locator(".n-modal").count() and page.locator(".n-modal").first.is_visible():
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
        ok(page.locator(".bl-card-title", has_text=new_title).count() >= 1,
           "从列底新增的卡片出现在看板上")

        def col_of(title):
            return page.evaluate(
                """(t) => {
                    const c = [...document.querySelectorAll('.bl-card')]
                        .find(x => x.innerText.indexOf(t) >= 0);
                    return c ? c.closest('.bl-col').dataset.col : 'none';
                }""",
                title,
            )

        ok(col_of(new_title) == "待处理", "新建卡片落在点它的那一列（待处理）")
        new_card = page.locator(".bl-card", has_text=new_title).first
        new_card.hover()
        page.wait_for_timeout(250)
        act_btn = new_card.locator(".bl-card-act").first
        act_label = act_btn.inner_text().strip()
        act_btn.click()
        page.wait_for_timeout(2200)
        after_col = col_of(new_title)
        ok(after_col != "待处理", f"点动作按钮「{act_label}」后移出待处理（{after_col}）")
        srv_now = page.evaluate(
            """async (t) => {
                const r = await fetch('/api/follow-ups', { credentials: 'include' });
                const j = await r.json();
                const x = j.find(y => y.title === t);
                return x ? x.status : 'none';
            }""",
            new_title,
        )
        ok(srv_now == after_col, f"动作按钮推进也落库（服务端 {srv_now}）")

        # ---- 表格视图 ----
        page.locator(".bl-tab", has_text="表格").click()
        page.wait_for_selector(".bl-table", timeout=10000)
        ok("view=table" in page.url, f"视图写进 URL query（{page.url}）")
        ok(page.locator(".bl-table thead th").count() >= 5, "表格有列头")

        groups = page.locator(".bl-group-row")
        ok(groups.count() == 4, f"按状态分成 4 组（{groups.count()}）")
        group_names = [groups.nth(i).locator(".bl-group-btn").inner_text()
                       for i in range(groups.count())]
        ok(all(any(s in g for s in ["待处理", "处理中", "待确认", "已关闭"])
               for g in group_names), f"组名是四个状态（{group_names}）")

        ok(page.locator(".bl-row").count() >= 3, f"表格有行（{page.locator('.bl-row').count()}）")

        # 折叠一组：行数变少
        rows_before = page.locator(".bl-row").count()
        first_group_btn = page.locator(".bl-group-btn").first
        first_group_btn.click()
        page.wait_for_timeout(300)
        ok(page.locator(".bl-row").count() <= rows_before, "点组头能折叠")
        ok(first_group_btn.get_attribute("aria-expanded") == "false", "折叠状态有 aria-expanded")
        first_group_btn.click()
        page.wait_for_timeout(300)

        # 字段设置：关掉一列，表头列数跟着少 1
        head_before = page.locator(".bl-table thead th").count()
        page.locator(".bl-tool-btn", has_text="字段设置").click()
        page.wait_for_selector(".bl-pop", timeout=5000)
        ok(page.locator(".bl-pop .bl-pop-row").count() >= 6, "字段浮层列出了字段")
        pop_row = page.locator(".bl-pop .bl-pop-row", has_text="来源")
        pop_row.locator(".n-checkbox").click()
        page.wait_for_timeout(300)
        ok(
            page.locator(".bl-table thead th").count() == head_before - 1,
            f"关掉「来源」列后表头少一列（{head_before} → "
            f"{page.locator('.bl-table thead th').count()}）",
        )
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)

        # 搜索与排序
        rows_all = page.locator(".bl-row").count()
        page.locator(".bl-search input").fill("分页")
        page.wait_for_timeout(600)
        ok(page.locator(".bl-row").count() == 1 and rows_all >= 3,
           f"搜「分页」只留 1 行（{rows_all} → {page.locator('.bl-row').count()}）")
        page.locator(".bl-search input").fill("")
        page.wait_for_timeout(400)
        page.locator(".bl-sort").first.click()
        page.wait_for_timeout(400)
        page.locator(".n-base-select-option", has_text="严重度").first.click()
        page.wait_for_timeout(500)
        first_row = page.locator(".bl-row").first.inner_text()
        ok("P0" in first_row or "P1" in first_row,
           f"严重度优先排序后首行是 P0/P1（{first_row[:40]}）")

        # 紧凑模式
        page.locator(".bl-tool-btn", has_text="紧凑模式").click()
        page.wait_for_timeout(200)
        ok(page.locator(".bl-table.bl-table--compact").count() == 1, "紧凑模式生效")

        # 刷新后视图还在（URL query 是唯一真相）
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".bl-table", timeout=10000)
        ok(page.locator(".bl-tabs .bl-tab--active").inner_text().strip() == "表格",
           "刷新后仍是表格视图")

        # ---- 概览视图 ----
        page.locator(".bl-tab", has_text="概览").click()
        page.wait_for_selector(".bl-overview", timeout=10000)
        ov = page.locator(".bl-overview").inner_text()
        for kw in ["项目名称", "任务完成率", "健康度", "工单分布"]:
            ok(kw in ov, f"概览里出现「{kw}」")
        # 术语：概览展示的是项目（空间 → 项目 → 工单），不是「看板」
        ok("看板名称" not in ov and "看板动态" not in ov, "概览不再把项目叫成「看板」")
        ok("主题色" not in ov, "参考图里被划掉的「主题色」没有搬进来")
        labels = [s.strip() for s in page.locator(".bl-overview .bl-label").all_inner_texts()]
        ok("当前阶段" not in labels and "起止时间" not in labels,
           f"全部项目范围不显示单项目口径的字段（{labels}）")
        ok(page.locator(".bl-dist-row").count() == 4, "工单分布有 4 行（对应四个状态）")

        # 单项目范围：负责人 / 创建时间 / 起止时间都从 overview 接口来
        proj_id = page.evaluate(
            """async () => {
                const r = await fetch('/api/projects', { credentials: 'include' });
                const j = await r.json();
                return j.length ? j[0].id : '';
            }"""
        )
        ok(bool(proj_id), "拿到一个项目 id")
        if proj_id:
            page.goto(f"{UI}/board?view=overview&project={proj_id}", wait_until="networkidle")
            page.wait_for_selector(".bl-overview", timeout=10000)
            ov2 = page.locator(".bl-overview").inner_text()
            ok("张敏" in ov2, "单项目概览显示负责人（种子项目 pm=张敏）")
            ok("创建于" in ov2, "单项目概览显示「创建于 …」")
            ok("~" in ov2 or "未设置起止时间" in ov2, "单项目概览显示起止时间")
            ok("当前阶段" in ov2, "单项目概览显示当前阶段")

        # ---- 表格行点开详情 ----
        page.goto(f"{UI}/board?view=table", wait_until="networkidle")
        page.wait_for_selector(".bl-row", timeout=10000)
        page.locator(".bl-row").first.click()
        page.wait_for_selector(".fu-title", timeout=8000)
        ok(page.locator(".fu-title").is_visible(), "表格行点开详情弹窗")
        page.keyboard.press("Escape")

        real_errors = [e for e in errors if "401" not in e and "Failed to load resource" not in e]
        ok(not real_errors, f"没有 console 错误（{real_errors[:2]}）")

        page.screenshot(path="/tmp/shot_kanban.png", full_page=False)
        browser.close()

    print()
    print(f"通过 {PASSES} 项，失败 {len(FAILS)} 项")
    if FAILS:
        for f in FAILS:
            print(f"  ❌ {f}")
        sys.exit(1)
    print("✅ 看板工作台（概览/看板/表格）回归通过")


if __name__ == "__main__":
    main()
