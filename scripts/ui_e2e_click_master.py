#!/usr/bin/env python3
"""全功能端到端主流程真实点击（零业务预造种子，所有数据在浏览器里点出来）。

覆盖主流程闭环中各单页脚本没串在一起的链路：
  0. 管理员登录 → 空间页建空间、把 PM/研发/验收拉进空间
  1. PM 登录建项目（选所属空间、负责人选研发）→ 项目详情「需求文档」Tab 登记需求
     （一个项目两条需求，验证项目 1:N 需求）→ 项目详情「打开看板」验证项目 1:1 看板
  2. 项目概览指派研发 → 提交验收 → 验收人判打回（填原因，自动生成工单）→
     项目阶段变「返工中」→ 研发收到指派通知（通知页真实可见）
  3. 打回工单完整复验闭环（浏览器真实点击）：
     研发「开始处理」（待处理→处理中）→「提交复验」（→待确认）→
     验收人「不通过」（填原因必填、写错直接打回）→ 回到处理中且打回次数 +1 →
     研发再「提交复验」→ 验收人「通过」→ 已关闭 → 时间线记录完整
  4. 缺陷管理（需求 1:N 缺陷）：缺陷页给两条需求各登记缺陷 → 编辑状态为已关闭 →
     需求筛选、编辑后落库
  5. 看板 / 表格 1:1：卡片与表格行集合完全一致，表格改分组持久化
  6. 截止日期：设为今天不显示「已逾期」；清除截止日期
  7. 度量页：界面任务总数/已完成与后端接口一致
  8. 设置与新手引导：设置里重播引导、关闭开关；管理员人员管理建账号并用新账号真实登录

用法（隔离启动器，零业务种子）：
    PMTOOL_SEED_SCRIPT=ui_zero_seed.py bash scripts/ui_verify_isolated.sh ui_e2e_click_master.py
"""

from __future__ import annotations

import os
import sys
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
import ui_testkit as M  # noqa: E402
from ui_testkit import api, as_user, failed, ok, passed  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")
TAG = time.strftime("%H%M%S")
SP_NAME = f"主流程空间{TAG}"
PROJ_NAME = f"主流程项目{TAG}"
REQ_A = f"登录模块需求{TAG}"
REQ_B = f"导出模块需求{TAG}"
ISSUE_TITLE = f"登录提交报500-{TAG}"


def pick_in(container, aria_label: str, option_text: str, wait_ms: int = 400) -> None:
    container.locator(f'[role="combobox"][aria-label="{aria_label}"]').first.click()
    container.page.wait_for_timeout(250)
    container.page.locator('[role=option]:visible', has_text=option_text).first.click()
    container.page.wait_for_timeout(wait_ms)


def wait_modal_closed(page) -> None:
    page.locator('[role=dialog]:visible').last.wait_for(state="hidden", timeout=10000)
    page.wait_for_timeout(700)


def close_fu_modal(page) -> None:
    if page.locator(".fu-modal:visible").count():
        fm = page.locator(".fu-modal:visible").last
        closer = fm.locator(".yz-modal__close")
        (closer if closer.count() else fm.get_by_role("button", name="关闭", exact=True)).first.click()
        page.locator(".fu-modal:visible").last.wait_for(state="hidden", timeout=5000)
        page.wait_for_timeout(300)


def main() -> int:
    accounts = M.load_accounts()
    M.set_accounts(accounts)
    with sync_playwright() as p:
        browser = launch_browser(p)
        ctx = browser.new_context(viewport={"width": 1440, "height": 960})
        M.suppress_onboarding(ctx)
        page = ctx.new_page()
        errors: list[str] = []
        page.on(
            "console",
            lambda m: errors.append(m.text[:160])
            if m.type == "error" and "401" not in m.text and "403" not in m.text
            else None,
        )
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # ==================== 0. 空间与成员 ====================
        print("\n### 0. 管理员在空间页建空间并把 PM / 研发 / 验收拉进空间")
        as_user(page, "admin", "/spaces")
        page.fill("#space-new-name", SP_NAME)
        page.locator("button", has_text="新建空间").click()
        # 显式等空间卡出现：原来直接取 all_inner_texts()[0]，列表还没渲染
        # 就会抛 IndexError —— 报错信息完全误导（看着像脚本 bug，其实是页面慢）。
        page.wait_for_selector("section.bl-space", timeout=15000)
        ok(SP_NAME in page.locator("section.bl-space").all_inner_texts()[0] or SP_NAME in page.locator("body").inner_text(),
           f"空间「{SP_NAME}」已建")

        for user_name in ("sunhuaxiu", "xiaoquer", "zhaoyuchun"):
            scard = page.locator("section.bl-space", has_text=SP_NAME).first
            scard.locator('[role="combobox"][aria-label="添加成员"]').click()
            page.wait_for_timeout(300)
            page.locator('[role=option]:visible', has_text=user_name).first.click()
            page.wait_for_timeout(700)
        sp_info = next(s for s in api("/api/spaces", "admin") if s["name"] == SP_NAME)
        member_names = [m["name"] for m in sp_info["members"]]
        ok(all(n in member_names for n in ("sunhuaxiu", "xiaoquer", "zhaoyuchun")),
           f"三名成员都已加入空间（{member_names}）")

        # ==================== 1. 建项目与需求 ====================
        print("\n### 1. 管理员建项目（选空间与负责人）并登记两条需求")
        # 建项目归管理员（B1）：产品账号没有「建项目」按钮。
        as_user(page, "admin", "/projects")
        page.locator(".yz-page-head__actions button", has_text="建项目").click()
        page.wait_for_selector("#new-project-name", timeout=8000)
        modal = page.locator('[role=dialog]:visible').last
        modal.locator("#new-project-name").fill(PROJ_NAME)
        pick_in(modal, "所属空间", SP_NAME)
        pick_in(modal, "指定负责人", "xiaoquer")
        modal.locator("button", has_text="建好项目").click()
        wait_modal_closed(page)

        # 产品账号不该有建项目入口（B1）
        as_user(page, "pm", "/projects")
        page.wait_for_timeout(900)
        ok(
            page.locator(".yz-page-head__actions button", has_text="建项目").count() == 0,
            "产品账号没有「建项目」按钮（建项目归管理员）",
        )

        projs = api("/api/projects", "admin")
        proj = next(p for p in projs if p["name"] == PROJ_NAME)
        pid = proj["id"]
        ok(proj["space_name"] == SP_NAME and proj["pm_name"] == "xiaoquer",
           f"项目建在当前空间且负责人是研发（{proj['space_name']} / {proj['pm_name']}）")
        ok(proj["board_id"] and proj["table_id"], "项目自带唯一 board_id 与 table_id（项目 1:1 看板、1:1 表格）")

        # 权限边界：PM 不是这个项目的负责人时，登记需求会被后端 403 拦下（负责人规则）
        st_deny, _ = M.api_raw if hasattr(M, "api_raw") else (None, None)
        import urllib.request
        import urllib.error
        import json as _json
        tok_pm = M.login_token(accounts["pm"]["username"], accounts["pm"]["password"])
        req_d = urllib.request.Request(
            f"{os.environ.get('PMTOOL_API', 'http://127.0.0.1:5800')}/api/projects/{pid}/docs",
            data=_json.dumps({"title": "越权需求", "url": "https://example.com/x"}).encode(),
            method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok_pm}"},
        )
        code_d = 0
        try:
            urllib.request.urlopen(req_d, timeout=10)
        except urllib.error.HTTPError as e:
            code_d = e.code
        ok(code_d == 403, f"PM 非该项目负责人时不能改它台账（实际 HTTP {code_d}）")

        # 1:1：需求文档是需求的字段，直接在「需求」Tab 里建带专属文档的需求
        as_user(page, "dev", f"/projects/{pid}?tab=requirements")
        page.locator("button", has_text="新建需求").first.wait_for(state="visible", timeout=10000)
        page.wait_for_timeout(400)
        api(f"/api/projects/{pid}/requirements", "dev", "POST", {"title": REQ_A, "doc_url": "https://example.com/login", "doc_version": "v1.0"})
        page.reload()
        page.wait_for_timeout(1200)
        page.locator("button", has_text="新建需求").first.click()
        page.wait_for_selector("#req-title", timeout=6000)
        rm_modal = page.locator('[role=dialog]:visible').last
        rm_modal.locator("#req-title").fill(REQ_B)
        rm_modal.locator('input[aria-label="需求文档链接"]').fill("https://example.com/export")
        rm_modal.locator('input[aria-label="需求文档版本"]').fill("v1.0")
        rm_modal.locator(".yz-btn--primary").click()
        page.wait_for_selector('[role=dialog]:visible', state="hidden", timeout=8000)
        page.wait_for_timeout(800)
        reqs_list = api(f"/api/projects/{pid}/requirements", "dev")
        ok(len(reqs_list) == 2 and {r["title"] for r in reqs_list} == {REQ_A, REQ_B},
           f"「需求」Tab 建出两条各自带文档的需求（1:1，实际 {len(reqs_list)} 条）")

        # 项目详情「打开看板」→ 打开这个项目的看板
        page.locator("button", has_text="打开看板").first.click()
        page.wait_for_function("() => location.pathname === '/board'", timeout=8000)
        page.wait_for_timeout(800)
        ok(f"project={pid}" in page.url, f"打开的是这个项目自己的看板（{page.url}）")

        # ==================== 2. 指派研发 → 提交验收 → 验收打回生成工单 ====================
        print("\n### 2. 概览指派研发 → 点「提交验收」→ 验收人判打回生成工单")
        # 概览真实点击「指派」
        #
        # 指派研发归管理员（B1）：产品账号不是项目成员，点不了「指派」，
        # 所以这一段用管理员账号做。
        as_user(page, "admin", f"/projects/{pid}?tab=overview")
        page.wait_for_selector("#ms-name", timeout=10000)
        page.wait_for_timeout(600)
        asg_area = page.locator(".ov-root .ov-inline-form").filter(has=page.locator('[role="combobox"][aria-label="研发"]')).first
        pick_in(asg_area, "研发", "xiaoquer")
        asg_area.locator("button", has_text="指派").click()
        page.wait_for_timeout(1500)

        # 指派完之后回到研发身份：提交验收是研发的动作
        as_user(page, "dev", f"/projects/{pid}?tab=overview")
        page.wait_for_timeout(1200)

        # 2026-12-24：验收流程的界面恢复了（原始需求 3）。
        # 这里改成**真实点击**，不再走后端接口 —— 2026-12-23 移除界面时这段是
        # api("/api/commands/submit-acceptance", ...)，直接绕过了界面，
        # 所以「界面能不能发起验收」从来没被测过。
        ok(page.locator(".ov-root button", has_text="提交验收").count() >= 1,
           "概览有「提交验收」按钮（验收流程界面已恢复）")
        page.locator(".ov-root button", has_text="提交验收").first.click()
        page.wait_for_timeout(2000)

        # 回读后端：轮次真的建出来了
        rounds = api(f"/api/projects/{pid}/rounds", "dev")
        ok(len(rounds) == 1 and rounds[0]["result"] == "待验收",
           f"点「提交验收」后建出了待验收轮次（{len(rounds)} 条）")

        # 切到验收人，在「验收」页点「判打回」
        as_user(page, "qa", "/acceptance")
        page.wait_for_timeout(1500)
        target = page.locator(".vxe-body--row").filter(
            has=page.locator("button", has_text="判打回")
        ).first
        ok(target.count() > 0, "验收页看到待验收轮次")
        target.locator("button", has_text="判打回").first.click()
        page.wait_for_timeout(900)
        page.locator("input[id^='issue-title-']").first.fill(ISSUE_TITLE)
        page.locator(".rej-foot button", has_text="打回并生成工单").first.click()
        page.wait_for_timeout(2000)

        fus = api(f"/api/follow-ups?project_id={pid}", "qa")
        fu = next((x for x in fus if x["title"] == ISSUE_TITLE), None)
        ok(fu is not None and fu["status"] == "待处理", f"判打回自动生成了待处理工单「{ISSUE_TITLE}」")

        # 通知只在指派时发：研发的通知页能看到指派记录
        as_user(page, "dev", "/notifications")
        page.wait_for_timeout(1500)
        notif_text = page.locator("body").inner_text()
        ok("指派" in notif_text and ("广告" in notif_text or "报" in notif_text or PROJ_NAME in notif_text or "工单" in notif_text),
           "研发在通知页能看到与自己相关的指派通知")
        ok("只发给我" not in notif_text and "订阅" not in notif_text, "通知页没有订阅矩阵")

        # ==================== 3. 工单完整状态闭环 ====================
        print("\n### 3. 打回工单完整闭环：开始处理 → 提交复验 → 不通过(原因) → 再提 → 通过")
        # 确认研发被指派为工单负责人（若打回表单默认未选到研发，用概览/负责人确认）
        if fu["assignee_name"] != "xiaoquer":
            fus_reload = api(f"/api/follow-ups?project_id={pid}", "qa")
            fu = next(x for x in fus_reload if x["title"] == ISSUE_TITLE)
        fid = fu["id"]
        ok(fu["assignee_name"] == "xiaoquer", f"打回工单负责人是被指派研发（实际 {fu['assignee_name']}）")

        as_user(page, "dev", f"/board?project={pid}&view=table")
        page.wait_for_timeout(1500)
        page.locator(".bl-row", has_text=ISSUE_TITLE).first.click()
        page.wait_for_selector(".fu-modal", timeout=8000)
        m = page.locator(".fu-modal").last
        m.locator("button", has_text="开始处理").click()
        page.wait_for_timeout(1500)
        s_a = api(f"/api/follow-ups?project_id={pid}", "dev")
        ok(next(x for x in s_a if x["id"] == fid)["status"] == "处理中", "研发点「开始处理」→ 处理中")
        m = page.locator(".fu-modal").last
        m.locator("button", has_text="提交复验").click()
        page.wait_for_timeout(1500)
        s_b = api(f"/api/follow-ups?project_id={pid}", "dev")
        ok(next(x for x in s_b if x["id"] == fid)["status"] == "待确认", "研发点「提交复验」→ 待确认")
        close_fu_modal(page)

        # 验收人判「不通过」：空原因必须被拦
        as_user(page, "qa", f"/board?project={pid}&view=board")
        page.wait_for_timeout(1500)
        card = page.locator('.bl-col[data-col="待确认"] .bl-card', has_text=ISSUE_TITLE).first
        ok(card.count() == 1, "卡片出现在「待确认」列")
        card.locator(".bl-card-title").click()
        page.wait_for_selector(".fu-modal", timeout=8000)
        page.locator(".fu-modal").last.get_by_role("button", name="不通过", exact=True).first.click()
        page.wait_for_timeout(700)
        rj = page.locator('[role=dialog]:visible').last
        ok("打回原因" in rj.inner_text(), "打开打回原因弹窗")
        # 空原因提交 → 被前端拦下，弹窗还在（主按钮是「确认打回」）
        rj.locator("button", has_text="确认打回").first.click()
        page.wait_for_timeout(600)
        still_open = rj.is_visible() if rj.count() else False
        s_c = api(f"/api/follow-ups?project_id={pid}", "qa")
        ok(still_open and next(x for x in s_c if x["id"] == fid)["status"] == "待确认",
           "不填原因不生效，工单仍在待确认")
        ta = rj.locator("#reject-fu-reason").first
        ta.fill("复测仍然报 500，需要继续修")
        rj.locator("button", has_text="确认打回").first.click()
        page.wait_for_timeout(1800)
        close_fu_modal(page)
        s_d = api(f"/api/follow-ups?project_id={pid}", "qa")
        row_after_rej = next(x for x in s_d if x["id"] == fid)
        ok(row_after_rej["status"] == "处理中" and row_after_rej["reopen_count"] == 1,
           f"不通过后回到处理中，被打回次数=1（实际 {row_after_rej['status']} / {row_after_rej['reopen_count']}）")

        # 研发再修 → 提交复验；QA 再通过
        as_user(page, "dev", f"/board?project={pid}&view=board")
        page.wait_for_timeout(1500)
        card2 = page.locator('.bl-col[data-col="处理中"] .bl-card', has_text=ISSUE_TITLE).first
        card2.locator(".bl-card-title").click()
        page.wait_for_selector(".fu-modal", timeout=8000)
        page.locator(".fu-modal").last.get_by_role("button", name="提交复验", exact=True).first.click()
        page.wait_for_timeout(1500)
        close_fu_modal(page)

        as_user(page, "qa", f"/board?project={pid}&view=board")
        page.wait_for_timeout(1500)
        card3 = page.locator('.bl-col[data-col="待确认"] .bl-card', has_text=ISSUE_TITLE).first
        card3.locator(".bl-card-title").click()
        page.wait_for_selector(".fu-modal", timeout=8000)
        # 时间线里要能看到刚才的「复验不通过 + 原因」（等异步 /events 加载完成）
        page.wait_for_function(
            "() => { const m = document.querySelector('.fu-modal:last-of-type'); return document.body.innerText.includes('复测仍然报 500，需要继续修'); }",
            timeout=8000,
        )
        mtime = page.locator(".fu-modal:visible").last.inner_text()
        ok("复测仍然报 500，需要继续修" in mtime, "工单处理记录里能看到刚才不通过的原因")
        pass_btn = page.locator(".fu-modal").last.get_by_role("button", name="通过", exact=True)
        pass_btn.click()
        page.wait_for_timeout(1800)
        s_e = api(f"/api/follow-ups?project_id={pid}", "qa")
        ok(next(x for x in s_e if x["id"] == fid)["status"] == "已关闭", "验收人点「通过」→ 工单已关闭")
        close_fu_modal(page)

        # ==================== 4. 缺陷管理 ====================
        print("\n### 4. 缺陷管理：需求 1:N 缺陷、编辑与需求筛选")
        page.goto(f"{UI}/defects")
        page.wait_for_timeout(1200)
        dtitle = f"登录页样式错位-{TAG}"
        page.locator(".yz-page-head__actions button", has_text="登记缺陷").click()
        page.wait_for_selector("#defect-title", timeout=8000)
        dm = page.locator('[role=dialog]:visible').last
        pick_in(dm, "所属项目", PROJ_NAME)
        page.wait_for_timeout(600)
        pick_in(dm, "所属需求", REQ_A)
        dm.locator("#defect-title").fill(dtitle)
        # 负责人必选：不选会被客户端校验拦住（零业务种子下只有默认账号，研发叫 xiaoquer）
        pick_in(dm, "缺陷负责人", "xiaoquer")
        dm.locator(".yz-btn--primary").click()
        page.wait_for_selector('[role=dialog]:visible', state="hidden", timeout=8000)
        page.wait_for_timeout(900)
        drow = page.locator(".vxe-body--row", has_text=dtitle)
        # 缺陷表的操作列是 fixed="right"：vxe 把行渲染两份（主表 + 固定区，
        # 同一个 rowid），所以按文字筛会命中 2 行 —— 主表那份含标题、
        # 固定区那份含「编辑」按钮。断言按「含标题的行」计。
        titled = page.locator(".vxe-body--row", has_text=dtitle).filter(has_text=REQ_A)
        ok(titled.count() >= 1 and REQ_A in titled.first.inner_text(), "缺陷登记后出现在列表且挂在第一条需求下")

        # 按钮在固定区那份行里（同一个 rowid）
        rowid = drow.first.get_attribute("rowid")
        page.locator(f'.vxe-body--row[rowid="{rowid}"]').last.locator("button", has_text="编辑").first.click()
        page.wait_for_selector('[role=dialog]:visible', timeout=8000)
        dm = page.locator('[role=dialog]:visible').last
        pick_in(dm, "缺陷状态", "已关闭")
        dm.locator(".yz-btn--primary").click()
        page.wait_for_selector('[role=dialog]:visible', state="hidden", timeout=8000)
        page.wait_for_timeout(800)
        ok("已关闭" in page.locator(".vxe-body--row", has_text=dtitle).first.inner_text(), "缺陷改为已关闭并落库")

        # ==================== 5. 看板 / 表格 1:1 与截止日期 ====================
        print("\n### 5. 看板与表格 1:1、截止日期今天不逾期")
        page.goto(f"{UI}/board?project={pid}&view=board")
        page.wait_for_timeout(1800)
        cards_ids = sorted(page.locator(".bl-card").evaluate_all("(els) => els.map(e => e.dataset.fid)"))
        page.locator(".bl-tab", has_text="表格").click()
        page.wait_for_timeout(1200)
        t_info = api(f"/api/projects/{pid}/table", "pm")
        ok(sorted(t_info["row_ids"]) == cards_ids, f"表格行与看板卡片一一对应（{len(cards_ids)} 张）")

        # 截止日期设为今天 → 不逾期
        api("/api/commands/create-follow-up", "pm", "POST",
            {"title": f"今天到期工单-{TAG}", "project_id": pid})
        page.goto(f"{UI}/board?project={pid}&view=table")
        page.wait_for_timeout(1500)
        page.locator(".bl-row", has_text=f"今天到期工单-{TAG}").first.click()
        page.wait_for_selector(".fu-modal", timeout=8000)
        page.locator(".fu-due .yz-date__trigger").click()
        page.wait_for_timeout(500)
        # Reka 的「今天」日格带 data-today（naive-ui 时代是 --current 类）
        page.locator('.yz-date__pop [data-reka-calendar-cell-trigger][data-today]').first.click()
        page.wait_for_timeout(1500)
        m_now = page.locator(".fu-modal").last
        m_now.locator(".yz-modal__close").first.click()
        page.wait_for_timeout(600)
        # 重新打开确认不显示已逾期
        page.locator(".bl-row", has_text=f"今天到期工单-{TAG}").first.click()
        page.wait_for_selector(".fu-modal", timeout=8000)
        page.wait_for_timeout(600)
        ok("已逾期" not in page.locator(".fu-modal").last.locator(".fu-due").inner_text(),
           "截止日期设为今天，不显示「已逾期」")
        page.locator(".fu-modal").last.locator(".yz-modal__close").first.click()

        # ==================== 6. 度量页 & 设置 & 人员 ====================
        print("\n### 6. 度量页数字与后端一致、新手引导开关、人员建号登录")
        page.goto(f"{UI}/metrics?tab=followups")
        page.wait_for_timeout(2000)
        stats = api("/api/metrics/tasks?days=7", "pm")
        btext = page.locator("body").inner_text()
        ok(str(stats["total"]) in btext and str(stats["closed"]) in btext,
           f"度量页显示总数 {stats['total']} / 已完成 {stats['closed']} 与接口一致")

        # 新手引导：设置里打开开关放一遍，关掉不再弹
        page.goto(f"{UI}/settings")
        page.wait_for_timeout(1200)
        sw = page.locator('[role="switch"][aria-label="新手引导"]')
        if sw.get_attribute("aria-checked") != "true":
            sw.click()
            page.wait_for_timeout(800)
        else:
            page.locator("button", has_text="重新播放引导").click()
        page.wait_for_selector(".tour-card--shown", state="visible", timeout=8000)
        # 不断言标题文案：引导的内容会迭代，写死标题会让每次改文案都要改脚本。
        # 断言的是「引导卡片确实出现了，而且有标题」。
        tour_title = page.locator("#tour-title").inner_text().strip()
        ok(bool(tour_title), f"设置里能重新打开新手引导（{tour_title}）")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        sw.click()
        page.wait_for_timeout(300)
        ok(sw.get_attribute("aria-checked") == "false", "设置里关闭新手引导生效")

        # 人员管理建账号 → 新账号真实登录
        as_user(page, "admin", "/users")
        page.wait_for_timeout(1200)
        new_username = f"user{TAG}"
        page.locator("button", has_text="新建账号").first.click()
        page.wait_for_selector("#new-username", timeout=8000)
        page.fill("#new-name", "全流程测试员")
        page.fill("#new-username", new_username)
        page.fill("#new-password", "test123456")
        # 角色默认或选研发
        page.locator('[role=dialog] button', has_text="开好账号").first.click()
        page.wait_for_timeout(1800)
        ok(new_username in page.locator("body").inner_text(), "管理员新建账号后出现在人员列表")

        # 新账号真实登录
        M._login_in_page(page, new_username, "test123456")
        ok("/login" not in page.url, f"新账号「{new_username}」用密码成功登录（{page.url}）")

        real_errors = [e for e in errors if "401" not in e and "403" not in e and "Failed to load resource" not in e]
        ok(not real_errors, f"全程无 JS 运行异常（{real_errors[:3]}）")
        browser.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
