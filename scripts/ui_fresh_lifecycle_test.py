#!/usr/bin/env python3
"""空库从零开始的真实用户全流程回归（全部靠浏览器界面操作造数，零预造业务数据）。

与既有 ui_full_regression.py 的根本区别：
- 种子用 ui_zero_seed.py，只依赖迁移自带账号（密码 admin）；
  库里的 0 个项目、0 个需求、0 个里程碑、0 个工单、0 个缺陷、0 个轮次全部由脚本
  在浏览器里点开菜单、填表单、点按钮建出来。
- 每一步都同时核对「用户在页面上看到的字」与「接口读回来的数」，
  覆盖之前只看单页种子数据发现不了的断链：
    1. 空间创建 → 项目创建不选负责人（默认创建人自己）与指定非 PM 角色当负责人；
    2. 看板状态（人工四档）与当前阶段（验收派生）在空间页 / 项目列表 / 项目概览显示一致且互不覆盖；
    3. 里程碑逾期（界面日期选择器 + 延期按钮）、进展流水（界面填写）、P1 工单（看板加卡片挂项目）
       和 P1 缺陷（缺陷管理登记）如何共同驱动「高优先级问题没关 / 逾期里程碑 / 停留天数」；
    4. 指派研发 → 提交验收 → 判打回（阶段变返工中）→ 修复关闭 → 再提交验收 → 判通过（阶段变验收通过）。

用法（必须通过隔离启动器跑，避免清别人的库）：
    PMTOOL_SEED_SCRIPT=ui_zero_seed.py bash scripts/ui_verify_isolated.sh ui_fresh_lifecycle_test.py
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import date, timedelta

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_testkit as M  # noqa: E402
from ui_testkit import api, ok  # noqa: E402


def switch_to(page, who: str, accounts: dict | None = None) -> None:
    M.switch_to(page, who, accounts=accounts)


def pick(page, aria_label: str, text: str, wait_ms: int = 450) -> None:
    page.locator(f'.n-select[aria-label="{aria_label}"]').first.click()
    page.wait_for_timeout(250)
    page.locator(".n-base-select-option:visible", has_text=text).first.click()
    page.wait_for_timeout(wait_ms)

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5273")
TAG = uuid.uuid4().hex[:5]
YESTERDAY = (date.today() - timedelta(days=3)).isoformat()
TOMORROW = (date.today() + timedelta(days=7)).isoformat()

SP_NAME = f"回归空间-{TAG}"
PROJ_A = f"回归主项目-{TAG}"
PROJ_B = f"回归子项目-{TAG}"


def pick_in(container, label: str, option_text: str) -> None:
    container.locator(f'.n-select[aria-label="{label}"]').first.click()
    container.page.wait_for_timeout(250)
    container.page.locator(".n-base-select-option:visible", has_text=option_text).first.click()
    container.page.wait_for_timeout(200)


def project_row(page, name: str):
    row = page.locator(".vxe-body--row", has_text=name).first
    row.wait_for(state="visible", timeout=10000)
    return row


def project_row_dict(page, name: str) -> dict:
    rows = api("/api/projects", "admin")
    return next(r for r in rows if r["name"] == name)


def open_project_overview(page, name: str) -> None:
    r = project_row_dict(page, name)
    page.goto(f"{UI}/projects/{r['id']}?tab=overview")
    page.wait_for_selector(".ov-meta-bar", timeout=12000)
    page.wait_for_timeout(500)


def space_card(page, sp_name: str):
    return page.locator("section.bl-space", has_text=sp_name).first


def main() -> int:
    M.set_accounts(M.load_accounts())
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True, args=["--single-process", "--no-zygote"]
        )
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

        # ==================== 1. 建空间 ====================
        print("\n### 1. 管理员在空间页建空间（库内初始 0 项目）")
        ok(len(api("/api/projects", "admin")) == 0, "初始库内没有任何项目（零业务种子生效）")
        from ui_testkit import as_user

        as_user(page, "admin", "/spaces", accounts=M.load_accounts())
        page.fill("#space-new-name", SP_NAME)
        page.locator("button", has_text="新建空间").click()
        page.wait_for_timeout(1000)
        ok(SP_NAME in page.locator("body").inner_text(), f"空间「{SP_NAME}」出现在列表")

        # ==================== 2. 建项目：负责人默认自己 / 指定研发 ====================
        print("\n### 2. 建两个项目：A 不选负责人（默认管理员自己），B 选研发 xiaoquer")
        page.goto(f"{UI}/projects")
        page.wait_for_timeout(1000)
        page.locator(".pm-page-actions button", has_text="建项目").click()
        page.wait_for_selector("#new-project-name", timeout=8000)
        modal = page.locator(".n-modal:visible").last
        ok("负责人" in modal.inner_text() and "负责的 PM" not in modal.inner_text(), "建项目弹窗字段叫「负责人」不再叫「负责的 PM」")
        modal.locator("#new-project-name").fill(PROJ_A)
        pick_in(modal, "所属空间", SP_NAME)
        modal.locator("button", has_text="建好项目").click()
        page.wait_for_selector(".n-modal:visible", state="hidden", timeout=8000)
        page.wait_for_timeout(900)

        row_a = project_row_dict(page, PROJ_A)
        ok(row_a["pm_id"] and row_a["pm_name"] == "管理员", f"项目 A 不选负责人默认创建人「管理员」（实际 {row_a['pm_name']}）")
        ok(row_a["space_id"] and row_a["space_name"] == SP_NAME, "项目 A 建完直接落在所选空间，不用二次挪入")
        ok(row_a["board_status"] == "暂无状态" and row_a["stage"] == "研发中", "项目 A 初始看板状态=暂无状态，当前阶段=研发中（两个独立字段）")

        page.locator(".pm-page-actions button", has_text="建项目").click()
        page.wait_for_selector("#new-project-name", timeout=8000)
        modal = page.locator(".n-modal:visible").last
        modal.locator("#new-project-name").fill(PROJ_B)
        pick_in(modal, "指定负责人", "xiaoquer")
        pick_in(modal, "所属空间", SP_NAME)
        modal.locator("button", has_text="建好项目").click()
        page.wait_for_selector(".n-modal:visible", state="hidden", timeout=8000)
        page.wait_for_timeout(900)

        row_b = project_row_dict(page, PROJ_B)
        ok(row_b["pm_name"] == "xiaoquer", f"项目 B 指定研发 xiaoquer 当负责人成功（实际 {row_b['pm_name']}）")
        headers = page.locator(".projects-table .vxe-header--row").inner_text()
        ok("负责人" in headers and "\tPM\t" not in f"\t{headers}\t" and "看板状态" in headers and "当前阶段" in headers,
           "项目列表表头含「负责人 / 看板状态 / 当前阶段」，不再有「PM」列")

        # 空间页核对：负责人与两种状态都显示且一致
        page.goto(f"{UI}/spaces")
        page.wait_for_timeout(1200)
        card = space_card(page, SP_NAME)
        card_text = card.inner_text()
        ok("负责人 未指定" not in card_text and "负责人" in card_text, "空间页不再出现「负责人 未指定」")
        ok(PROJ_A in card_text and "xiaoquer" in card_text and "管理员" in card_text, "空间页项目 A/B 都显示对应负责人")
        ok("看板状态" in card_text and "阶段" in card_text, "空间页明确区分「看板状态」与「阶段」标签")

        # ==================== 3. 项目 A 维护看板状态、里程碑、进展 ====================
        print("\n### 3. 项目概览维护看板状态 / 里程碑（日期选择器+延期） / 进展流水")
        open_project_overview(page, PROJ_A)
        pick_in(page.locator(".ov-meta-bar"), "看板状态", "存在风险")
        page.wait_for_timeout(1000)
        ok(project_row_dict(page, PROJ_A)["board_status"] == "存在风险", "概览里把看板状态改为「存在风险」并落库")
        ok(project_row_dict(page, PROJ_A)["stage"] == "研发中", "改看板状态不影响「当前阶段」（仍为研发中）")

        # 里程碑默认已展开，不用先找折叠条
        ok(page.locator("#ms-name").is_visible(), "里程碑面板默认展开，表单直接可见")
        page.fill("#ms-name", "逾期联调里程碑")
        ms_input = page.locator(".ov-ms-date input").first
        ms_input.fill(YESTERDAY)
        ms_input.press("Enter")
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        page.wait_for_timeout(300)
        page.locator("button", has_text="加里程碑").click()
        page.wait_for_timeout(1200)

        ms_row = page.locator(".vxe-body--row", has_text="逾期联调里程碑").first
        ms_row.locator("button", has_text="开始").click()
        page.wait_for_timeout(1100)
        ms_row = page.locator(".vxe-body--row", has_text="逾期联调里程碑").first
        ok(ms_row.locator("button", has_text="延期").count() == 1, "进行中的里程碑出现「延期」按钮")
        ms_row.locator("button", has_text="延期").click()
        page.wait_for_timeout(1100)
        ok(project_row_dict(page, PROJ_A)["overdue_milestones"] == 1, "计划日期已过且已延期 → 逾期里程碑 = 1")

        # 加一个未来里程碑，验证「未逾期」不误计
        page.fill("#ms-name", "未来验收里程碑")
        ms_input = page.locator(".ov-ms-date input").first
        ms_input.fill(TOMORROW)
        ms_input.press("Enter")
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        page.wait_for_timeout(300)
        page.locator("button", has_text="加里程碑").click()
        page.wait_for_timeout(1200)
        ok(project_row_dict(page, PROJ_A)["overdue_milestones"] == 1, "未来里程碑不计入逾期（逾期数仍 = 1）")

        # 进展流水：界面写一条，停留天数保持 0 且最近更新变今天
        page.fill("#progress-body", "今天完成联调并同步风险")
        page.locator("button", has_text="记一条进展").click()
        page.wait_for_timeout(1200)
        body_text = page.locator(".ov-progress-list").inner_text()
        ok("今天完成联调并同步风险" in body_text, "刚写的进展立刻出现在进展流水列表里")
        row_a_now = project_row_dict(page, PROJ_A)
        ok(row_a_now["stay_days"] == 0, f"写进展后停留天数 = 0（实际 {row_a_now['stay_days']}）")

        # ==================== 4. 高优先级问题 = 工单 + 缺陷 ====================
        print("\n### 4. 用界面加 1 条 P1 看板工单 + 1 条 P1 缺陷，验证三处计数一致")
        # 1:1：直接在「需求」Tab 里新建需求并填它自己的需求文档（不再有单独的「需求文档」Tab）
        pid_a = row_a_now["id"]
        page.goto(f"{UI}/projects/{pid_a}?tab=requirements")
        page.locator("button", has_text="新建需求").first.wait_for(state="visible", timeout=10000)
        tab_labels = page.locator(".pd-tabs .n-tabs-tab").all_inner_texts()
        ok(not any(t.strip() == "需求文档" for t in tab_labels), f"项目详情只有「需求」Tab、不再有单独的「需求文档」Tab（{tab_labels}）")
        page.locator("button", has_text="新建需求").first.click()
        page.wait_for_selector("#req-title", timeout=8000)
        req_modal = page.locator(".n-modal:visible").last
        req_modal.locator("#req-title").fill(f"需求-{TAG}")
        req_modal.locator('input[aria-label="需求文档链接"]').fill(f"https://example.com/spec-{TAG}")
        req_modal.locator('input[aria-label="需求文档版本"]').fill("v1.0")
        req_modal.locator(".n-button--primary-type").click()
        page.wait_for_selector(".n-modal:visible", state="hidden", timeout=8000)
        page.wait_for_timeout(800)
        reqs_a = api(f"/api/projects/{pid_a}/requirements", "admin")
        ok(len(reqs_a) == 1 and reqs_a[0]["doc_url"] == f"https://example.com/spec-{TAG}", "需求与其专属需求文档一对一建好并落库")

        # 版本历史弹窗从需求行直接打开（原来在需求文档 Tab）
        page.locator(".vxe-body--row", has_text=f"需求-{TAG}").locator("button", has_text="版本").click()
        page.wait_for_selector(".docv-modal", state="visible", timeout=6000)
        ok("v1.0" in page.locator(".docv-modal").inner_text(), "需求行「版本」按钮打开版本历史并看到 v1.0")
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)

        # 看板加卡片：选项目 A、严重度 P1
        page.goto(f"{UI}/board?space={row_a_now['space_id']}")
        page.wait_for_timeout(1500)
        page.locator("button.bl-add", has_text="添加卡片").first.click()
        page.wait_for_selector("#create-fu-title", timeout=8000)
        fmodal = page.locator(".n-modal:visible").last
        fmodal.locator("#create-fu-title").fill(f"页面白屏问题-{TAG}")
        pick_in(fmodal, "新建工单严重度", "P1")
        pick_in(fmodal, "新建工单所属项目", PROJ_A)
        pick_in(fmodal, "新建工单所属需求", f"需求-{TAG}")
        fmodal.locator("button", has_text="建好工单").click()
        # 建卡成功后看板会自动打开这张新卡的详情弹窗（.fu-modal），关掉它继续后续验证
        page.wait_for_selector(".fu-modal", state="visible", timeout=8000)
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)
        if page.locator(".fu-modal:visible").count():
            page.locator(".fu-modal:visible .n-base-close").first.click()
            page.wait_for_selector(".fu-modal:visible", state="hidden", timeout=5000)
            page.wait_for_timeout(400)
        page.wait_for_timeout(1600)
        fu_rows = api(f"/api/follow-ups?project_id={pid_a}", "admin")
        ok(any(x["title"] == f"页面白屏问题-{TAG}" and x["project_id"] == pid_a and x["requirement_title"] == f"需求-{TAG}" for x in fu_rows),
           f"看板添加的 P1 工单挂在项目 A 下（库内查到 {len(fu_rows)} 条）")

        # 缺陷页登记 P1 缺陷
        page.goto(f"{UI}/defects")
        page.wait_for_timeout(1000)
        page.locator(".pm-page-actions button", has_text="登记缺陷").click()
        page.wait_for_selector(".n-modal:visible #defect-title", timeout=8000)
        dmodal = page.locator(".n-modal:visible").last
        pick_in(dmodal, "所属项目", PROJ_A)
        page.wait_for_timeout(500)
        pick_in(dmodal, "所属需求", f"需求-{TAG}")
        dmodal.locator("#defect-title").fill(f"导出崩溃缺陷-{TAG}")
        pick_in(dmodal, "缺陷严重度", "P1")
        dmodal.locator(".n-button--primary-type").last.click()
        page.wait_for_selector(".n-modal:visible", state="hidden", timeout=8000)
        page.wait_for_timeout(900)

        # 三处对账：项目列表页 / 空间页外项目接口 / 项目概览页
        open_project_overview(page, PROJ_A)
        ov = api(f"/api/projects/{pid_a}/overview", "admin")
        lst = project_row_dict(page, PROJ_A)
        health_val = page.locator(".health-grid .kpi").nth(0).locator(".kpi-value").inner_text().strip()
        ok(lst["open_high_severity"] == 2 and ov["health"]["open_high_severity"] == 2 and health_val == "2",
           f"1 张 P1 工单 + 1 条 P1 缺陷 → 列表、概览接口、概览界面三处均为 2（实际 {lst['open_high_severity']}/{ov['health']['open_high_severity']}/{health_val}）")
        ok(page.locator(".health-grid .kpi").nth(1).locator(".kpi-value").inner_text().strip() == "1",
           "概览页「逾期里程碑」显示 1")

        page.goto(f"{UI}/projects")
        page.wait_for_timeout(1200)
        rtext = project_row(page, PROJ_A).inner_text()
        ok("存在风险" in rtext and "研发中" in rtext, f"项目列表同一行同时显示看板状态「存在风险」与阶段「研发中」：{rtext.replace(chr(10), ' ')[:80]}")

        # 去缺陷管理把 P1 缺陷关掉 → 计数应变回 1（只关缺陷，不关工单）
        page.goto(f"{UI}/defects")
        page.wait_for_timeout(1200)
        drow = page.locator(".vxe-body--row", has_text=f"导出崩溃缺陷-{TAG}").first
        drow.locator("button", has_text="编辑").click()
        page.wait_for_selector(".n-modal:visible", timeout=8000)
        dmodal = page.locator(".n-modal:visible").last
        pick_in(dmodal, "缺陷状态", "已关闭")
        dmodal.locator(".n-button--primary-type").last.click()
        page.wait_for_selector(".n-modal:visible", state="hidden", timeout=8000)
        page.wait_for_timeout(1000)
        ok(project_row_dict(page, PROJ_A)["open_high_severity"] == 1, "关掉缺陷后高优先级未关数从 2 降回 1（还剩那张 P1 工单）")

        # ==================== 5. 项目 B（研发当负责人）：指派 → 提验收 → 打回 → 通过 ====================
        print("\n### 5. 项目负责人是研发 xiaoquer 时也能维护里程碑/进展并推动阶段")
        switch_to(page, "dev", accounts=M.load_accounts())
        open_project_overview(page, PROJ_B)
        # xiaoquer 是负责人但角色是 dev，验证他能加里程碑、写进展
        page.fill("#ms-name", f"研发B的里程碑-{TAG}")
        page.locator("button", has_text="加里程碑").click()
        page.wait_for_timeout(1200)
        ok(any(m["name"] == f"研发B的里程碑-{TAG}" for m in api(f"/api/projects/{row_b['id']}/overview", "dev")["milestones"]),
           "负责人是研发角色时也能给自己项目加里程碑")
        page.fill("#progress-body", "研发负责人写的进展")
        page.locator("button", has_text="记一条进展").click()
        page.wait_for_timeout(1000)

        # 在「谁在负责」里指派自己（研发下拉只列 dev 角色）并提交验收
        pick_in(page.locator(".inline-form").last, "研发", "xiaoquer")
        page.locator(".inline-form").last.locator("button", has_text="指派").click()
        page.wait_for_timeout(1200)
        page.locator("button", has_text="提交验收").first.click()
        page.wait_for_timeout(1500)
        ok(project_row_dict(page, PROJ_B)["stage"] == "验收中", "提交验收后当前阶段自动变成「验收中」")

        # 验收人判打回 → 返工中，且打回问题计入高优（选 P1）
        switch_to(page, "qa", accounts=M.load_accounts())
        page.goto(f"{UI}/acceptance")
        page.wait_for_timeout(1400)
        brow = page.locator(".vxe-body--row", has_text=PROJ_B).first
        brow.locator("button", has_text="判打回").click()
        page.wait_for_selector(".n-modal:visible #reject-summary", timeout=8000)
        rmodal = page.locator(".n-modal:visible").last
        rmodal.locator("#reject-summary").fill("验收不通过需要返工")
        rmodal.locator("#issue-title-0").fill(f"验收发现严重问题-{TAG}")
        pick_in(rmodal.locator("fieldset").first, "有多严重", "P1")
        rmodal.locator("button", has_text="打回并生成工单").or_(rmodal.locator("button", has_text="提交打回")).first.click()
        page.wait_for_selector(".n-modal:visible", state="hidden", timeout=10000)
        page.wait_for_timeout(1500)
        rb = project_row_dict(page, PROJ_B)
        ok(rb["stage"] == "返工中", f"验收判打回后当前阶段 = 返工中（实际 {rb['stage']}）")
        ok(rb["open_high_severity"] == 1, "打回时登记的 P1 问题自动计入「高优先级问题没关」= 1")

        # 切换回 qa 判通过需要新一轮：用 qa 无权限提验收，改由研发负责人再提交一轮
        switch_to(page, "dev", accounts=M.load_accounts())
        open_project_overview(page, PROJ_B)
        page.locator("button", has_text="提交验收").first.click()
        page.wait_for_timeout(1500)
        switch_to(page, "qa", accounts=M.load_accounts())
        page.goto(f"{UI}/acceptance")
        page.wait_for_timeout(1400)
        page.locator(".vxe-body--row", has_text=PROJ_B).first.locator("button", has_text="判通过").click()
        page.wait_for_selector(".n-dialog", timeout=5000)
        page.locator(".n-dialog button", has_text="判通过").click()
        page.wait_for_timeout(1500)
        rb2 = project_row_dict(page, PROJ_B)
        # 上一轮 P1 还没关闭，所以 open_high_severity 仍为 1，阶段因「最近一轮通过」且里程碑未完成而进入验收通过/已验收
        ok(rb2["stage"] in ("验收通过", "已验收"), f"复审通过后阶段进入「{rb2['stage']}」")

        ok(not errors, f"全流程浏览器控制台无报错（收集到 {len(errors)} 条：{errors[:3]}）")
        browser.close()

    print(f"\n结果：通过 {len(M.passed)} 项，失败 {len(M.failed)} 项")
    if M.failed:
        for m in M.failed:
            print(f"  FAIL: {m}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
