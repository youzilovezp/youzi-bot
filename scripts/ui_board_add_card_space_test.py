#!/usr/bin/env python3
"""看板「添加卡片」落在当前空间可见的回归（复现：空空间下建卡存了但看不到）。

复现场景（用户截图）：
  空间「猎豹test」下没有任何项目 → 看板范围是「本空间全部项目」→
  点「＋ 添加卡片」登记一张「线上」工单 → 修之前工单 project_id 为空，
  落库 201 成功却不属于这个空间，看板仍然「共 0 张」。

用法（隔离栈）：
    bash scripts/ui_verify_isolated.sh ui_board_add_card_space_test.py
"""

from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402

from ui_testkit import (  # noqa: E402
    UI,
    api,
    as_user,
    failed,
    load_accounts,
    ok,
    passed,
    set_accounts,
    suppress_onboarding,
)


def pick_select(page, aria_label: str, text: str, wait_ms: int = 400) -> None:
    page.locator(f'.n-select[aria-label="{aria_label}"]').first.click()
    page.wait_for_timeout(250)
    page.locator(".n-base-select-option:visible", has_text=text).first.click()
    page.wait_for_timeout(wait_ms)


def main() -> int:
    accounts = load_accounts()
    set_accounts(accounts)
    suffix = str(int(time.time()))[-6:]
    space_name = f"猎豹test-{suffix}"

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        suppress_onboarding(page)
        errs: list[str] = []
        page.on(
            "console",
            lambda m: errs.append(m.text[:160])
            if m.type == "error" and "401" not in m.text
            else None,
        )
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        # ---- 造一个「没有任何项目」的空空间 ----
        sp = api("/api/spaces", "admin", "POST", {"name": space_name})
        space_id = sp["id"]
        ok(sp["projects"] == [], "造好的空间没有任何项目")

        # 普通成员也能加进空间（通过空间成员接口）
        dev_users = api("/api/users?role=dev", "admin")
        dev_id = dev_users[0]["id"]

        # ---- 1. 管理员在空空间下「本空间全部项目」添加卡片 ----
        print("\n### 1. 空空间「本空间全部项目」添加卡片")
        as_user(page, "admin", f"/board?space={space_id}&view=board")
        page.wait_for_timeout(1500)
        sel_project = page.locator('.n-select[aria-label="按项目筛选"]').inner_text()
        ok("本空间全部项目" in sel_project, f"项目范围是「本空间全部项目」（{sel_project.strip()}）")
        ok("共 0 张" in page.locator("body").inner_text(), "建卡前空间看板是 0 张")

        page.locator('.bl-col[data-col="待处理"] .bl-add').click()
        page.wait_for_selector("#create-fu-title", timeout=8000)
        modal = page.locator(".n-modal").first
        # 弹窗默认选中「新建项目」，预填项目名
        proj_val = modal.locator('.n-select[aria-label="新建工单所属项目"]').inner_text()
        ok("新建项目" in proj_val, f"空空间下默认选「新建项目」（{proj_val.strip()}）")
        ok(
            page.locator("#create-new-project-name").is_visible(),
            "出现新项目名输入框",
        )
        ok(
            page.locator("#create-new-project-name").input_value().startswith("猎豹test-"),
            f"新项目名有默认预填（{page.locator('#create-new-project-name').input_value()}）",
        )

        title1 = "广告新建功能404"
        page.fill("#create-fu-title", title1)
        page.fill("#create-fu-detail", "点击新建按钮返回 404")
        # 来源选「线上」（与截图里的线上工单一致）
        modal.locator('.n-select[aria-label="新建工单来源"]').click()
        page.wait_for_timeout(250)
        page.locator(".n-base-select-option:visible", has_text="线上").first.click()
        page.wait_for_timeout(250)

        modal.locator(".n-button--primary-type").click()
        page.wait_for_selector(".fu-modal", timeout=8000)
        page.wait_for_timeout(400)

        ok("已创建工单" in page.locator("body").inner_text(), "提示已创建工单")
        ok(page.locator(".fu-modal").count() >= 1 and title1 in page.locator(".fu-modal").first.inner_text(), "自动打开新工单详情弹窗")
        if page.locator(".fu-modal").count():
            page.locator('.fu-modal button:has-text("关闭")').first.click()
            page.wait_for_timeout(500)

        cards = page.locator('.bl-col[data-col="待处理"] .bl-card')
        ok(cards.count() >= 1, f"「待处理」列出现了新卡片（{cards.count()} 张）")
        ok("共 0 张" not in page.locator("body").inner_text(), "计数不再是「共 0 张」")

        # 落库 + 空间归属核对
        spaces = api("/api/spaces", "admin")
        sp_now = next(s for s in spaces if s["id"] == space_id)
        ok(len(sp_now["projects"]) == 1, f"空间下新建了 1 个项目（{[p['name'] for p in sp_now['projects']]}）")
        proj_id = sp_now["projects"][0]["id"]
        in_space = api(f"/api/follow-ups?space_id={space_id}", "admin")
        ok(any(r["title"] == title1 and r["project_id"] == proj_id for r in in_space),
           "空间口径接口能查到新工单且挂在新建项目上")
        ok(any(r["title"] == title1 and r["source"] == "线上" for r in in_space), "来源记录为线上")

        # 刷新页面：仍然看得见（持久化，不是前端假数据）
        page.reload()
        page.wait_for_timeout(2000)
        ok(
            page.locator('.bl-col[data-col="待处理"] .bl-card', has_text=title1).count() == 1,
            "刷新页面后新卡片仍然在看板上",
        )

        # ---- 2. 空间已有项目时：默认挂进空间项目，不落空间外 ----
        print("\n### 2. 空间已有项目时添加卡片默认挂进空间项目")
        page.locator('.bl-col[data-col="待处理"] .bl-add').click()
        page.wait_for_selector("#create-fu-title", timeout=8000)
        proj_val2 = page.locator('.n-select[aria-label="新建工单所属项目"]').inner_text()
        ok("猎豹test" in proj_val2, f"默认选中了空间里的项目（{proj_val2.strip()}）")
        title2 = "空间内第二张卡片"
        page.fill("#create-fu-title", title2)
        page.locator('.n-button--primary-type', has_text="建好工单").first.click()
        page.wait_for_timeout(2500)
        if page.locator(".fu-modal").count():
            page.locator('.fu-modal button:has-text("关闭")').first.click()
            page.wait_for_timeout(500)
        ok(page.locator('.bl-col[data-col="待处理"] .bl-card', has_text=title2).count() == 1,
           "第二张卡片也落在本空间看板")

        # ---- 3. 处理中列点添加：建完停在「待处理」，不自动走下一阶段 ----
        print("\n### 3. 在「处理中」列点「添加卡片」也不自动推进状态")
        page.locator('.bl-col[data-col="处理中"] .bl-add').click()
        page.wait_for_selector("#create-fu-title", timeout=8000)
        page.fill("#create-fu-title", "不应自动推进的卡片")
        page.locator('.n-button--primary-type', has_text="建好工单").first.click()
        page.wait_for_timeout(3000)
        if page.locator(".fu-modal").count():
            page.locator('.fu-modal button:has-text("关闭")').first.click()
            page.wait_for_timeout(500)
        ok(
            page.locator('.bl-col[data-col="待处理"] .bl-card', has_text="不应自动推进的卡片").count() == 1,
            "从「处理中」列点添加，新卡片也落在「待处理」",
        )
        ok(
            page.locator('.bl-col[data-col="处理中"] .bl-card', has_text="不应自动推进的卡片").count() == 0,
            "新卡片不会自动进入「处理中」",
        )

        # ---- 4. 非管理员（研发）在空空间：不假装能建项目，给明确提示 ----
        print("\n### 4. 非管理员在空空间添加卡片")
        api(f"/api/spaces/{space_id}/members", "admin", "POST", {"user_id": dev_id})
        empty_sp = api("/api/spaces", "admin", "POST", {"name": f"研发空空间-{suffix}"})
        api(f"/api/spaces/{empty_sp['id']}/members", "admin", "POST", {"user_id": dev_id})
        as_user(page, "dev", f"/board?space={empty_sp['id']}&view=board", accounts=accounts)
        page.wait_for_timeout(1200)
        page.locator('.bl-col[data-col="待处理"] .bl-add').click()
        page.wait_for_selector("#create-fu-title", timeout=8000)
        modal = page.locator(".n-modal").first
        ok("新建项目" not in modal.locator('.n-select[aria-label="新建工单所属项目"]').inner_text(),
           "研发不能建项目时不出现「新建项目」选项")
        ok("不会出现在本空间" in modal.inner_text() and "联系 PM 或管理员" in modal.inner_text(),
           "明确提示空间还没有项目、需联系 PM/管理员")
        modal.locator(".n-button", has_text="取消").first.click()
        page.wait_for_timeout(400)

        ok(not [e for e in errs if "401" not in e], f"页面无 JS 异常（{[e for e in errs if '401' not in e]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
