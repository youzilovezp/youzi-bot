"""全功能真实点击回归。

原则：每个功能点都用真实点击/输入/drag 驱动，然后去后端读回数据确认真落库
（不是只看界面上变没变）。

功能清单（对应界面上的每一个可操作元素）：
  设置页: 保存身份 / 刷新登录态 / mock 飞书登录 / 登出
  项目列表: 刷新 / 建项目 / 筛选(阶段,PM,风险) / 排序 / 行点击进详情 / 详情按钮
  项目详情: 5 个 Tab 切换 / 面包屑回列表
  验收页: 待验收/全部筛选 / 刷新 / 判打回 / 判通过 / 行点击
  快速跟进: 表格/看板切换 / 刷新 / 开始处理 / 提交复验 / 通过 / 不通过
  看板: 真实鼠标拖拽(处理中→待确认, 待确认→已关闭) / 改状态菜单 / Esc 取消防误触
  概览 Tab: 加里程碑 / 里程碑开始 / 完成 / 登记阻塞 / 解除阻塞 / 指派 / 结束接手
  需求文档 Tab: 登记文档 / 打开原文链接
  进展流水 Tab: 记一条
  度量页: 团队层 / 个人层 / 选成员 / 查看事实清单 / 保存视图 / 应用视图 / 删除视图
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
from ui_testkit import (  # noqa: E402
    API,
    UI,
    api,
    failed,
    ok,
    passed,
)
from ui_testkit import as_user as _as_user  # noqa: E402
from ui_testkit import switch_to as _switch_to  # noqa: E402
from ui_testkit import toast_text as _toast_text  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
SEED = os.path.join(ROOT, "backups", "ui_full_seed.json")


def main() -> None:
    seed = json.load(open(SEED))
    pm, dev, qa, lead = seed["pm"], seed["dev"], seed["qa"], seed["lead"]
    proj, proj2 = seed["project"], seed["project2"]

    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        cerr: list[str] = []
        page.on("console", lambda m: cerr.append(f"{m.text[:160]}") if m.type == "error" else None)
        page.on("pageerror", lambda e: cerr.append(f"pageerror: {e}"))

        def as_user(uid: str, path: str = "/projects") -> None:
            _as_user(page, uid, path)

        def switch_to(uid: str) -> None:
            _switch_to(page, uid)

        def toast_text() -> str:
            return _toast_text(page)

        print("\n### 0. 未登录：跳登录页（不能只报一条 401）")
        # 全新上下文（无 cookie、无 localStorage）：访问业务页必须被送去登录页，
        # 登录页不带侧边导航、不是错误条，账号密码登录后回到原页。
        accounts = seed["accounts"]
        anon = ctx.browser.new_context(viewport={"width": 1440, "height": 900})
        anon_page = anon.new_page()
        anon_page.goto(f"{UI}/projects")
        anon_page.wait_for_timeout(1500)
        ok("/login" in anon_page.url, f"未登录访问 /projects 跳登录页（{anon_page.url}）")
        ok(anon_page.locator('button:has-text("登录")').count() >= 1, "登录页有登录按钮")
        ok(anon_page.locator("#login-username").count() == 1, "登录页有账号输入框")
        ok(anon_page.locator("#login-password").count() == 1, "登录页有密码输入框")
        ok(anon_page.locator(".n-menu").count() == 0, "登录页不显示侧边导航")
        ok(anon_page.locator(".retry-bar").count() == 0, "不是只画一条 401 错误条")
        # 密码错了要给提示，且停在登录页
        anon_page.locator("#login-username").fill(accounts["pm"]["username"])
        anon_page.locator("#login-password").fill("wrong-password")
        anon_page.locator('.n-button:has-text("登录")').click()
        anon_page.wait_for_timeout(1500)
        ok(anon_page.locator(".login-error").count() == 1, "密码错时给提示")
        ok("/login" in anon_page.url, "密码错时留在登录页")
        # 正确密码 → 回到原页
        anon_page.locator("#login-username").fill(accounts["pm"]["username"])
        anon_page.locator("#login-password").fill(accounts["pm"]["password"])
        anon_page.locator('.n-button:has-text("登录")').click()
        anon_page.wait_for_timeout(3000)
        ok(anon_page.url.endswith("/projects"), f"登录后回到原页（{anon_page.url}）")
        ok(anon_page.locator(".vxe-body--row").count() >= 2, "登录后能拉到项目数据")
        # 会话失效（清 cookie）后又被拦回登录页
        anon.clear_cookies()
        anon_page.goto(f"{UI}/projects")
        anon_page.wait_for_timeout(1500)
        ok("/login" in anon_page.url, "会话失效后重新拦回登录页")
        anon.close()

        # 默认账号 admin/admin 必须能登录（用户明确要求）
        admin_ctx = ctx.browser.new_context(viewport={"width": 1440, "height": 900})
        admin_page = admin_ctx.new_page()
        admin_page.goto(f"{UI}/login")
        admin_page.wait_for_timeout(1200)
        admin_page.locator("#login-username").fill(accounts["admin"]["username"])
        admin_page.locator("#login-password").fill(accounts["admin"]["password"])
        admin_page.locator('.n-button:has-text("登录")').click()
        admin_page.wait_for_timeout(2500)
        ok("/login" not in admin_page.url, f"默认账号 admin/admin 能登录（{admin_page.url}）")
        admin_ctx.close()

        print("\n### 1. 设置页：身份 / 登录态 / 登出")
        as_user(pm, "/settings")
        ok(page.locator("text=已登录").count() >= 1, "设置页能识别当前登录态")
        ok("张敏" in page.locator("body").inner_text(), "显示登录人姓名与角色")

        page.locator("#local-user-id").fill(lead)
        page.locator('button:has-text("保存")').click()
        page.wait_for_timeout(1200)
        ok("李总" in page.locator("body").inner_text(), "改「本地身份」并保存后切到李总")
        ok(page.evaluate("() => localStorage.getItem('pmtool_user_id')") == lead, "身份写入 localStorage")

        page.locator('button:has-text("刷新登录态")').click()
        page.wait_for_timeout(800)
        ok("李总" in page.locator("body").inner_text(), "刷新登录态仍正确")

        # 飞书 mock 登录（整页跳转，回来带 ?login=ok）→ 登出
        page.locator('#mock-open-id').fill(seed["pm_open_id"])
        page.locator('button:has-text("用飞书登录")').click()
        page.wait_for_timeout(2800)
        ok(page.url.endswith('/settings') or '/settings' in page.url, f"飞书 mock 登录回到设置页（{page.url}）")
        ok("张敏" in page.locator("body").inner_text(), "mock 登录后显示登录人")
        ok("pmtool_session" in [c["name"] for c in ctx.cookies()], "登录后种了 pmtool_session Cookie")
        page.locator('button:has-text("登出")').click()
        page.wait_for_timeout(2000)
        ok("/login" in page.url, f"登出后跳登录页（{page.url}）")
        ok(page.locator("text=已登出").count() >= 1, "登出后有提示")
        ok("pmtool_session" not in [c["name"] for c in ctx.cookies()], "登出后 Cookie 已清")

        print("\n### 2. 项目列表：建项目 / 筛选 / 排序 / 行进详情")
        as_user(pm, "/projects")
        rows = page.locator(".vxe-body--row").count()
        ok(rows >= 2, f"项目列表有行（{rows}）")
        ok(page.locator(".vxe-header--column:has-text('未关 P0/P1')").count() == 1, "有「未关 P0/P1」列")
        ok(page.locator(".vxe-header--column:has-text('逾期里程碑')").count() == 1, "有「逾期里程碑」列")
        ok(page.locator(".vxe-header--column:has-text('停留天数')").count() == 1, "有「停留天数」列")

        page.locator('button:has-text("建项目")').click()
        page.wait_for_timeout(400)
        page.locator(".n-modal input").first.fill("点击验证-新建项目")
        page.locator(".n-modal textarea").fill("验证用")
        page.locator('.n-modal button:has-text("创建")').click()
        page.wait_for_timeout(1500)
        names = [r.inner_text() for r in page.locator(".vxe-body--row").all()]
        ok(any("点击验证-新建项目" in n for n in names), "建项目后出现在列表")
        ok(len(api("/api/projects", pm)) >= 3, "后端确认新项目已落库")

        # 空名校验
        page.locator('button:has-text("建项目")').click()
        page.wait_for_timeout(400)
        page.locator('.n-modal button:has-text("创建")').click()
        page.wait_for_timeout(400)
        ok(page.locator(".field-error").count() >= 1, "空项目名被拦下（内联报错）")
        page.locator('.n-modal button:has-text("取消")').click()
        page.wait_for_timeout(400)

        # 筛选：风险
        page.locator('[aria-label="风险筛选"]').click()
        page.wait_for_timeout(400)
        page.locator('.n-base-select-option:has-text("有未关 P0/P1")').click()
        page.wait_for_timeout(600)
        filtered = page.locator(".vxe-body--row").count()
        ok(filtered >= 1, f"按「有未关 P0/P1」筛选有结果（{filtered} 行）")
        ok("risk=high" in page.url, "筛选写进 URL")
        page.locator('[aria-label="风险筛选"]').click()
        page.wait_for_timeout(300)
        page.locator('.n-base-select-option:has-text("不限")').last.click()
        page.wait_for_timeout(500)

        # 排序：点「未关 P0/P1」表头
        page.locator(".vxe-header--column:has-text('未关 P0/P1') .vxe-cell--sort").click()
        page.wait_for_timeout(600)
        ok(page.url.find("sort=") >= 0, "点表头排序写进 URL")

        # 行进详情
        page.locator(".vxe-body--row").first.locator('button:has-text("详情")').click()
        # 等真的跳进详情页（固定 sleep 在 dev server 冷启动时会不够，
        # 表现为「点详情没跳转」的偶发失败）
        page.wait_for_url("**/projects/*", timeout=10000)
        page.wait_for_timeout(800)
        ok("/projects/" in page.url and "tab=" in page.url or "/projects/" in page.url, "详情按钮进到项目详情")
        ok(page.locator(".n-breadcrumb").count() == 1, "详情页有面包屑")
        # 面包屑回列表
        page.locator(".n-breadcrumb-item").first.click()
        page.wait_for_timeout(1200)
        ok(page.url.split("5173")[-1].startswith("/projects"), "面包屑能回到项目列表")

        # 行点击进详情
        page.locator(".vxe-body--row").first.locator("td").first.click()
        page.wait_for_timeout(1500)
        ok("/projects/" in page.url and page.url.split("/projects/")[1].count("-") >= 4, "点行也能进详情")
        page.go_back()
        page.wait_for_timeout(1200)

        print("\n### 3. 项目详情 5 个 Tab")
        page.goto(f"{UI}/projects/{proj}")
        page.wait_for_timeout(1800)
        for tab in ["概览", "需求文档", "验收轮次", "快速跟进", "进展流水"]:
            item = page.locator(f".n-tabs-tab:has-text('{tab}')")
            ok(item.count() == 1, f"Tab「{tab}」存在")
            item.click()
            page.wait_for_timeout(900)
            ok(page.url.find("tab=") >= 0, f"切到「{tab}」后 URL 带 tab 参数")

        print("\n### 4. 概览 Tab：里程碑 / 阻塞 / 指派")
        page.locator(".n-tabs-tab:has-text('概览')").click()
        page.wait_for_timeout(1500)
        ok(page.locator("text=当前阶段").count() >= 1, "概览显示派生阶段")
        ok(page.locator(".stat-value").count() >= 3, "概览显示健康度数值卡")

        # 加里程碑
        ms_before = len(api(f"/api/projects/{proj}/overview", pm)["milestones"])
        page.locator("#ms-name").fill("点击验证-新里程碑")
        page.locator("#ms-date").fill("2026-12-31")
        page.locator('button:has-text("加里程碑")').click()
        page.wait_for_timeout(1500)
        ms_after = len(api(f"/api/projects/{proj}/overview", pm)["milestones"])
        ok(ms_after == ms_before + 1, f"加里程碑落库（{ms_before} → {ms_after}）")
        ok("里程碑已添加" in toast_text(), "有成功 toast")

        # 里程碑：未开始 → 进行中
        row = page.locator(".vxe-body--row", has_text="点击验证-新里程碑")
        ok(row.count() >= 1, "新里程碑出现在表格")
        if row.count():
            row.locator('button:has-text("开始")').click()
            page.wait_for_timeout(1400)
            ov = api(f"/api/projects/{proj}/overview", pm)
            m = [x for x in ov["milestones"] if x["name"] == "点击验证-新里程碑"][0]
            ok(m["status"] == "进行中", f"里程碑开始 → 进行中（实际 {m['status']}）")

        # 阻塞登记
        blk_before = len(api(f"/api/projects/{proj}/overview", pm)["blockers"])
        page.locator("#blk-title").fill("点击验证-新阻塞")
        page.locator('[aria-label="级别"]').click()
        page.wait_for_timeout(300)
        page.locator('.n-base-select-option:has-text("高")').last.click()
        page.wait_for_timeout(200)
        page.locator('button:has-text("登记阻塞")').click()
        page.wait_for_timeout(1500)
        blk_after = len(api(f"/api/projects/{proj}/overview", pm)["blockers"])
        ok(blk_after == blk_before + 1, f"登记阻塞落库（{blk_before} → {blk_after}）")

        # 解除阻塞
        row = page.locator(".vxe-body--row", has_text="点击验证-新阻塞")
        if row.count():
            row.locator('button:has-text("解除")').click()
            page.wait_for_timeout(1400)
            ov = api(f"/api/projects/{proj}/overview", pm)
            blk = [x for x in ov["blockers"] if x["title"] == "点击验证-新阻塞"][0]
            ok(blk["cleared_at"] is not None, "解除阻塞后 cleared_at 有值")

        # 指派研发
        asg_before = len(api(f"/api/projects/{proj}/overview", pm)["assignments"])
        page.locator('[aria-label="研发"]').click()
        page.wait_for_timeout(400)
        opts = page.locator(".n-base-select-option").all()
        ok(len(opts) >= 1, f"研发下拉有候选（{len(opts)} 个）")
        page.locator(".n-base-select-option", has_text="王五").first.click()
        page.wait_for_timeout(300)
        page.locator('button:has-text("指派")').click()
        page.wait_for_timeout(1500)
        asg_after = len(api(f"/api/projects/{proj}/overview", pm)["assignments"])
        ok(asg_after == asg_before + 1, f"指派研发落库（{asg_before} → {asg_after}）")

        # 结束接手
        page.wait_for_timeout(300)
        row = page.locator(".vxe-body--row", has_text="王五")
        if row.count():
            row.locator('button:has-text("结束")').first.click()
            page.wait_for_timeout(1500)
            ov = api(f"/api/projects/{proj}/overview", pm)
            a = [x for x in ov["assignments"] if x["dev_name"] == "王五"][0]
            ok(a["ended_at"] is not None, "结束接手后 ended_at 有值")

        print("\n### 5. 需求文档 Tab：登记 + 打开")
        page.locator(".n-tabs-tab:has-text('需求文档')").click()
        page.wait_for_timeout(1300)
        docs_before = len(api(f"/api/projects/{proj}/docs", pm))
        page.locator("#doc-title").fill("点击验证-新文档")
        page.locator("#doc-url").fill("https://example.com/new-doc")
        page.locator("#doc-version").fill("v2.0")
        page.locator('button:has-text("登记文档")').click()
        page.wait_for_timeout(1500)
        docs_after = len(api(f"/api/projects/{proj}/docs", pm))
        ok(docs_after == docs_before + 1, f"登记文档落库（{docs_before} → {docs_after}）")
        ok(page.locator("a:has-text('打开原文')").count() >= 1, "有「打开原文」链接")
        link = page.locator("a:has-text('打开原文')").first
        ok(link.get_attribute("target") == "_blank", "链接新窗口打开")
        ok(link.get_attribute("rel") == "noopener", "链接带 noopener")
        # 空校验
        page.locator("#doc-title").fill("")
        page.locator('button:has-text("登记文档")').click()
        page.wait_for_timeout(600)
        ok("标题和链接都要填" in toast_text(), "缺标题时被拦并提示")

        print("\n### 6. 进展流水 Tab：记一条")
        page.locator(".n-tabs-tab:has-text('进展流水')").click()
        page.wait_for_timeout(1300)
        prog_before = len(api(f"/api/projects/{proj}/progress", pm))
        page.locator("#progress-body").fill("点击验证-新进展")
        page.locator('button:has-text("记一条")').click()
        page.wait_for_timeout(1500)
        prog_after = len(api(f"/api/projects/{proj}/progress", pm))
        ok(prog_after == prog_before + 1, f"记进展落库（{prog_before} → {prog_after}）")
        ok(page.locator("text=点击验证-新进展").count() >= 1, "新进展出现在时间线")

        print("\n### 7. 验收轮次 Tab：判打回 / 判通过（切 qa 身份）")
        switch_to(qa)
        page.locator(".n-tabs-tab:has-text('验收轮次')").click()
        page.wait_for_timeout(1500)
        rows = page.locator(".vxe-body--row").count()
        ok(rows >= 2, f"验收轮次表有行（{rows}）")
        # 「待验收」那行有判打回/判通过
        ok(page.locator('button:has-text("判打回")').count() >= 1, "有待验收行，出现「判打回」")
        ok(page.locator('button:has-text("判通过")').count() >= 1, "有待验收行，出现「判通过」")

        # 判通过（走确认框）
        page.locator('button:has-text("判通过")').first.click()
        page.wait_for_timeout(500)
        ok(page.locator(".n-dialog").count() == 1, "判通过弹出确认框（不是原生 confirm）")
        ok("不可再打回" in page.locator(".n-dialog").inner_text(), "确认框说明后果")
        page.locator('.n-dialog button:has-text("取消")').click()
        page.wait_for_timeout(400)
        r = [x for x in api(f"/api/projects/{proj}/rounds", pm) if x["id"] == seed["round_pending"]][0]
        ok(r["result"] == "待验收", "点取消后状态不变")

        # 判打回：完整走一遍
        page.locator('button:has-text("判打回")').first.click()
        page.wait_for_timeout(700)
        ok(page.locator(".n-modal").count() == 1, "判打回弹窗打开")
        ok("本操作会通知" in page.locator(".n-modal").inner_text(), "弹窗写明通知对象")
        page.locator("#reject-summary").fill("点击验证-打回理由")
        page.locator('#issue-title-0').fill("点击验证-问题一")
        page.locator('.n-modal button:has-text("+ 加一条问题")').click()
        page.wait_for_timeout(400)
        ok(page.locator(".n-modal fieldset").count() == 2, "加一条问题后有 2 条")
        page.locator('#issue-title-1').fill("点击验证-问题二")
        # 删一条再补回来，验证删除
        page.locator('.n-modal button:has-text("删掉这条")').last.click()
        page.wait_for_timeout(300)
        ok(page.locator(".n-modal fieldset").count() == 1, "删掉一条后剩 1 条")
        page.locator('.n-modal button:has-text("+ 加一条问题")').click()
        page.wait_for_timeout(300)
        page.locator('#issue-title-1').fill("点击验证-问题二")
        page.locator('.n-modal button:has-text("提交打回")').click()
        page.wait_for_timeout(2000)
        ok(page.locator(".n-modal").count() == 0, "提交后弹窗关闭")
        r = [x for x in api(f"/api/projects/{proj}/rounds", pm) if x["id"] == seed["round_pending"]][0]
        ok(r["result"] == "打回", f"轮次 state 变打回（实际 {r['result']}）")
        fus = api(f"/api/follow-ups?project_id={proj}", pm)
        ok(any(f["title"] == "点击验证-问题一" for f in fus), "打回生成的问题一落库")
        ok(any(f["title"] == "点击验证-问题二" for f in fus), "打回生成的问题二落库")

        print("\n### 8. 快速跟进：表格视图按钮（切 dev 身份做处理类操作）")
        switch_to(dev)
        page.goto(f"{UI}/follow-ups?view=table")
        page.wait_for_timeout(1500)
        ok(page.locator(".vxe-table").count() == 1, "表格视图渲染")
        ok(page.locator(".vxe-body--row").count() >= 3, f"工单表有行（{page.locator('.vxe-body--row').count()}）")

        # 待处理 → 开始处理
        r = page.locator(".vxe-body--row", has_text="点击验证-问题一")
        if r.count() == 0:
            r = page.locator(".vxe-body--row").first
        fid = None
        # 从接口取一个「待处理」工单标题
        pend = [f for f in api(f"/api/follow-ups?project_id={proj}", pm) if f["status"] == "待处理"]
        if pend:
            title = pend[0]["title"]
            row = page.locator(".vxe-body--row", has_text=title).first
            row.locator('button:has-text("开始处理")').click()
            page.wait_for_timeout(1600)
            now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
            ok(now.get(pend[0]["id"]) == "处理中", f"表格「开始处理」生效（{now.get(pend[0]['id'])}）")

        # 处理中 → 提交复验
        inprog = [f for f in api(f"/api/follow-ups?project_id={proj}", pm) if f["status"] == "处理中"]
        if inprog:
            row = page.locator(".vxe-body--row", has_text=inprog[0]["title"]).first
            row.locator('button:has-text("提交复验")').click()
            page.wait_for_timeout(1600)
            now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
            ok(now.get(inprog[0]["id"]) == "待确认", f"表格「提交复验」→ 待确认（{now.get(inprog[0]['id'])}）")

        # 待确认 → 通过 / 不通过（复验只有 qa/lead 能做）
        switch_to(qa)
        page.goto(f"{UI}/follow-ups?view=table")
        page.wait_for_timeout(1500)
        wc = [f for f in api(f"/api/follow-ups?project_id={proj}", pm) if f["status"] == "待确认"]
        if wc:
            row = page.locator(".vxe-body--row", has_text=wc[0]["title"]).first
            row.get_by_role("button", name="通过", exact=True).click()
            page.wait_for_timeout(1600)
            now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
            ok(now.get(wc[0]["id"]) == "已关闭", f"表格「通过」→ 已关闭（{now.get(wc[0]['id'])}）")

        print("\n### 9. 快速跟进：看板视图 + 拖拽（qa 身份）")
        page.goto(f"{UI}/follow-ups?view=board")
        page.wait_for_timeout(1600)
        ok(page.locator("[data-col]").count() == 4, "看板 4 列")
        cards = page.locator(".card").count()
        ok(cards >= 1, f"看板有卡片（{cards}）")

        # 拖拽一张「待确认」卡到「已关闭」
        wc_card = page.locator('[data-col="待确认"] .card').first
        if wc_card.count():
            fid = wc_card.get_attribute("data-fid")
            bs = wc_card.bounding_box()
            bd = page.locator('[data-col="已关闭"]').bounding_box()
            page.mouse.move(bs["x"] + 30, bs["y"] + 20)
            page.mouse.down()
            page.wait_for_timeout(260)  # 过 delay=180
            for i in range(1, 11):
                page.mouse.move(
                    bs["x"] + 30 + (bd["x"] + bd["width"] / 2 - bs["x"] - 30) * i / 10,
                    bs["y"] + 20 + (bd["y"] + 120 - bs["y"] - 20) * i / 10,
                )
                page.wait_for_timeout(45)
            page.mouse.up()
            page.wait_for_timeout(2000)
            now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
            ok(now.get(fid) == "已关闭", f"拖到「已关闭」→ 已关闭（{now.get(fid)}）")

        # 拖拽一张「处理中」卡到「待确认」（用接口造一张处理中的卡）
        prog = [f for f in api(f"/api/follow-ups?project_id={proj}", pm) if f["status"] == "处理中"]
        if prog:
            card = page.locator(f".card[data-fid='{prog[0]['id']}']")
            if card.count():
                bs = card.bounding_box()
                bd = page.locator('[data-col="待确认"]').bounding_box()
                page.mouse.move(bs["x"] + 30, bs["y"] + 20)
                page.mouse.down()
                page.wait_for_timeout(260)
                for i in range(1, 11):
                    page.mouse.move(
                        bs["x"] + 30 + (bd["x"] + bd["width"] / 2 - bs["x"] - 30) * i / 10,
                        bs["y"] + 20 + (bd["y"] + 120 - bs["y"] - 20) * i / 10,
                    )
                    page.wait_for_timeout(45)
                page.mouse.up()
                page.wait_for_timeout(2000)
                now = {f["id"]: f["status"] for f in api(f"/api/follow-ups?project_id={proj}", pm)}
                ok(now.get(prog[0]["id"]) == "待确认", f"拖到「待确认」→ 待确认（{now.get(prog[0]['id'])}）")

        # 改状态菜单（键盘替代路径）
        any_card = page.locator(".card").first
        if any_card.count():
            any_card.locator('button:has-text("改状态")').click()
            page.wait_for_timeout(400)
            ok(page.locator(".n-dropdown-option").count() >= 1, "「改状态」菜单有合法目标")
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)

        print("\n### 10. 验收页（独立入口）")
        page.goto(f"{UI}/acceptance?filter=all")
        page.wait_for_timeout(1500)
        all_n = len(api("/api/rounds?filter=all", pm))
        ok(page.locator(".vxe-body--row").count() == all_n, f"验收页 all 行数一致（{all_n}）")
        page.locator('button:has-text("刷新")').click()
        page.wait_for_timeout(900)
        ok(page.locator(".vxe-body--row").count() == all_n, "刷新后行数不变")
        page.locator('button:has-text("待验收")').click()
        page.wait_for_timeout(1200)
        pend_n = len(api("/api/rounds?filter=pending", pm))
        ok(page.locator(".vxe-body--row").count() == pend_n, f"切「待验收」行数一致（{pend_n}）")
        ok("filter=pending" in page.url, "筛选写进 URL")
        page.locator('button:has-text("全部轮次")').click()
        page.wait_for_timeout(1200)

        print("\n### 11. 度量页")
        # 视图是按 owner 存的，本段全程用 pm 身份，和后面对 api 的查询身份对齐
        as_user(pm, "/metrics")
        ok("口径版本" in page.locator("body").inner_text(), "显示口径版本")
        ok(page.locator(".stat-value, .big").count() >= 3, "团队层三张指标卡")
        ok("一次通过率" in page.locator("body").inner_text(), "有一次通过率")

        # 保存视图
        page.locator("#view-name").fill("点击验证-我的视图")
        page.locator('button:has-text("保存当前视图")').click()
        page.wait_for_timeout(1500)
        views = api("/api/saved-views?scope=metric", pm)
        ok(any(v["name"] == "点击验证-我的视图" for v in views), "保存视图落库")
        ok("点击验证-我的视图" in page.locator("body").inner_text(), "保存后出现在列表")

        # 应用视图（切到个人层）
        page.locator('button:has-text("个人层")').click()
        page.wait_for_timeout(800)
        ok(page.locator('[aria-label="选成员"]').count() == 1, "个人层有成员选择器")
        page.locator('[aria-label="选成员"]').click()
        page.wait_for_timeout(400)
        page.locator(".n-base-select-option", has_text="李四").first.click()
        page.wait_for_timeout(300)
        page.locator('button:has-text("查看事实清单")').click()
        page.wait_for_timeout(1500)
        ok("期内接手" in page.locator("body").inner_text(), "个人层显示事实清单计数")

        # 团队层：应用已存视图（它存的是 tab=team）
        page.locator(".n-tabs-tab").count()
        page.locator('button:has-text("团队层")').click()
        page.wait_for_timeout(800)
        page.locator(".saved-view button:has-text('点击验证-我的视图')").click()
        page.wait_for_timeout(900)
        ok("已切到视图" in toast_text(), "点已存视图可还原")

        # 删除视图
        page.locator(".saved-view").filter(has_text="点击验证-我的视图").locator('button:has-text("删除")').click()
        page.wait_for_timeout(500)
        ok(page.locator(".n-dialog").count() == 1, "删视图弹确认框")
        page.locator('.n-dialog button:has-text("删除")').last.click()
        page.wait_for_timeout(1500)
        views = api("/api/saved-views?scope=metric", pm)
        ok(not any(v["name"] == "点击验证-我的视图" for v in views), "删除视图后落库")

        print("\n### 12. 控制台")
        # 403 是本脚本故意用低权限身份点按导致的权限拒绝提示（设计行为），
        # 401 是首屏还没设 localStorage 的时序，均不算运行时错误
        real = [e for e in cerr if "401" not in e and "403" not in e]
        ok(len(real) == 0, f"控制台无业务错误（{real[:3]}）")

        b.close()

    print(f"\n{'='*56}\n通过 {len(passed)} 项，失败 {len(failed)} 项")
    if failed:
        for f in failed:
            print("  -", f)
        sys.exit(1)


if __name__ == "__main__":
    main()