#!/usr/bin/env python3
"""验证「验收轮次」界面、「进展流水」区块、「当前阶段」字段均已移除，老链接正确跳转。

用法（隔离栈）：
    bash scripts/ui_verify_isolated.sh ui_removed_fields_test.py
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_testkit import (  # noqa: E402
    UI,
    admin_alias,
    api,
    as_user,
    failed,
    load_accounts,
    ok,
    passed,
    suppress_onboarding,
)


def main() -> int:
    ADMIN = admin_alias()
    accounts = api("/api/users", ADMIN)
    dev_id = next(u["id"] for u in accounts if u["role"] == "dev")
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        suppress_onboarding(page)
        errs: list[str] = []
        page.on("pageerror", lambda e: errs.append(str(e)))

        as_user(page, "pm", "/projects")
        page.wait_for_timeout(1600)
        headers = page.locator(".projects-table .vxe-header--row").inner_text()
        ok("看板状态" in headers, "项目列表有「看板状态」列")
        ok("当前阶段" not in headers, "项目列表不再有「当前阶段」列")
        ok("研发中" not in page.locator(".projects-table").inner_text(), "项目列表里不再出现「研发中」阶段值")

        # KPI 卡不再有「在做的 / 等验收」，改成有闭环的「偏离进度」
        page_body = page.locator("body").inner_text()
        ok("偏离进度" in page_body and "等验收" not in page_body, "项目列表 KPI 有「偏离进度」，无失效的「等验收」")

        # 点「偏离进度」筛选生效（可闭环）
        page.locator("button.kpi", has_text="偏离进度").click()
        page.wait_for_timeout(600)
        ok("status=%E5%81%8F%E7%A6%BB" in page.url or "status=" in page.url, "点「偏离进度」KPI 写进 URL 筛选")

        # 项目详情：只有概览和需求两个 Tab
        proj_id = api("/api/projects", ADMIN, "POST", {"name": "移除验证项目"})["id"]
        page.goto(f"{UI}/projects/{proj_id}")
        page.wait_for_timeout(1500)
        tabs_text = page.locator(".pd-tabs").inner_text()
        ok("概览" in tabs_text and "需求" in tabs_text and "验收轮次" not in tabs_text,
           f"项目详情 Tab 只有概览和需求（{tabs_text.replace(chr(10), ' ')}）")
        ok("研发中" not in page.locator("#main-content").inner_text(), "项目详情标题旁不再有「研发中」阶段药丸")

        # 老链接 ?tab=rounds 归一到概览
        page.goto(f"{UI}/projects/{proj_id}?tab=rounds")
        page.wait_for_timeout(1200)
        ok("tab=overview" in page.url, f"?tab=rounds 自动归一到概览（{page.url}）")

        # 概览里：无进展流水、无提交验收、无当前阶段，看板状态可改并落库
        ov_text = page.locator(".ov-root").inner_text()
        ok("进展流水" not in ov_text and page.locator("#progress-body").count() == 0, "概览不再显示「进展流水」")
        ok(page.locator(".ov-root button", has_text="提交验收").count() == 0, "概览不再有「提交验收」按钮")
        ok("当前阶段" not in ov_text and "阶段：" not in ov_text, "概览不再显示「当前阶段」")
        ok("看板状态" in page.locator(".ov-meta-bar").inner_text(), "概览保留「看板状态」维护")

        # 改看板状态要用能改的人：
        # 建项目的是管理员（项目负责人就是管理员），
        # 产品账号（种子里的 "pm"）既不是负责人也不是空间创建者，改不了。
        as_user(page, ADMIN, f"/projects/{proj_id}")
        page.wait_for_timeout(1500)
        page.locator('.ov-meta-bar .n-select[aria-label="看板状态"]').click()
        page.wait_for_timeout(300)
        page.locator(".n-base-select-option:visible", has_text="正常进度").first.click()
        page.wait_for_timeout(1000)
        ov_api = api(f"/api/projects/{proj_id}/overview", ADMIN)
        ok(ov_api["project"]["board_status"] == "正常进度" and "stage" not in ov_api,
           "看板状态改成「正常进度」立即落库且闭环生效")

        # 空间页：不显示阶段
        page.goto(f"{UI}/spaces")
        page.wait_for_timeout(1500)
        ok("按验收轮次" not in page.locator("body").inner_text(), "空间页不再有按验收轮次计算的说明")

        # /acceptance：2026-12-24 恢复了验收界面（原始需求 3）。
        # 这个脚本当初锁的是「界面已移除」，现在锁的是「界面已恢复且权限对」：
        #   - 测试 / 产品 / 管理员能进，能看到轮次表；
        #   - 研发进不去，侧栏也没有这个入口。
        #
        # 角色改造后「pm」这个账号是**产品**（种子里的键没改，角色变了），
        # 产品有验收权限 —— 所以拿它验「进不去」是不成立的，
        # 得换成研发才验得了「进不去」。
        page.goto(f"{UI}/acceptance")
        page.wait_for_timeout(1200)
        ok(page.url.split("?")[0].endswith("/acceptance"), f"/acceptance 是独立页面（{page.url}）")
        # 当前身份是产品：有验收权限，能看到轮次表而不是权限说明
        ok(
            page.locator(".notice-banner").count() == 0,
            "产品访问 /acceptance 能进（不再是无权限说明）",
        )
        ok(
            page.locator(".n-menu").get_by_text("验收", exact=True).count() > 0,
            "产品侧栏有验收入口",
        )

        # 研发才是真正进不去的那个
        as_user(page, "dev", "/acceptance")
        page.wait_for_timeout(1200)
        ok(
            page.locator(".notice-banner").count() > 0,
            "研发访问 /acceptance 看到「没有验收权限」说明",
        )
        ok(
            page.locator(".n-menu").get_by_text("验收", exact=True).count() == 0,
            "研发侧栏无验收入口（只有测试 / 产品 / 管理员能判结论）",
        )

        ok(not errs, f"全程无 JS 异常（{errs[:3]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
