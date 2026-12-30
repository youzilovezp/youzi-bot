#!/usr/bin/env python3
"""验收流程的浏览器回归（原始需求 3：研发提交验收 → 验收人判结论）。

对着已起好、已播种的栈跑：
    PMTOOL_PW_SINGLE_PROC=1 PYTHONPATH=/tmp/pw_shim \\
      PMTOOL_SEED_SCRIPT=ui_full_seed.py \\
      bash scripts/ui_verify_isolated.sh ui_acceptance_flow_test.py

**这个脚本为什么必须存在**：2026-12-23 移除「验收轮次」界面后，
submit-acceptance / reject-round / pass-round 三个命令在界面上完全没了入口。
但当时的回归脚本是直接调后端接口绕过去的（`api("/api/commands/submit-acceptance", ...)`），
所以「界面能不能发起验收」这件事**从来没有被测过** —— 后端活着，界面没了，测试照样全绿。

所以这里的每一步都**在浏览器里点**，不调后端接口：
  1. 研发在项目概览点「提交验收」→ 真的建出轮次（回读后端确认）；
  2. 验收人在「验收」页看到这条待验收轮次 → 点「判打回」→ 填问题清单 → 提交；
  3. 打回后自动生成卡片（每条问题一张），且挂在看板上；
  4. 验收人再点「判通过」→ 轮次终态；
  5. 研发账号看不到「验收」菜单入口（后端 assert_can_verdict 只放 qa/lead）；
  6. 团队度量页出现「团队」页签（pm/qa/lead 可见），数字与接口一致。
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import (  # noqa: E402
    UI,
    api,
    as_user,
    failed,
    admin_alias,
    ok,
    passed,
    seed_path,
    set_accounts,
    suppress_onboarding,
)

TAG = os.environ.get("UI_TEST_TAG", "acc")


def main() -> int:
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    ADMIN = admin_alias(accounts)

    # 用**自己的新项目**，不用种子项目。
    # 原因：种子项目里已经有一轮「待验收」（ui_full_seed 造的），
    # 而后端规定「同一项目同时只允许一轮待验收」，
    # 在那个项目上点「提交验收」必然 409 —— 测的就不是界面而是运气。
    # 指派给**登录用的那个研发账号**：概览页的「提交验收」按钮只对
    # 「本项目在手的研发 / 本项目 PM / 管理员」显示。
    # 指派别人就看不到按钮，测的就不是界面了。
    # /api/auth/me 给出当前登录人的 user_id ——用它锁定账号，不靠名字猜。
    dev_me = api("/api/auth/me", "dev")
    dev_id = dev_me.get("user_id") or dev_me.get("id")
    ok(bool(dev_id), f"拿到研发账号的 user_id（{dev_me.get('name')}）")
    new_proj = api(
        "/api/projects",
        ADMIN,
        "POST",
        {"name": f"验收流程验证项目-{TAG}"},
    )
    proj_id = new_proj["id"]
    asg = api(
        f"/api/projects/{proj_id}/assignments",
        ADMIN,
        "POST",
        {"dev_id": dev_id, "role": "主责"},
    )
    ok(bool(asg.get("id")), "建好专用项目并指派了研发")

    with sync_playwright() as p:
        b = launch_browser(p)
        page = b.new_page(viewport={"width": 1440, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---------------------------------------------------------------
        print("\n### 1. 研发在项目概览点「提交验收」")
        # ---------------------------------------------------------------
        as_user(page, "dev", f"/projects/{proj_id}")
        suppress_onboarding(page)

        # 概览页的「谁在负责」表格里，每条在手的指派都该有「提交验收」按钮。
        submit_btn = page.locator(".ov-root button", has_text="提交验收")
        ok(
            submit_btn.count() > 0,
            f"项目概览有「提交验收」按钮（{submit_btn.count()} 个）",
        )
        if submit_btn.count() == 0:
            b.close()
            print("\n没有「提交验收」按钮，后面的步骤没法做。")
            return 1

        # 提交前先记下轮次基线，提交后确认真的多了一条
        rounds_before = api(f"/api/projects/{proj_id}/rounds", "dev")
        submit_btn.first.click()
        page.wait_for_timeout(1800)

        rounds_after = api(f"/api/projects/{proj_id}/rounds", "dev")
        ok(
            len(rounds_after) == len(rounds_before) + 1,
            f"点一次「提交验收」后多了一条轮次（{len(rounds_before)} → {len(rounds_after)}）",
        )
        new_round = rounds_after[0] if rounds_after else None
        ok(
            bool(new_round) and new_round["result"] == "待验收",
            "新轮次状态是「待验收」",
        )

        # ---------------------------------------------------------------
        print("\n### 2. 验收人在「验收」页看到待验收轮次")
        # ---------------------------------------------------------------
        as_user(page, "qa", "/acceptance")
        suppress_onboarding(page)

        ok(
            page.locator(".yz-sider__nav", has_text="验收").count() > 0,
            "验收人侧栏能看到「验收」入口",
        )
        ok(
            page.locator("h2", has_text="验收").count() > 0,
            "验收页打开了（标题是「验收」）",
        )

        # 找到刚建的那条轮次（按轮次号）
        round_no = new_round["round_no"] if new_round else None
        row = page.locator(".vxe-body--row", has_text="项目").first
        ok(row.count() > 0, "验收页表格有行")

        # 切到「全部轮次」看得更清楚
        all_btn = page.locator("button", has_text="全部轮次")
        if all_btn.count():
            all_btn.first.click()
            page.wait_for_timeout(800)

        # 定位到我们那条轮次所在的行：同一行里应出现 round_no
        target_row = page.locator(".vxe-body--row").filter(
            has=page.locator("td", has_text=str(round_no))
        ).first
        ok(target_row.count() > 0, f"验收页能看到第 {round_no} 轮")

        # ---------------------------------------------------------------
        print("\n### 3. 判打回：填问题清单并提交")
        # ---------------------------------------------------------------
        reject_btn = target_row.locator("button", has_text="判打回")
        ok(reject_btn.count() > 0, "待验收轮次行上有「判打回」按钮")
        if reject_btn.count():
            reject_btn.first.click()
            page.wait_for_timeout(900)

            # 弹窗结构：摘要 + 原因分类 + 问题列表（标题/严重度/责任归属/负责人）
            ok(
                page.locator(".rej-title").count() > 0,
                "判打回弹窗打开了",
            )
            title_input = page.locator("input[id^='issue-title-']")
            ok(title_input.count() > 0, "弹窗里有问题标题输入框")
            ok(
                page.locator("input[id='reject-summary']").count() > 0,
                "弹窗里有打回摘要输入框",
            )

            # 填一条问题
            title_input.first.fill(f"界面打回的问题-{TAG}")
            # 摘要是选填，填一个更接近真实使用
            summary = page.locator("input[id='reject-summary']")
            if summary.count():
                summary.fill(f"界面流程验证 {TAG}")

            submit_reject = page.locator(".rej-foot button", has_text="打回并生成工单")
            ok(submit_reject.count() > 0, "弹窗里有提交按钮")
            submit_reject.first.click()
            page.wait_for_timeout(2000)

            # 回读后端：轮次结论应是「打回」，且生成了卡片
            rounds_check = api(f"/api/projects/{proj_id}/rounds", "qa")
            rejected = [r for r in rounds_check if r["round_no"] == round_no]
            ok(
                bool(rejected) and rejected[0]["result"] == "打回",
                "轮次结论已变成「打回」（界面点的，后端落库了）",
            )

            # 打回生成的卡片：应出现在看板工单里
            cards = api("/api/follow-ups", "qa")
            mine = [
                c
                for c in cards
                if f"界面打回的问题-{TAG}" in (c.get("title") or "")
            ]
            ok(len(mine) == 1, f"打回自动生成了一张卡片（{len(mine)} 张）")
            if mine:
                ok(
                    mine[0]["status"] == "待处理",
                    "打回生成的卡片状态是「待处理」",
                )

        # ---------------------------------------------------------------
        print("\n### 4. 判通过：终态不可逆")
        # ---------------------------------------------------------------
        # 再造一轮：提交验收 → 直接判通过
        as_user(page, "dev", f"/projects/{proj_id}")
        suppress_onboarding(page)
        btn2 = page.locator(".ov-root button", has_text="提交验收")
        if btn2.count():
            btn2.first.click()
            page.wait_for_timeout(1800)

        as_user(page, "qa", "/acceptance")
        suppress_onboarding(page)
        all_btn = page.locator("button", has_text="全部轮次")
        if all_btn.count():
            all_btn.first.click()
            page.wait_for_timeout(800)

        pending_rows = page.locator(".vxe-body--row").filter(
            has=page.locator("button", has_text="判通过")
        )
        ok(pending_rows.count() > 0, "有待验收的轮次可以判通过")
        if pending_rows.count():
            pass_btn = pending_rows.first.locator("button", has_text="判通过")
            pass_btn.first.click()
            page.wait_for_timeout(1200)
            # 确认弹窗：YzConfirm 是 Reka 的 AlertDialog，role 是 **alertdialog**
            # 不是 dialog（2026-12-30 换底座后这条选择器不匹配，判通过从未真正提交）。
            confirm_btn = page.locator(
                '[role=alertdialog] button, [role=dialog] button', has_text="判通过"
            ).last
            if confirm_btn.count():
                confirm_btn.click()
                page.wait_for_timeout(1800)

            rounds_final = api(f"/api/projects/{proj_id}/rounds", "qa")
            passed_rows = [r for r in rounds_final if r["result"] == "通过"]
            ok(len(passed_rows) > 0, f"至少有一条轮次判为通过（{len(passed_rows)} 条）")

        # ---------------------------------------------------------------
        print("\n### 5. 研发看不到「验收」入口")
        # ---------------------------------------------------------------
        as_user(page, "dev", "/projects")
        suppress_onboarding(page)
        menu_items = page.locator(".yz-sider__nav .yz-nav-item")
        labels = [menu_items.nth(i).inner_text().strip() for i in range(menu_items.count())]
        ok(
            not any("验收" in lb for lb in labels),
            f"研发侧栏没有「验收」入口（当前菜单：{labels}）",
        )

        # 研发直接敲 /acceptance 会看到说明，不是空白页
        page.goto(f"{UI}/acceptance")
        page.wait_for_timeout(1200)
        ok(
            page.locator(".yz-banner--info").count() > 0,
            "研发直接访问 /acceptance 看到「没有验收权限」说明",
        )

        # ---------------------------------------------------------------
        print("\n### 6. 团队度量页出现「团队」页签")
        # ---------------------------------------------------------------
        # 2026-12-24 角色改造后「团队」页签只看产品和管理员：
        # 测试（qa）没有「度量」菜单，团队层比率出在产品那一层。
        # 种子里的键还是 "pm"，但那个账号的角色现在是「产品」
        as_user(page, "pm", "/metrics")
        suppress_onboarding(page)
        team_tab = page.locator(".metrics-tabs .yz-tabs__trigger", has_text="团队")
        ok(team_tab.count() > 0, "度量页有「团队」页签（product 可见）")

        if team_tab.count():
            team_tab.first.click()
            page.wait_for_timeout(1800)
            ok(
                page.locator(".stat-label", has_text="一次通过率").count() > 0,
                "团队页签渲染出「一次通过率」",
            )
            ok(
                page.locator(".stat-label", has_text="平均验收轮次").count() > 0,
                "团队页签渲染出「平均验收轮次」",
            )
            ok(
                page.locator(".stat-label", has_text="返工率").count() > 0,
                "团队页签渲染出「返工率」",
            )

            # 界面数字与接口一致（一次通过率）
            ui_rate = page.locator(".stat-card", has_text="一次通过率").locator(".stat-value").inner_text().strip()
            # 团队层指标现在只有产品和管理员能看（qa 调它会 403）
            api_metrics = api("/api/metrics/team", "pm")
            fpr = api_metrics.get("first_pass_rate") or {}
            if fpr.get("value") is None:
                ok(ui_rate == "—", f"接口无值时界面显示「—」（界面「{ui_rate}」）")
            else:
                expect = f"{round(fpr['value'] * 100)}%"
                ok(ui_rate == expect, f"一次通过率界面与接口一致（界面「{ui_rate}」/ 接口「{expect}」）")

        # 研发不该看到团队页签
        as_user(page, "dev", "/metrics")
        suppress_onboarding(page)
        ok(
            page.locator(".metrics-tabs .yz-tabs__trigger", has_text="团队").count() == 0,
            "研发看不到「团队」页签",
        )

        # ---------------------------------------------------------------
        print("\n### 7. 没有 JS 异常")
        # ---------------------------------------------------------------
        ok(not errors, f"全程无 JS 异常（{errors[:2]}）")

        b.close()

    print(f"\n通过 {len(passed)} / 失败 {len(failed)}")
    if failed:
        print("失败项：")
        for f in failed:
            print(f"  ❌ {f}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
